# H200 GPU launch kit

Scrubbed setup notes for running the public GraphSAGE demo on NVIDIA H200 SXM.
Derived from the private RunPod H200 setup guide and GraphSAGE setup guide.
This folder does not load a claims warehouse, score real providers, or write
checkpoints.

The CPU demo in `gnn/` stays the default. GPU helpers here are optional.

## Hardware

| Component | Spec |
| --- | --- |
| GPU | 1× or 2× NVIDIA H200 SXM |
| VRAM | 143.77 GB HBM3e per GPU |
| CUDA | 12.4 |
| Image | `runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04` |

Confirm the device with `nvidia-smi`. Pod UI labels can be stale; the driver
report is authoritative. H200 SXM reports 143.77 GB VRAM.

National-scale engineering facts for this track: about 617K nodes and 15.5M
edges. Full-batch training OOM'd at 15M edges on H200. Graphs above 5M edges
use mini-batch neighbor sampling.

## 1. Driver check

```bash
nvidia-smi
nvcc --version
python3 -c "import torch; print(torch.cuda.is_available(), torch.cuda.device_count(), torch.version.cuda)"
```

Expect CUDA 12.4 and one or two H200 devices.

## 2. Python environment

From the repository root on the GPU node:

```bash
python3.11 -m venv .venv-gnn-gpu
source .venv-gnn-gpu/bin/activate
pip install --upgrade pip
pip install -r gnn/gpu/cuda124.txt
```

`cuda124.txt` pins PyTorch 2.4.0 + CUDA 12.4 wheels and the matching PyTorch
Geometric extras. Older setup notes mentioned CUDA 12.1 wheels; this kit uses
CUDA 12.4.

Optional GPU HDBSCAN (not required for the synthetic demo):

```bash
pip install --extra-index-url=https://pypi.nvidia.com "cuml-cu12==24.12.*"
```

## 3. Code on the node

Clone or copy this repository onto the GPU node. Keep data, reports, and
checkpoints off the sync. Do not copy warehouse databases, embeddings, or
weight files into this tree.

```bash
git clone <repo-url> FraudForge
cd FraudForge
```

## 4. Launch

Single H200:

```bash
bash gnn/gpu/pod_launch.sh
# or
python gnn/gpu/run_single_gpu_graphsage.py --epochs 2
```

Two H200s (multi-GPU launcher; historical filename):

```bash
bash gnn/gpu/launch_8x_h100.sh --epochs 2
```

`pod_launch.sh` checks the GPU, installs `gnn/gpu/cuda124.txt` when needed,
sets NCCL variables for a 2-GPU node, and runs the single-GPU script on
`cuda:0`. The synthetic graph is small, so these commands are a software
smoke test, not a national training run.

Success is a stdout report whose last line is `result: pass`.

## 5. Mini-batch neighbor sampling

Full-batch GraphSAGE materializes the whole edge set. On H200 that path
OOM'd at 15M edges (about 617K nodes / 15.5M edges). Mini-batch
`NeighborLoader` sampling is required above these verified thresholds:

| Trigger | Value | Source |
| --- | --- | --- |
| Edge count | `n_edges > 5_000_000` | `_MINI_BATCH_EDGE_THRESHOLD` |
| Node count | `n_nodes > 10_000_000` | `_MINI_BATCH_THRESHOLD` |

Graphs with more than 5M edges always take the mini-batch path, even when
the node count is below 10M. Multi-GPU runs also use `NeighborLoader`
because local DDP is wired through that loader.

Default hop fanout in the reference trainer is `[15, 10]` (15 neighbors at
hop 1, 10 at hop 2). A later comment described a 50 / 30 two-hop sample;
the resolver default is `[15, 10]`.

Single-GPU launch defaults carried over from the reference launcher:

- `gpu_devices = [0]`
- `batch_size = 393216`
- `loader_num_workers = 12`

OOM tuning from the H200 notes: drop `batch_size` from 262144 toward 131072;
H200-safe floor 65536. Default documented batch size on the 2× H200 track
later moved to 524288 as a global total split across devices. Do not raise
the seed batch to 1M: a 2-hop neighborhood can spike tens of GB on top of
the resident graph.

bfloat16 AMP is the H200 default.

## 6. NUMA pinning

On a 2× H200 SXM node the reference DDP worker pins each rank to the NUMA
node that owns its GPU, so neighbor sampling does not pull memory across
sockets.

Verified mapping from the reference trainer comments:

| GPU | NUMA node | CPUs |
| --- | --- | --- |
| GPU 0 | NUMA 0 | 0-47 |
| GPU 1 | NUMA 1 | 48-95 |

Runtime steps:

1. Read `nvidia-smi --query-gpu=index,gpu_bus_id`.
2. Read `/sys/bus/pci/devices/<bus>/numa_node`.
3. Read `/sys/devices/system/node/node<N>/cpulist`.
4. Call `os.sched_setaffinity` with that CPU list.

If the sysfs lookup fails, pinning is skipped and training continues.
`run_single_gpu_graphsage.py` applies the same pin for the selected device.

NCCL defaults on a 2-GPU node: `CUDA_VISIBLE_DEVICES=0,1`,
`NCCL_P2P_DISABLE=0` (NVLink P2P), `NCCL_IB_DISABLE=1`,
`OMP_NUM_THREADS=12`.

## 7. Retrieve results

Copy logs from the GPU node with the host's normal file-transfer path.
This public kit writes no ring tables, embeddings, or checkpoints. Stop
the GPU node after the smoke test.

## Layout

| Path | Role |
| --- | --- |
| [README.md](README.md) | H200 setup, thresholds, NUMA notes |
| [cuda124.txt](cuda124.txt) | CUDA 12.4 Python requirements |
| [pod_launch.sh](pod_launch.sh) | GPU check, install, single-GPU launch |
| [run_single_gpu_graphsage.py](run_single_gpu_graphsage.py) | Synthetic GraphSAGE on one GPU |
| [launch_8x_h100.sh](launch_8x_h100.sh) | Multi-GPU launcher (historical name) |

## Limits

These scripts train the same synthetic graph as `python -m gnn.demo`.
They are a GPU software check. They are not findings about any provider.
