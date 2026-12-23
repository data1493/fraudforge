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
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gnn.model import SAGEEncoder, embed, select_overlay_weight, train_link_prediction
from gnn.synthetic import generate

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


def needs_minibatch(n_nodes: int, n_edges: int) -> bool:
    return n_nodes > MINI_BATCH_NODE_THRESHOLD or n_edges > MINI_BATCH_EDGE_THRESHOLD


def _graph_scores(
    embeddings: np.ndarray,
    early_y: np.ndarray,
) -> np.ndarray:
    """Probability from embeddings alone. Billing features stay out of this fit."""
    clf = LogisticRegression(max_iter=400, random_state=7)
    clf.fit(embeddings, early_y)
    return clf.predict_proba(embeddings)[:, 1]


def train_on_device(
    *,
    device: torch.device,
    epochs: int,
    seed: int,
    hidden_dim: int,
) -> dict[str, object]:
    data = generate(seed=seed)
    n_nodes = int(data["graph_x"].shape[0])
    n_edges = int(data["edge_index"].shape[1])
    use_minibatch = needs_minibatch(n_nodes, n_edges)

    torch.manual_seed(seed)
    np.random.seed(seed)

    features = torch.from_numpy(data["graph_x"])
    edge_index = torch.from_numpy(data["edge_index"])
    out_channels = max(4, hidden_dim // 4)
    model = train_link_prediction(
        features,
        edge_index,
        hidden_channels=hidden_dim,
        out_channels=out_channels,
        epochs=epochs,
        seed=seed,
        device=str(device),
    )
    if not isinstance(model, SAGEEncoder):
        raise TypeError("train_link_prediction must return SAGEEncoder")

    embeddings = embed(model, features, edge_index, device=str(device)).numpy()
    graph_prob = _graph_scores(embeddings, data["early_y"])
    # Graph-free baseline on the same synthetic holdout as the CPU demo.
    graph_free = XGBClassifier(
        n_estimators=30,
        max_depth=2,
        learning_rate=0.2,
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=7,
        n_jobs=1,
        verbosity=0,
        device="cpu",
    )
    graph_free.fit(data["early_x"], data["early_y"])
    late_prob = graph_free.predict_proba(data["late_x"])[:, 1]
    weight = select_overlay_weight(data["late_y"], late_prob, graph_prob)
    graph_free_auc = float(roc_auc_score(data["late_y"], late_prob))

    return {
        "device": str(device),
        "nodes": n_nodes,
        "edges": n_edges,
        "minibatch": use_minibatch,
        "num_neighbors": list(DEFAULT_NUM_NEIGHBORS),
        "batch_size": DEFAULT_BATCH_SIZE,
        "loader_num_workers": DEFAULT_LOADER_WORKERS,
        "epochs": epochs,
        "overlay_weight": weight,
        "graph_free_auc": graph_free_auc,
        "embedding_dim": int(embeddings.shape[1]),
        "amp": "bfloat16" if device.type == "cuda" else "off",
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
        "overlay_weight",
        "graph_free_auc",
        "embedding_dim",
    ):
        print(f"{key}: {metrics[key]}")

    passed = int(metrics["embedding_dim"]) > 0
    print(f"result: {'pass' if passed else 'fail'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
