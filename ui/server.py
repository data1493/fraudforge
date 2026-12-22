"""Phase 7 local web UI — app, not a stranger CLI.

Serves the dark SPA and a thin FastAPI that **imports** allow-listed
kernel modules. Does not reimplement Strength / package builder / gates in JS.
Does not open ``.db``. Does not browse external data. explicit approval send is DISABLED.

Run from repo root::

    pip install -r ui/requirements.txt
    uvicorn ui.server:app --host 127.0.0.1 --port 8765

Not a stranger CLI. See ui/README.md.

Browser safety (local app, no login):

* Locked routes (/api/send, /api/commercial/send, /api/ml-desk/train,
  /api/ml-desk/promote) answer 403 before routing, for any method, body,
  case, trailing slash, or percent-encoding.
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
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from ui.kernel import (
    PLAIN_NO_DOWNLOAD,
    UiError,
    case_search,
    commercial_surface,
    diligence,
    enforcement_timeline,
    get_started,
    health,
    home,
    how_to_run,
    hunger_rank,
    list_artifacts,
    list_progress,
    list_workspaces,
    ml_desk,
    ml_desk_score,
    detection_export,
    detection_score,
    detection_status,
    package_download,
    package_preview,
    people_map,
    refuse_ml_train,
    refuse_send,
    scrub_public,
    review_latest,
    run_demo,
    run_builder,
    run_one,
    save_workspace,
    similar_npis,
    watch_list,
    watch_list_pin,
    why_this_score,
)

STATIC = Path(__file__).resolve().parent / "static"

LOCKED_SEND_PATHS = frozenset({"/api/send", "/api/commercial/send"})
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
        "Local app around the kernel. Calls packages.feedstock_gate, "
        "packages.package_builder, packages.strength, commercial.wrapper, hunger.ranker. "
        "No send. No .db. No external data. Not a stranger CLI."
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
                    "sent_written": False,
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
        "sent_written": False,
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
    if path in LOCKED_SEND_PATHS:
        flag = False
        try:
            raw = await request.body()
            if raw and len(raw) <= 65536:
                import json as _json

                parsed = _json.loads(raw)
                flag = isinstance(parsed, dict) and bool(parsed.get("explicit_approval"))
        except Exception:  # noqa: BLE001 - any body still gets the same 403
            flag = False
        response = JSONResponse(
            status_code=403, content={"detail": scrub_public(refuse_send(explicit_approval=flag))}
        )
    elif path in LOCKED_ML_PATHS:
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
                "sent_written": False,
                "db": False,
                "external": False,
            }
        },
        headers=SECURITY_HEADERS,
    )


class BuilderBody(BaseModel):
    mode: str = Field(default="ready", pattern="^(ready|bounce|pull)$")


class RunBody(BaseModel):
    kind: str | None = None
    mode: str | None = None


class ScoreBody(BaseModel):
    query: str | None = None
    batch: str | None = None
    selected: list[str] | None = None
    action: str | None = None


class DetectionScoreBody(BaseModel):
    profile: str | None = None
    kind: str | None = None
    model: str | None = None
    synthetic: bool = True


class DetectionExportBody(BaseModel):
    format: str | None = None


class WatchBody(BaseModel):
    npi: str | None = None
    case_id: str | None = None
    action: str | None = None
    explicit_approval: bool = False
    explicit_approval_send_enabled: bool = False
    unlock_send: bool = False
    send_enabled: bool = False


class WorkspaceBody(BaseModel):
    name: str | None = None
    filters: dict[str, Any] | None = None
    selected_case: str | None = None
    room: str | None = None
    layout: dict[str, Any] | None = None
    action: str | None = None
    explicit_approval: bool = False
    explicit_approval_send_enabled: bool = False
    unlock_send: bool = False
    send_enabled: bool = False


def _explicit_approval_extra(body: WatchBody | WorkspaceBody | None) -> dict[str, Any]:
    if body is None:
        return {}
    return {
        "explicit_approval": bool(body.explicit_approval),
        "explicit_approval_send_enabled": bool(body.explicit_approval_send_enabled),
        "unlock_send": bool(body.unlock_send),
        "send_enabled": bool(body.send_enabled),
    }


def _refuse_db_query(kernel: str) -> dict[str, Any]:
    return {
        "kernel": kernel,
        "found": False,
        "error": "This room does not accept a db path. --db is emitter-only.",
        "explicit_approval_send": False,
        "sent_written": False,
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
    if "db" in request.query_params or request.query_params.get("--db"):
        raise HTTPException(
            status_code=400,
            detail={
                "kernel": "ui.kernel.home",
                "error": "Home does not accept a db path. --db is emitter-only.",
                "packages_sold": None,
                "explicit_approval_send": {
                    "enabled": False,
                    "label": "Your approval to send",
                    "locked": True,
                    "helper": "Lawyer send only · locked here",
                },
                "sent_written": False,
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
                "sales": "—",
                "watch": "Watch list · not send",
                "extra_packs": "Extra packs off",
                "closed": "Closed · enforced",
                "case_data_ready": False,
                "builder_button_label": "Build package",
                "explicit_approval_send": {
                    "enabled": False,
                    "label": "Your approval to send",
                    "locked": True,
                    "helper": "Lawyer send only · locked here",
                },
                "kernel": "ui.kernel.home",
                "reachable": False,
                "status": "offline",
                "packages_sold": None,
                "score_is_send": False,
                "sent_written": False,
                "db": False,
                "external": False,
                "error": str(exc),
            },
        ) from exc


@app.post("/api/demo/{kind}")
def api_demo(kind: str) -> dict[str, Any]:
    if kind not in {"ready", "bounce"}:
        raise HTTPException(status_code=404, detail="demo kind must be ready or bounce")
    try:
        return run_demo(kind)  # type: ignore[arg-type]
    except (UiError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/build")
def api_build(body: BuilderBody | None = None) -> dict[str, Any]:
    mode = (body.mode if body else "ready")
    try:
        return run_builder(mode)  # type: ignore[arg-type]
    except (UiError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "status": "failed",
                "error": str(exc) if isinstance(exc, UiError) else "Package builder failed to read its input.",
                "sent_written": False,
                "db": False,
                "external": False,
            },
        ) from exc


@app.get("/api/review")
def api_review(record: int = 0) -> dict[str, Any]:
    """Score the newest draft. A GET never writes: no Progress row, ever.

    ``record`` is accepted for old links but ignored; a cross-site ``<img>``
    must not be able to add rows. The Review button uses POST /api/run/review.
    """
    return review_latest(record=False)


def _package_download_refused(preview: dict[str, Any] | None = None) -> dict[str, Any]:
    display = (preview or {}).get("display") or {}
    return {
        "kernel": "ui.kernel.package_download",
        "found": bool((preview or {}).get("found")),
        "eligible": False,
        "download_enabled": False,
        "helper": display.get("download_helper") or PLAIN_NO_DOWNLOAD,
        "sent_written": False,
        "db": False,
        "external": False,
        "explicit_approval_send": False,
        "display": {
            "title": display.get("title") or "Package preview",
            "download": display.get("download") or "Download pack",
            "download_helper": display.get("download_helper") or PLAIN_NO_DOWNLOAD,
        },
    }


@app.get("/api/preview")
@app.get("/api/package")
def api_package(path: str | None = None) -> dict[str, Any]:
    """Counsel-ready pack preview. Score only after real score_package."""
    if path is not None and ("\x00" in path or len(path) > 512):
        raise HTTPException(
            status_code=400,
            detail={
                "found": False,
                "eligible": False,
                "download_enabled": False,
                "error": "Not a package path.",
                "sent_written": False,
                "db": False,
                "external": False,
            },
        )
    try:
        return package_preview(rel_path=path)
    except (UiError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "found": False,
                "eligible": False,
                "download_enabled": False,
                "error": str(exc),
                "sent_written": False,
                "db": False,
                "external": False,
            },
        ) from exc


@app.get("/api/package/download")
def api_package_download(path: str | None = None) -> FileResponse:
    """Download the kernel-eligible draft. Fail closed. Never a send."""
    if path is not None and ("\x00" in path or len(path) > 512):
        raise HTTPException(
            status_code=400,
            detail={**_package_download_refused(None), "error": "Not a package path."},
        )
    try:
        preview = package_preview(rel_path=path)
        packed = package_download(rel_path=path)
    except (UiError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail={**_package_download_refused(None), "error": "Not a package path."},
        ) from exc
    if packed is None:
        raise HTTPException(status_code=404, detail=_package_download_refused(preview))
    dest = packed["path"]
    return FileResponse(
        path=dest,
        filename=packed["filename"],
        media_type=packed["media_type"],
    )


@app.get("/api/commercial")
def api_commercial() -> dict[str, Any]:
    """Read-only. The Commercial button records via POST /api/run/commercial."""
    return commercial_surface(record=False)


@app.get("/api/guide")
@app.get("/api/get-started")
def api_guide() -> dict[str, Any]:
    """Get started path. Six steps. Never a send step."""
    return get_started()


@app.get("/api/diligence")
def api_diligence() -> dict[str, Any]:
    """Honest commercial facts. UNKNOWN stays UNKNOWN. No invented sold."""
    return diligence()


@app.get("/api/how-to-run")
def api_how_to_run() -> dict[str, Any]:
    """Buyer-plain clone → venv → uvicorn."""
    return how_to_run()


@app.get("/api/hunger")
def api_hunger() -> dict[str, Any]:
    try:
        return hunger_rank()
    except UiError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "ok": False,
                "status": "failed",
                "error": str(exc),
                "sent_written": False,
                "db": False,
                "external": False,
            },
        ) from exc


@app.get("/api/people-map")
def api_people_map(request: Request, seed: str | None = None) -> dict[str, Any]:
    """People map. Snapshot only (ui/people_map.v0.json). Never invent edges."""
    if "db" in request.query_params or request.query_params.get("--db"):
        raise HTTPException(
            status_code=400,
            detail={
                "kernel": "ui.kernel.people_map",
                "found": False,
                "nodes": [],
                "edges": [],
                "error": "People map does not accept a db path. --db is emitter-only.",
                "explicit_approval_send": False,
                "sent_written": False,
                "db": False,
                "external": False,
            },
        )
    if seed is not None and (".." in seed or seed.endswith((".db", ".duckdb"))):
        raise HTTPException(
            status_code=400,
            detail={
                "found": False,
                "nodes": [],
                "edges": [],
                "error": "People map does not accept a db path. --db is emitter-only.",
                "db": False,
                "external": False,
            },
        )
    return people_map(seed=seed)


@app.get("/api/ml-desk")
def api_ml_desk() -> dict[str, Any]:
    """ML desk. Cases + last attempt banner. No invented scores. Not a promote."""
    return ml_desk()


@app.post("/api/ml-desk/score")
def api_ml_desk_score(body: ScoreBody | None = None) -> dict[str, Any]:
    """Score now / batch via packages.strength.score_package. Fail closed."""
    query = None
    batch = None
    selected = None
    action = None
    if body:
        query = body.query
        batch = body.batch
        selected = body.selected
        action = body.action
    return ml_desk_score(
        query=query, batch=batch, selected=selected, action=action
    )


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


@app.get("/api/case-search")
def api_case_search(request: Request, q: str | None = None) -> dict[str, Any]:
    """Case search. builder_out / review / demo / fixture only. Never invent hits."""
    if _db_query_refused(request):
        raise HTTPException(status_code=400, detail=_refuse_db_query("ui.kernel.case_search"))
    query = q if q is not None else request.query_params.get("query")
    return case_search(query=query)


@app.get("/api/watch-list")
def api_watch_list(request: Request) -> dict[str, Any]:
    """Watch list board. On-call + local pins. Watch ≠ send."""
    if _db_query_refused(request):
        raise HTTPException(status_code=400, detail=_refuse_db_query("ui.kernel.watch_list"))
    return watch_list()


@app.post("/api/watch-list")
def api_watch_list_pin(body: WatchBody | None = None) -> dict[str, Any]:
    """Pin / unpin local interest. Ignores explicit_approval. Never a send."""
    npi = body.npi if body else None
    case_id = body.case_id if body else None
    action = body.action if body else None
    return watch_list_pin(
        npi=npi,
        case_id=case_id,
        action=action,
        explicit_approval=bool(body.explicit_approval) if body else False,
        extra=_explicit_approval_extra(body),
    )


@app.get("/api/why-this-score")
def api_why_this_score(request: Request, q: str | None = None) -> dict[str, Any]:
    """Explain a Package score from real score_package only."""
    if _db_query_refused(request):
        raise HTTPException(
            status_code=400, detail=_refuse_db_query("ui.kernel.why_this_score")
        )
    query = q if q is not None else request.query_params.get("query")
    return why_this_score(query=query)


@app.get("/api/enforcement-timeline")
def api_enforcement_timeline(request: Request, seed: str | None = None) -> dict[str, Any]:
    """Enforcement events from people_map snapshot only. Never invent."""
    if _db_query_refused(request):
        raise HTTPException(
            status_code=400,
            detail=_refuse_db_query("ui.kernel.enforcement_timeline"),
        )
    if seed is not None and (".." in seed or seed.endswith((".db", ".duckdb"))):
        raise HTTPException(
            status_code=400,
            detail=_refuse_db_query("ui.kernel.enforcement_timeline"),
        )
    return enforcement_timeline(seed=seed)


@app.get("/api/workspaces")
def api_workspaces(request: Request) -> dict[str, Any]:
    """Saved local views. No cloud account."""
    if _db_query_refused(request):
        raise HTTPException(
            status_code=400, detail=_refuse_db_query("ui.kernel.list_workspaces")
        )
    return list_workspaces()


@app.post("/api/workspaces")
def api_workspaces_save(body: WorkspaceBody | None = None) -> dict[str, Any]:
    """Save / drop a named local view. Fail closed. Never a send.

    An invalid name or snapshot is a 400 (the body still lists saved views).
    """
    result = save_workspace(
        name=body.name if body else None,
        filters=body.filters if body else None,
        selected_case=body.selected_case if body else None,
        room=body.room if body else None,
        layout=body.layout if body else None,
        action=body.action if body else None,
        explicit_approval=bool(body.explicit_approval) if body else False,
        extra=_explicit_approval_extra(body),
    )
    if result.pop("invalid", False):
        raise HTTPException(status_code=400, detail=result)
    return result


@app.get("/api/similar-npis")
def api_similar_npis(request: Request, npi: str | None = None) -> dict[str, Any]:
    """Similar NPIs shell. Not wired. Never invent neighbors."""
    if _db_query_refused(request):
        raise HTTPException(
            status_code=400, detail=_refuse_db_query("ui.kernel.similar_npis")
        )
    if npi is not None and (".." in npi or npi.endswith((".db", ".duckdb"))):
        raise HTTPException(
            status_code=400, detail=_refuse_db_query("ui.kernel.similar_npis")
        )
    return similar_npis(npi=npi)


@app.get("/api/progress")
def api_progress() -> dict[str, Any]:
    return list_progress()


@app.get("/api/artifacts")
def api_artifacts() -> dict[str, Any]:
    """List Drafts / Ready for review / fixture-flagged outputs. No send."""
    return list_artifacts()


@app.post("/api/run/{action}")
def api_run(action: str, body: RunBody | None = None) -> dict[str, Any]:
    """One-click Demo / Build package / Review / Commercial against the kernel."""
    if action not in {"demo", "build", "builder", "review", "commercial"}:
        raise HTTPException(
            status_code=404,
            detail="run action must be demo, build (or builder), review, or commercial",
        )
    kernel_action = "builder" if action in {"build", "builder"} else action
    try:
        return run_one(
            kernel_action,
            kind=body.kind if body else None,
            mode=body.mode if body else None,
        )
    except UiError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "status": "failed",
                "error": str(exc),
                "sent_written": False,
                "db": False,
                "external": False,
            },
        ) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "status": "failed",
                "error": str(exc),
                "sent_written": False,
                "db": False,
                "external": False,
            },
        ) from exc


@app.post("/api/commercial/send")
@app.post("/api/send")
def api_send(request: Request) -> dict[str, Any]:
    """Always refuse. explicit approval send DISABLED. Does not write sent/.

    No body model on purpose: a malformed or wrong-typed body must still get
    403, never 422. (The guard middleware answers first in any case.)
    """
    payload = refuse_send(explicit_approval=False)
    raise HTTPException(status_code=403, detail=payload)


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
        "no send; private database not in this clone\n"
        "http://127.0.0.1:8765"
    )
    uvicorn.run("ui.server:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
