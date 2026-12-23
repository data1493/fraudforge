# FraudForge app

Local screens for detection, scoring, and CSV/JSON lead export. This folder is the operator face. It is not a stranger CLI. The app imports the Python modules.

`GET /api/home` is emitter-only: it refuses a `db` query. Ranked leads are review aids, not findings. No `.db`. No external data. No SMTP.

## How to run

```bash
git clone https://github.com/data1493/fraudforge.git
cd fraudforge
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r ui/requirements.txt -r requirements-ml.txt
uvicorn ui.server:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. The pill at the top left should change from **Checking…** to **Online**. Score billing leads, then export ranked review leads as CSV or JSON. Press **Ctrl+C** to stop the server.

If port 8765 is busy, start the server on another free port and open that URL. For example: `uvicorn ui.server:app --host 127.0.0.1 --port 8766`, then open http://127.0.0.1:8766.

`GET /api/home` refuses a `db` query. `/api/ml-desk/train` and `/api/ml-desk/promote` return 403 for any method, body, letter case, trailing slash, or percent-encoding.

Lead export is CSV or JSON only (`POST /api/detection/export`). The app does not download a single-provider case file.

## Browser safety

The app has no login, so it defends the browser side itself (`ui/server.py`, `local_only_guard`):

- **Host allowlist.** Every request must name `127.0.0.1`, `localhost`, or `[::1]` on the port the server listens on. The default `uvicorn ui.server:app --port 8765` listens on IPv4 loopback only; to use `http://[::1]:8765`, start it with `--host ::1`. Anything else (for example a DNS-rebinding page, or opening the app by a LAN IP) gets 403. To allow another host name on purpose, set `FRAUDFORGE_ALLOWED_HOSTS=name1,name2`.
- **Same-origin writes only.** `POST`/`PUT`/`PATCH`/`DELETE` must come from the app's own page: a foreign `Origin` or `Referer`, `Origin: null`, or `Sec-Fetch-Site: cross-site` gets 403. Requests with a body must be `Content-Type: application/json` (else 415). Scripts and `curl` that send no `Origin` still work.
- **Headers.** Every response carries a strict `Content-Security-Policy` (scripts, styles, and fetches from this origin only; no framing), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.
- **No markup injection.** The page escapes every server string it renders (including `'`).
- **No internals.** API JSON never carries absolute paths (workspace paths outside the repo show as `$FRAUDFORGE_WORKSPACE/...`), and unexpected errors return a short JSON message instead of a traceback.
- **Size caps.** Request bodies over 1 MB, and queries or paths over 8 KB, get 413 without the request being echoed back. Echoed search queries are cut at 200 characters.
- **No symlink escapes.** Lead files skip symlinks and only read regular files that resolve inside the workspace.
- **Bad input is a 400.** A malformed body or a NUL byte in a path returns 400 with a short message, never a 500.
- **Runtime files.** Detection lead JSON and CSV/JSON export files are written atomically under a lock.

## Tests

```bash
pip install -r ui/requirements.txt -r requirements-ml.txt -r requirements-dev.txt
pytest
```
