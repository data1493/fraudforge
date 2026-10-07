#!/usr/bin/env bash
# One-command quickstart: create .venv, install, start the app, open the browser.
#
#   ./scripts/demo.sh            # start on http://127.0.0.1:8765 and open it (Ctrl+C stops)
#   ./scripts/demo.sh --check    # start, click the demo path over HTTP, stop (no browser)
#
# Env: PORT (default 8765), PYTHON (default: python3.11, else python3 >= 3.11),
#      FF_NO_OPEN=1 to skip opening a browser. Synthetic fixtures only; nothing is sent.
set -euo pipefail

cd "$(dirname "$0")/.."
PORT="${PORT:-8765}"
BASE="http://127.0.0.1:${PORT}"

pick_python() {
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return; fi
  for cand in python3.11 python3.12 python3.13 python3; do
    if command -v "$cand" >/dev/null 2>&1 &&
       "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      echo "$cand"; return
    fi
  done
  echo "demo.sh: need Python 3.11 or newer (see README > Prerequisites)" >&2
  exit 1
}

if [ ! -x .venv/bin/python ]; then
  PY="$(pick_python)"
  echo "demo.sh: creating .venv with $("$PY" --version 2>&1)"
  "$PY" -m venv .venv
fi
echo "demo.sh: installing app requirements into .venv"
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r ui/requirements.txt

if (exec 3<>"/dev/tcp/127.0.0.1/${PORT}") 2>/dev/null; then
  echo "demo.sh: port ${PORT} is already in use; set PORT=8766 (or stop the other server)" >&2
  exit 1
fi

if [ "${1:-}" = "--check" ]; then
  # In-process server on a thread, so the check needs no signals to stop it.
  exec .venv/bin/python - "$PORT" <<'PY'
import json, sys, threading, time, urllib.error, urllib.request
import uvicorn

port = int(sys.argv[1])
base = f"http://127.0.0.1:{port}"
server = uvicorn.Server(uvicorn.Config("ui.server:app", host="127.0.0.1", port=port, log_level="warning"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()

def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (urllib.error.URLError, OSError):
        return 0, {}

for _ in range(120):
    if call("GET", "/api/health")[0] == 200:
        break
    time.sleep(0.25)

steps = [
    ("health", "GET", "/api/health", None, 200),
    ("demo ready", "POST", "/api/run/demo", {"kind": "ready"}, 200),
    ("build package", "POST", "/api/run/builder", {"mode": "ready"}, 200),
    ("review", "POST", "/api/run/review", {}, 200),
    ("locked send", "POST", "/api/send", {"explicit_approval": True}, 403),
]
ok = True
for name, method, path, body, want in steps:
    code, payload = call(method, path, body)
    extra = ""
    if name == "review":
        extra = f" (Package score {(payload.get('strength') or {}).get('total')})"
    print(f"demo.sh --check: {name}: {code}{extra}")
    ok = ok and code == want
server.should_exit = True
thread.join(timeout=15)
print("demo.sh --check: ok" if ok else "demo.sh --check: FAIL")
sys.exit(0 if ok else 1)
PY
fi

if [ "${FF_NO_OPEN:-0}" != 1 ]; then
  # Open the browser once the server answers (gives up after about 30 s).
  (
    for _ in $(seq 1 60); do
      if .venv/bin/python -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=1)' \
           "$BASE/api/health" 2>/dev/null; then
        for opener in xdg-open open; do
          if command -v "$opener" >/dev/null 2>&1; then "$opener" "$BASE" >/dev/null 2>&1 || true; break; fi
        done
        exit 0
      fi
      sleep 0.5
    done
  ) &
fi

echo "demo.sh: FraudForge at ${BASE}  (Ctrl+C to stop)"
exec .venv/bin/python -m uvicorn ui.server:app --host 127.0.0.1 --port "$PORT" --log-level warning
