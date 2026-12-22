#!/usr/bin/env bash
# FraudForge — H200 setup + single-GPU launch
# Run from the repository root on the GPU node:
#   bash gnn/gpu/pod_launch.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG_DIR="${REPO_ROOT}/logs"
VENV_PATH="${VENV_PATH:-${REPO_ROOT}/.venv-gnn-gpu}"
REQ_FILE="${REPO_ROOT}/gnn/gpu/cuda124.txt"

mkdir -p "${LOG_DIR}"

echo "==========================================="
echo " FraudForge H200 pod setup — $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "==========================================="

echo "GPU check..."
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
GPU_COUNT=$(nvidia-smi --query-gpu=name --format=csv,noheader | wc -l)
echo "  Detected ${GPU_COUNT} GPU(s)"
if [ "${GPU_COUNT}" -lt 1 ]; then
  echo "  ERROR: no NVIDIA GPU detected."
  exit 1
fi
if [ "${GPU_COUNT}" -lt 2 ]; then
  echo "  NOTE: fewer than 2 GPUs; multi-GPU launch will not activate."
fi

echo "Python + torch check..."
if [ -d "${VENV_PATH}" ]; then
  # shellcheck source=/dev/null
  source "${VENV_PATH}/bin/activate"
else
  python3 -m venv "${VENV_PATH}"
  # shellcheck source=/dev/null
  source "${VENV_PATH}/bin/activate"
fi

python3 -c "
import torch
n = torch.cuda.device_count()
print(f'  torch={torch.__version__}  CUDA={torch.version.cuda}  GPUs={n}')
for i in range(n):
    p = torch.cuda.get_device_properties(i)
    gb = p.total_memory / (1024 ** 3)
    print(f'  GPU {i}: {p.name}  {gb:.2f} GB VRAM')
assert torch.cuda.is_available(), 'CUDA not available'
assert n >= 1, 'No GPUs found'
"

echo "Installing dependencies..."
cd "${REPO_ROOT}"
pip install --quiet --upgrade pip
if [ -f "${REQ_FILE}" ]; then
  echo "  Using gnn/gpu/cuda124.txt"
  pip install --quiet -r "${REQ_FILE}"
else
  echo "  ERROR: ${REQ_FILE} not found"
  exit 1
fi

echo "Setting GPU environment variables..."
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}"
export NCCL_P2P_DISABLE=0
export NCCL_IB_DISABLE=1
export NCCL_DEBUG=WARN
export OMP_NUM_THREADS=12
export TORCH_NCCL_BLOCKING_WAIT=1
export PYTHONUNBUFFERED=1

if [ "${GPU_COUNT}" -ge 2 ]; then
  echo "Verifying GPU P2P copy..."
  python3 -c "
import torch
assert torch.cuda.device_count() >= 2, 'Need >=2 GPUs for the P2P check'
t0 = torch.ones(4, device='cuda:0')
t1 = t0.to('cuda:1')
print(f'  P2P tensor copy: cuda:0 -> cuda:1 OK ({t1.sum().item():.0f})')
"
fi

TS=$(date +%Y%m%d_%H%M%S)
RUN_LOG="${LOG_DIR}/graph_sage_gpu_${TS}.log"
echo ""
echo "==========================================="
echo " LAUNCHING single-GPU GraphSAGE smoke — ${TS}"
echo " Log: ${RUN_LOG}"
echo " Monitor GPU: nvidia-smi dmon -s u"
echo "==========================================="
echo ""

cd "${REPO_ROOT}"
CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}" \
OMP_NUM_THREADS=12 \
PYTHONUNBUFFERED=1 \
python3 gnn/gpu/run_single_gpu_graphsage.py "$@" \
  2>&1 | tee "${RUN_LOG}"

echo ""
echo "==========================================="
echo " Run complete — $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo " Output log: ${RUN_LOG}"
echo "==========================================="
