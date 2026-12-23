#!/usr/bin/env bash
# Train the tiny CPU GraphSAGE reference on synthetic nodes and write the draft.
#
#   ./gnn/demo.sh
#   PYTHON=/path/to/python ./gnn/demo.sh --out gnn/demo_report.md
#
# Install first: python -m pip install -r requirements-gnn.txt
# Nodes use NPIs 0000000000-0000000999. Nothing is sent.
set -euo pipefail

cd "$(dirname "$0")/.."
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export MKL_NUM_THREADS="${MKL_NUM_THREADS:-1}"
export KMP_DUPLICATE_LIB_OK="${KMP_DUPLICATE_LIB_OK:-TRUE}"

# Prefer an explicit PYTHON, then the active venv interpreter, then python3.
if [ -n "${PYTHON:-}" ]; then
  PY="${PYTHON}"
elif [ -n "${VIRTUAL_ENV:-}" ] && [ -x "${VIRTUAL_ENV}/bin/python" ]; then
  PY="${VIRTUAL_ENV}/bin/python"
else
  PY="python3"
fi
exec "$PY" -m gnn.demo "$@"
