# FraudForge app

Local screens for demo, package build, review, and commercial tiles. This folder is the operator face. It is not a stranger CLI. The app imports the Python modules. It does not send.

`GET /api/home` and `GET /api/people-map` are emitter-only: each refuses a `db` query. Review calls `packages.strength.score_package`. Pillar bars in the browser are display-only. They are never JS Strength. Progress rows stay Strength-null.

**Packages sold = 0.** A high score is a lead for review, not a finding. Send stays off. No `.db`. No external data. No SMTP.

## How to run

```bash
git clone https://github.com/data1493/fraudforge.git
cd fraudforge
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r ui/requirements.txt
uvicorn ui.server:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. The pill at the top left should change from **Checking…** to **Online**; the top-level [README](../README.md#quick-start) lists what to click and what success looks like. Press **Ctrl+C** to stop the server.

`GET /api/home` and `GET /api/people-map` refuse a `db` query. `/api/commercial/send`, `/api/send`, `/api/ml-desk/train`, and `/api/ml-desk/promote` return 403 for any method, body, letter case, trailing slash, or percent-encoding.

## Browser safety

The app has no login, so it defends the browser side itself (`ui/server.py`, `local_only_guard`):

- **Host allowlist.** Every request must name `127.0.0.1`, `localhost`, or `[::1]` on the port the server listens on. The default `uvicorn ui.server:app --port 8765` listens on IPv4 loopback only; to use `http://[::1]:8765`, start it with `--host ::1`. Anything else (for example a DNS-rebinding page, or opening the app by a LAN IP) gets 403. To allow another host name on purpose, set `FRAUDFORGE_ALLOWED_HOSTS=name1,name2`.
- **Same-origin writes only.** `POST`/`PUT`/`PATCH`/`DELETE` must come from the app's own page: a foreign `Origin` or `Referer`, `Origin: null`, or `Sec-Fetch-Site: cross-site` gets 403. Requests with a body must be `Content-Type: application/json` (else 415). Scripts and `curl` that send no `Origin` still work.
- **Headers.** Every response carries a strict `Content-Security-Policy` (scripts, styles, and fetches from this origin only; no framing), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.
- **No markup injection.** The page escapes every server string it renders (including `'`). Saved-view names are limited to 1–64 letters, digits, spaces, dots, dashes, and underscores; watch pins to NPI or case-id characters.
- **No internals.** API JSON never carries absolute paths (workspace paths outside the repo show as `$FRAUDFORGE_WORKSPACE/...`), and unexpected errors return a short JSON message instead of a traceback.
- **Reads never write.** `GET` requests (including `GET /api/review` and `GET /api/commercial`) never add a Progress row, so a cross-site `<img>` cannot touch app state. The Review and Commercial buttons record through `POST /api/run/review` and `POST /api/run/commercial`.
- **Size caps.** Request bodies over 1 MB, and queries or paths over 8 KB, get 413 without the request being echoed back. Echoed search queries are cut at 200 characters.
- **No symlink escapes.** Draft listing, preview, scoring, and download skip symlinks and only read regular files that resolve inside the workspace or the repo's review folders.
- **Bad input is a 400.** An invalid saved-view name, a malformed demo ticket, or a NUL byte in a path returns 400 with a short message, never a 500.
- **Runtime files.** Progress, last-run, watch, and saved-view JSON are written atomically under a lock, so double clicks or two servers on one workspace cannot corrupt them.

People map data is the fixture [`people_map.v0.json`](people_map.v0.json). Home tiles can read [`home_snapshot.v0.json`](home_snapshot.v0.json).

## Tests

```bash
pip install -r ui/requirements.txt -r requirements-dev.txt
pytest
```
