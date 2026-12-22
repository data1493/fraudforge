#!/usr/bin/env bash
# Multi-GPU GraphSAGE launcher (historical filename: launch_8x_h100.sh).
#
# This track is 1x or 2x NVIDIA H200 SXM with 143.77 GB VRAM and CUDA 12.4.
# The filename is kept for compatibility with older launch notes. Default
# NPROC is 2 so a dual-H200 node is the expected shape. Override NPROC when
# the local GPU count differs.
#
# Each process is assigned LOCAL_RANK by torchrun. The single-GPU entry
# point binds to cuda:{LOCAL_RANK}. This smoke path is data-parallel by
# process, not a gradient-synced national training job.
#
# CUDA 12.4 install:
#   pip install -r gnn/gpu/cuda124.txt
#
# Usage:
#   bash gnn/gpu/launch_8x_h100.sh --epochs 2
#   NPROC=1 bash gnn/gpu/launch_8x_h100.sh --epochs 2
set -euo pipefail

VENV_PATH="${VENV_PATH:-}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
NPROC="${NPROC:-2}"
NNODES="${NNODES:-1}"
NODE_RANK="${NODE_RANK:-0}"
MASTER_ADDR="${MASTER_ADDR:-127.0.0.1}"
MASTER_PORT="${MASTER_PORT:-29500}"

if [ -n "${VENV_PATH}" ] && [ -f "${VENV_PATH}/bin/activate" ]; then
    # shellcheck source=/dev/null
    source "${VENV_PATH}/bin/activate"
elif [ -f "${REPO_ROOT}/.venv-gnn-gpu/bin/activate" ]; then
    # shellcheck source=/dev/null
    source "${REPO_ROOT}/.venv-gnn-gpu/bin/activate"
fi

cd "${REPO_ROOT}"

echo "=== FraudForge multi-GPU launcher ==="
echo "  repo:         ${REPO_ROOT}"
echo "  nproc:        ${NPROC}"
echo "  master:       ${MASTER_ADDR}:${MASTER_PORT}"
echo "  launch args:  $*"
echo "  hardware:     1x/2x NVIDIA H200 SXM, 143.77 GB VRAM, CUDA 12.4"
echo ""

PYTHON=$(command -v python3 || command -v python)
${PYTHON} -c "
import torch, sys
n = torch.cuda.device_count()
print(f'  PyTorch:        {torch.__version__}')
print(f'  CUDA runtime:   {torch.version.cuda}')
print(f'  CUDA available: {torch.cuda.is_available()}  GPUs: {n}')
for i in range(n):
    name = torch.cuda.get_device_name(i)
    mem  = torch.cuda.get_device_properties(i).total_memory / (1024 ** 3)
    print(f'    [{i}] {name}  ({mem:.2f} GB)')
if n < ${NPROC}:
    print(f'  ERROR: expected ${NPROC} GPUs, found {n}')
    sys.exit(1)
if torch.version.cuda and tuple(int(x) for x in torch.version.cuda.split('.')[:2]) < (12, 4):
    print(f'  WARNING: CUDA {torch.version.cuda} detected. This track expects CUDA 12.4.')
"

export NCCL_P2P_DISABLE="${NCCL_P2P_DISABLE:-0}"
export NCCL_IB_DISABLE="${NCCL_IB_DISABLE:-1}"
export NCCL_DEBUG="${NCCL_DEBUG:-WARN}"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-12}"
export PYTHONUNBUFFERED=1

exec "${PYTHON}" -m torch.distributed.run \
    --nproc_per_node="${NPROC}" \
    --nnodes="${NNODES}" \
    --node_rank="${NODE_RANK}" \
    --master_addr="${MASTER_ADDR}" \
    --master_port="${MASTER_PORT}" \
    gnn/gpu/run_single_gpu_graphsage.py "$@"
