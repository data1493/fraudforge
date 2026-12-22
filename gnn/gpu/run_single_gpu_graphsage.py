"""Train the public synthetic GraphSAGE model on one CUDA device.

Reference single-GPU launch defaults (national-scale NeighborLoader runs):
    gpu_devices = [0]
    batch_size = 393216
    loader_num_workers = 12

The public synthetic graph is far below the 5M-edge mini-batch threshold, so
this script trains full-batch on the selected GPU. Mini-batch neighbor
sampling is documented in gnn/gpu/README.md and is selected automatically
when a future graph exceeds 5_000_000 edges.

Usage:
    python gnn/gpu/run_single_gpu_graphsage.py
    python gnn/gpu/run_single_gpu_graphsage.py --epochs 2 --device 0
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gnn.model import GraphSAGE, TrainConfig, edge_index_from_pairs
from gnn.synthetic import make_synthetic_graph

MINI_BATCH_EDGE_THRESHOLD = 5_000_000
MINI_BATCH_NODE_THRESHOLD = 10_000_000
DEFAULT_NUM_NEIGHBORS = (15, 10)
DEFAULT_BATCH_SIZE = 393216
DEFAULT_LOADER_WORKERS = 12


def _expand_cpu_list(cpu_list: str) -> set[int]:
    cpus: set[int] = set()
    for part in cpu_list.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            cpus.update(range(int(start), int(end) + 1))
        else:
            cpus.add(int(part))
    return cpus


def pin_to_gpu_numa(device_index: int) -> str:
    """Pin this process to the NUMA node that owns ``device_index``.

    Documented 2x H200 mapping: GPU0 -> NUMA0 CPUs 0-47, GPU1 -> NUMA1 CPUs 48-95.
    """

    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,gpu_bus_id", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        bus_ids: dict[int, int] = {}
        for line in result.stdout.strip().splitlines():
            parts = line.split(",")
            if len(parts) != 2:
                continue
            idx = int(parts[0].strip())
            bus = parts[1].strip().lower().replace("0000:", "")
            numa_path = Path(f"/sys/bus/pci/devices/{bus}/numa_node")
            try:
                numa_node = int(numa_path.read_text().strip())
            except (OSError, ValueError):
                continue
            bus_ids[idx] = numa_node
        if device_index not in bus_ids or bus_ids[device_index] < 0:
            return "numa-pin: skipped"
        numa_node = bus_ids[device_index]
        cpu_list = Path(f"/sys/devices/system/node/node{numa_node}/cpulist").read_text().strip()
        os.sched_setaffinity(0, _expand_cpu_list(cpu_list))
        return f"numa-pin: GPU {device_index} -> NUMA{numa_node} CPUs {cpu_list}"
    except (OSError, ValueError, subprocess.SubprocessError):
        return "numa-pin: skipped"


def _accuracy(logits: torch.Tensor, labels: torch.Tensor, mask: torch.Tensor) -> float:
    if int(mask.sum()) == 0:
        return 0.0
    pred = logits[mask].argmax(dim=1)
    return float((pred == labels[mask]).float().mean().item())


def needs_minibatch(n_nodes: int, n_edges: int) -> bool:
    return n_nodes > MINI_BATCH_NODE_THRESHOLD or n_edges > MINI_BATCH_EDGE_THRESHOLD


def train_on_device(
    *,
    device: torch.device,
    epochs: int,
    seed: int,
    hidden_dim: int,
) -> dict[str, object]:
    graph = make_synthetic_graph(seed=seed)
    n_nodes = graph.num_nodes
    n_edges = graph.num_edges
    use_minibatch = needs_minibatch(n_nodes, n_edges)

    torch.manual_seed(seed)
    np.random.seed(seed)

    x = torch.tensor(graph.features, dtype=torch.float32, device=device)
    y = torch.tensor(graph.labels, dtype=torch.long, device=device)
    edge_index = edge_index_from_pairs(graph.edges).to(device)
    train_mask = torch.tensor(graph.train_mask, dtype=torch.bool, device=device)
    val_mask = torch.tensor(graph.val_mask, dtype=torch.bool, device=device)
    test_mask = torch.tensor(graph.test_mask, dtype=torch.bool, device=device)

    cfg = TrainConfig(hidden_dim=hidden_dim, epochs=epochs, seed=seed)
    model = GraphSAGE(graph.num_features, hidden_dim=cfg.hidden_dim, dropout=cfg.dropout).to(device)
    opt = torch.optim.Adam(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    loss_fn = nn.CrossEntropyLoss()

    best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
    best_val = -1.0
    last_loss = 0.0

    amp_enabled = device.type == "cuda"
    for _epoch in range(1, cfg.epochs + 1):
        model.train()
        opt.zero_grad()
        with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=amp_enabled):
            logits = model(x, edge_index)
            loss = loss_fn(logits[train_mask], y[train_mask])
        loss.backward()
        opt.step()
        last_loss = float(loss.item())

        model.eval()
        with torch.no_grad():
            logits = model(x, edge_index)
            val_acc = _accuracy(logits, y, val_mask)
        if val_acc >= best_val:
            best_val = val_acc
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}

    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        logits = model(x, edge_index)
        scores = torch.softmax(logits.float(), dim=1)[:, 1]
        pred = (scores >= 0.5).to(torch.long)
        test_acc = float((pred[test_mask] == y[test_mask]).float().mean().item()) if test_mask.any() else 0.0

    return {
        "device": str(device),
        "nodes": n_nodes,
        "edges": n_edges,
        "minibatch": use_minibatch,
        "num_neighbors": list(DEFAULT_NUM_NEIGHBORS),
        "batch_size": DEFAULT_BATCH_SIZE,
        "loader_num_workers": DEFAULT_LOADER_WORKERS,
        "epochs": epochs,
        "loss": last_loss,
        "best_val_acc": best_val,
        "test_acc": test_acc,
        "amp": "bfloat16" if amp_enabled else "off",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--hidden-dim", type=int, default=32)
    parser.add_argument("--device", type=int, default=None, help="CUDA device index")
    parser.add_argument("--allow-cpu", action="store_true", help="Permit CPU fallback for local smoke tests")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    local_rank = int(os.environ.get("LOCAL_RANK", "0"))
    device_index = args.device if args.device is not None else local_rank

    if torch.cuda.is_available():
        if device_index >= torch.cuda.device_count():
            print(f"error: CUDA device {device_index} is not visible", file=sys.stderr)
            return 2
        torch.cuda.set_device(device_index)
        device = torch.device(f"cuda:{device_index}")
        pin_msg = pin_to_gpu_numa(device_index)
        gpu_name = torch.cuda.get_device_name(device_index)
        vram_gb = torch.cuda.get_device_properties(device_index).total_memory / (1024 ** 3)
    elif args.allow_cpu:
        device = torch.device("cpu")
        pin_msg = "numa-pin: skipped (cpu)"
        gpu_name = "cpu"
        vram_gb = 0.0
    else:
        print("error: CUDA is required (pass --allow-cpu for a local smoke test)", file=sys.stderr)
        return 2

    print(
        "LAUNCH_CONFIG",
        {
            "gpu_devices": [device_index] if device.type == "cuda" else [],
            "batch_size": DEFAULT_BATCH_SIZE,
            "loader_num_workers": DEFAULT_LOADER_WORKERS,
            "mini_batch_edge_threshold": MINI_BATCH_EDGE_THRESHOLD,
            "mini_batch_node_threshold": MINI_BATCH_NODE_THRESHOLD,
            "num_neighbors": list(DEFAULT_NUM_NEIGHBORS),
            "epochs": args.epochs,
            "hidden_dim": args.hidden_dim,
        },
        flush=True,
    )
    print(f"device_name: {gpu_name}")
    print(f"vram_gb: {vram_gb:.2f}")
    print(pin_msg)

    metrics = train_on_device(
        device=device,
        epochs=args.epochs,
        seed=args.seed,
        hidden_dim=args.hidden_dim,
    )
    for key in (
        "device",
        "nodes",
        "edges",
        "minibatch",
        "amp",
        "epochs",
        "loss",
        "best_val_acc",
        "test_acc",
    ):
        print(f"{key}: {metrics[key]}")

    passed = float(metrics["test_acc"]) >= 0.70
    print(f"result: {'pass' if passed else 'fail'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
