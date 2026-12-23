"""Local detection web UI — app, not a stranger CLI.

Serves the dark SPA and a thin FastAPI that **imports** allow-listed
kernel modules. Scores billing-code rows and exports ranked review leads
as CSV or JSON. Does not open ``.db``. Does not browse external data.

Run from repo root::

    pip install -r ui/requirements.txt -r requirements-ml.txt
    uvicorn ui.server:app --host 127.0.0.1 --port 8765

Not a stranger CLI. See ui/README.md.

Browser safety (local app, no login):

* Locked routes (/api/ml-desk/train, /api/ml-desk/promote) answer 403
  before routing, for any method, body, case, trailing slash, or
  percent-encoding.
* Host allowlist on every request (127.0.0.1 / localhost / [::1]); blocks
  DNS-rebinding pages from reading or writing the API.
* Origin / Referer / Sec-Fetch-Site check on every state-changing request,
  and JSON-only bodies, so another web page the user visits cannot POST here.
* CSP, X-Frame-Options DENY, X-Content-Type-Options nosniff on every response.
* API JSON is scrubbed of absolute repo / workspace / home paths.
"""

from __future__ import annotations

import functools
import os
import posixpath
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from ui.kernel import (
    UiError,
    detection_export,
    detection_score,
    detection_status,
    get_started,
    health,
    home,
    how_to_run,
    refuse_ml_train,
    scrub_public,
)

STATIC = Path(__file__).resolve().parent / "static"

LOCKED_ML_PATHS = frozenset({"/api/ml-desk/train", "/api/ml-desk/promote"})
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _publicize(endpoint):
    """Wrap a route so every dict it returns is scrubbed of absolute paths."""

    @functools.wraps(endpoint)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        return scrub_public(endpoint(*args, **kwargs))

    return wrapper


class PublicRoute(APIRoute):
    """APIRoute whose JSON never carries absolute repo / workspace / home paths."""

    def __init__(self, path: str, endpoint, **kwargs: Any) -> None:
        super().__init__(path, _publicize(endpoint), **kwargs)


app = FastAPI(
    title="FraudForge",
    version="1.0.0",
    description=(
        "Local detection app. Scores billing-code rows and exports ranked "
        "review leads as CSV or JSON. No .db. No external data. Not a stranger CLI."
    ),
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.router.route_class = PublicRoute

MAX_BODY_BYTES = 1024 * 1024
MAX_QUERY_BYTES = 8 * 1024
MAX_PATH_BYTES = 2 * 1024


class SizeCap:
    """Outermost ASGI guard: 413 for bodies over 1 MB or queries over 8 KB.

    Bodies are read (up to the cap) before the app sees them, so chunked
    uploads without Content-Length are capped too. The 413 never echoes the
    request back.
    """

    def __init__(self, app) -> None:
        self.inner = app

    async def _refuse(self, send, status: int, error: str) -> None:
        import json as _json

        body = _json.dumps(
            {
                "detail": {
                    "ok": False,
                    "error": error,
                    "db": False,
                    "external": False,
                }
            }
        ).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"connection", b"close"),
        ] + [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in SECURITY_HEADERS.items()]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.inner(scope, receive, send)
            return
        raw_path = scope.get("raw_path") or str(scope.get("path", "")).encode("utf-8", "replace")
        if len(scope.get("query_string") or b"") > MAX_QUERY_BYTES or len(raw_path) > MAX_PATH_BYTES:
            await self._refuse(send, 413, "Request too large: query or path over 8 KB.")
            return
        length = None
        for key, value in scope.get("headers") or []:
            if key.lower() == b"content-length":
                try:
                    length = int(value.decode("latin-1").strip())
                except ValueError:
                    await self._refuse(send, 400, "Bad Content-Length.")
                    return
        if length is not None and length > MAX_BODY_BYTES:
            await self._refuse(send, 413, "Request too large: body over 1 MB.")
            return
        if str(scope.get("method", "GET")).upper() not in UNSAFE_METHODS:
            await self.inner(scope, receive, send)
            return
        buffered = bytearray()
        while True:
            message = await receive()
            if message.get("type") == "http.disconnect":
                return
            buffered += message.get("body") or b""
            if len(buffered) > MAX_BODY_BYTES:
                await self._refuse(send, 413, "Request too large: body over 1 MB.")
                return
            if not message.get("more_body"):
                break
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(buffered), "more_body": False}
            return await receive()

        await self.inner(scope, replay, send)


def _allowed_hostnames() -> set[str]:
    extra = os.environ.get("FRAUDFORGE_ALLOWED_HOSTS", "")
    names = set(LOOPBACK_HOSTS)
    names.update(part.strip().lower() for part in extra.split(",") if part.strip())
    return names


def _split_host(value: str) -> tuple[str, int | None]:
    text = (value or "").strip().lower()
    if not text:
        return "", None
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return text, None
        name = text[: end + 1]
        rest = text[end + 1 :]
    elif text.count(":") == 1:
        name, rest = text.split(":", 1)
        rest = ":" + rest
    else:
        name, rest = text, ""
    port: int | None = None
    if rest.startswith(":") and rest[1:].isdigit():
        port = int(rest[1:])
    elif rest:
        return "", None
    return name, port


def _served_port(request: Request) -> int | None:
    server = request.scope.get("server")
    if server and len(server) > 1 and isinstance(server[1], int):
        return server[1]
    return None


def _host_ok(name: str, port: int | None, served: int | None, *, scheme: str = "http") -> bool:
    if not name or name not in _allowed_hostnames():
        return False
    if served is None:
        return True
    effective = port if port is not None else (443 if scheme == "https" else 80)
    return effective == served


def _origin_ok(value: str, served: int | None) -> bool:
    if not value or value == "null":
        return False
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return False
    name, port = _split_host(parts.netloc)
    return _host_ok(name, port, served, scheme=parts.scheme)


def _normalized_path(raw: str) -> str:
    text = raw or "/"
    for _ in range(3):
        decoded = unquote(text)
        if decoded == text:
            break
        text = decoded
    text = text.replace("\\", "/")
    text = posixpath.normpath("/" + text.lstrip("/")).lower()
    return text.rstrip("/") or "/"


def _refusal(status: int, error: str, **extra: Any) -> JSONResponse:
    detail = {
        "ok": False,
        "error": error,
        "db": False,
        "external": False,
        **extra,
    }
    return JSONResponse(status_code=status, content={"detail": scrub_public(detail)})


@app.middleware("http")
async def local_only_guard(request: Request, call_next):
    """Locks first, then Host / Origin / content-type, then security headers."""
    method = request.method.upper()
    path = _normalized_path(request.url.path)
    served = _served_port(request)

    response = None
    if path in LOCKED_ML_PATHS:
        response = JSONResponse(status_code=403, content={"detail": scrub_public(refuse_ml_train())})
    else:
        name, port = _split_host(request.headers.get("host", ""))
        if not _host_ok(name, port, served, scheme=request.url.scheme):
            response = _refusal(
                403,
                "Host not allowed. Open the app at http://127.0.0.1:8765 "
                "(set FRAUDFORGE_ALLOWED_HOSTS to add a host).",
            )
        elif method in UNSAFE_METHODS:
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            fetch_site = (request.headers.get("sec-fetch-site") or "").lower()
            if origin is not None:
                allowed = _origin_ok(origin, served)
            elif referer:
                allowed = _origin_ok(referer, served)
            else:
                # Non-browser clients (curl, tests) send no Origin. Browsers
                # always send Origin or Sec-Fetch-Site on cross-site POSTs.
                allowed = fetch_site in {"", "same-origin", "none"}
            if not allowed:
                response = _refusal(
                    403, "Cross-site request refused. This app only accepts its own page."
                )
            else:
                ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
                length = request.headers.get("content-length")
                has_body = bool(length and length.strip() not in {"", "0"}) or bool(
                    request.headers.get("transfer-encoding")
                )
                if has_body and ctype != "application/json":
                    response = _refusal(415, "Send JSON (Content-Type: application/json).")
    if response is None:
        response = await call_next(request)
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


@app.exception_handler(StarletteHTTPException)
async def public_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": scrub_public(exc.detail)},
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def public_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    rows = []
    for err in exc.errors():
        rows.append(
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
        )
    return JSONResponse(
        status_code=422,
        content={"detail": scrub_public({"error": "Request body or query is not valid.", "errors": rows})},
    )


@app.exception_handler(Exception)
async def public_server_error(request: Request, exc: Exception) -> JSONResponse:
    """Last resort: no traceback, no paths, no exception text to the browser."""
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "ok": False,
                "status": "failed",
                "error": "Internal error. See the server console.",
                "db": False,
                "external": False,
            }
        },
        headers=SECURITY_HEADERS,
    )


class DetectionScoreBody(BaseModel):
    profile: str | None = None
    kind: str | None = None
    model: str | None = None
    synthetic: bool = True


class DetectionExportBody(BaseModel):
    format: str | None = None


def _refuse_db_query(kernel: str) -> dict[str, Any]:
    return {
        "kernel": kernel,
        "found": False,
        "error": "This room does not accept a db path. --db is emitter-only.",
        "db": False,
        "external": False,
    }


def _db_query_refused(request: Request) -> bool:
    return "db" in request.query_params or bool(request.query_params.get("--db"))


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return health()


@app.get("/api/home")
def api_home(request: Request) -> dict[str, Any]:
    """Home. Emitter-only. Never accepts or opens a db path."""
    if _db_query_refused(request):
        raise HTTPException(
            status_code=400,
            detail={
                "kernel": "ui.kernel.home",
                "error": "Home does not accept a db path. --db is emitter-only.",
                "db": False,
                "external": False,
            },
        )
    try:
        return home()
    except (UiError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "ok": False,
                "app_status": "Offline",
                "kernel": "ui.kernel.home",
                "reachable": False,
                "status": "offline",
                "db": False,
                "external": False,
                "error": str(exc),
            },
        ) from exc


@app.get("/api/guide")
@app.get("/api/get-started")
def api_guide() -> dict[str, Any]:
    """Get started path for detection, scoring, and CSV/JSON export."""
    return get_started()


@app.get("/api/how-to-run")
def api_how_to_run() -> dict[str, Any]:
    """Clone → venv → uvicorn."""
    return how_to_run()


@app.post("/api/ml-desk/train")
@app.post("/api/ml-desk/promote")
def api_ml_desk_train() -> dict[str, Any]:
    """Live train / promote stay gated. (The guard middleware answers first.)"""
    payload = refuse_ml_train()
    raise HTTPException(status_code=403, detail=payload)


@app.get("/api/detection")
def api_detection_status() -> dict[str, Any]:
    """Detection scoring availability. Native models only. Train stays locked."""
    return detection_status()


@app.post("/api/detection/score")
def api_detection_score(body: DetectionScoreBody | None = None) -> dict[str, Any]:
    """Safe billing-code scoring hook. Falls back when ML extras are missing."""
    profile = None
    kind = None
    model = None
    synthetic = True
    if body:
        profile = body.profile
        kind = body.kind
        model = body.model
        synthetic = body.synthetic
    if model is not None and ("\x00" in model or len(model) > 512):
        raise HTTPException(
            status_code=400,
            detail={
                "ok": False,
                "scored": False,
                "error": "Not a model path.",
                "db": False,
                "external": False,
            },
        )
    return detection_score(
        profile=profile, kind=kind, model=model, synthetic=synthetic
    )


@app.post("/api/detection/export")
def api_detection_export(body: DetectionExportBody | None = None) -> dict[str, Any]:
    """Neutral CSV or JSON lead export."""
    fmt = "csv"
    if body and body.format:
        fmt = body.format
    return detection_export(fmt=fmt)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


# Added last, so it wraps everything (including the local-only guard).
app.add_middleware(SizeCap)


def main() -> None:
    """Optional helper. Prefer ``uvicorn ui.server:app --port 8765``."""
    import uvicorn

    print(
        "FraudForge app\n"
        "detection, scoring, and CSV/JSON lead export\n"
        "http://127.0.0.1:8765"
    )
    uvicorn.run("ui.server:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
