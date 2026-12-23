"""Thin adapters for the local detection UI.

The SPA scores billing-code rows and exports ranked review leads as CSV or JSON.
It does not open ``.db`` files, browse external data, or write packages.

App only. No ``--db``. No external data. No SMTP.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DEFAULT_OUT = Path("packages/builder_out")

PLAIN_READY = "Ready"
PLAIN_RUNNING = "Running…"
PLAIN_DONE = "Done"
PLAIN_BLOCKED = "Blocked"
RUN_DONE = "done"
RUN_BLOCKED = "blocked"
HOME_HEADLINE = "Home"
HOME_SUB = "The local app is running. Score billing-code rows and export ranked review leads as CSV or JSON."
GUIDE_TITLE = "Get started"
GUIDE_LEDE = "Follow these steps to score and export leads."
HOWTO_TITLE = "How to run"
CLONE_HELPER = "git clone https://github.com/data1493/fraudforge.git\ncd fraudforge"
VENV_HELPER = "python3.11 -m venv .venv\nsource .venv/bin/activate"
PIP_UI = "pip install -r ui/requirements.txt -r requirements-ml.txt"
UVICORN_CMD = "uvicorn ui.server:app --host 127.0.0.1 --port 8765"
APP_URL = "http://127.0.0.1:8765"
GUIDE_CTAS = ("Open Detection", "Score billing leads", "Export CSV")
PIP_ML = "pip install -r ui/requirements.txt -r requirements-ml.txt"
PLAIN_ML_EXTRAS = (
    "Install ML extras to score. Copy and run: "
    + PIP_ML
    + ". Score and export stay closed until those extras are installed."
)
PLAIN_DETECTION_MISSING = (
    "Detection scoring is not available in this clone yet. "
    "Install requirements-ml.txt after the detection modules land."
)
PLAIN_NATIVE_MODEL = "Load a native .json or .ubj XGBoost model. Pickle files are rejected."
PLAIN_NO_LEADS = "No ranked leads yet — score synthetic rows first"
DETECTION_LEADS_JSON = ".ui_detection_leads.json"
ECHO_MAX = 200
PLAIN_PROMOTE_GATED = "Live train and promote stay locked in this app."
PLAIN_MODEL_HELD = "Model not updated — kept current"
PLAIN_NOT_PROMOTE = "not a promote"


class UiError(ValueError):
    """Hard stop in the app. Not a .db open."""


_STATE_LOCK = threading.RLock()
STATE_LOCK_NAME = ".ui_state.lock"
_STATE_DEPTH = [0]


@contextmanager
def _state_guard(workspace: Path):
    """Serialize state-file read-modify-write within and across processes."""
    with _STATE_LOCK:
        handle = None
        outer = _STATE_DEPTH[0] == 0
        _STATE_DEPTH[0] += 1
        try:
            if outer:
                try:
                    workspace.mkdir(parents=True, exist_ok=True)
                    handle = open(workspace / STATE_LOCK_NAME, "a+")
                    try:
                        import fcntl  # POSIX only; Windows relies on the thread lock.

                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                    except (ImportError, OSError):
                        pass
                except OSError:
                    handle = None
            yield
        finally:
            _STATE_DEPTH[0] -= 1
            if handle is not None:
                handle.close()


def _atomic_write_text(dest: Path, text: str) -> None:
    """Write text atomically: temp file in the same dir, fsync, os.replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def echo_query(value: Any) -> Any:
    """Echo at most ECHO_MAX characters of a user query back to the browser."""
    if not isinstance(value, str) or len(value) <= ECHO_MAX:
        return value
    return value[:ECHO_MAX] + "…"


def _anchored(directory: Path) -> Path:
    """Resolve the parent but keep the last component, so a symlinked
    directory does not become the root."""
    try:
        return directory.parent.resolve() / directory.name
    except (OSError, RuntimeError, ValueError):
        return directory


def plain_file_inside(path: Path, roots: list[Path] | tuple[Path, ...]) -> bool:
    """True only for a regular, non-symlink file that resolves inside a root."""
    try:
        if "\x00" in str(path) or path.is_symlink():
            return False
        resolved = path.resolve(strict=True)
        if not resolved.is_file():
            return False
    except (OSError, RuntimeError, ValueError):
        return False
    for root in roots:
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def builder_workspace(out: Path | None = None) -> Path:
    """Directory for UI runtime writes.

    ``FRAUDFORGE_WORKSPACE`` redirects those writes (tests use a temp dir).
    Fixture reads stay under ``repo_root()``.
    """
    if out is not None:
        return out
    override = os.environ.get("FRAUDFORGE_WORKSPACE")
    if override:
        return Path(override)
    return repo_root() / DEFAULT_OUT


def public_path(value: str | Path | None, *, workspace: Path | None = None) -> str | None:
    """A path that is safe to serve: repo-relative, workspace-tagged, or a bare name."""
    if value is None:
        return None
    raw = Path(str(value))
    if not raw.is_absolute():
        return raw.as_posix()
    try:
        resolved = raw.resolve()
    except (OSError, RuntimeError, ValueError):
        return raw.name
    try:
        return resolved.relative_to(repo_root().resolve()).as_posix()
    except ValueError:
        pass
    ws = workspace or builder_workspace()
    try:
        return "$FRAUDFORGE_WORKSPACE/" + resolved.relative_to(ws.resolve()).as_posix()
    except (ValueError, OSError, RuntimeError):
        pass
    return raw.name


def _path_prefixes() -> list[tuple[str, str]]:
    """Absolute prefixes that must never reach the browser, longest first."""
    pairs: list[tuple[str, str]] = []
    try:
        ws = builder_workspace().resolve()
        root = repo_root().resolve()
        try:
            ws.relative_to(root)
        except ValueError:
            pairs.append((str(ws), "$FRAUDFORGE_WORKSPACE"))
        pairs.append((str(root) + os.sep, ""))
        pairs.append((str(root), "."))
        home = str(Path.home().resolve())
        if home and home != os.sep:
            pairs.append((home, "~"))
    except (OSError, RuntimeError):
        pass
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return pairs


def scrub_public(value: Any, _prefixes: list[tuple[str, str]] | None = None) -> Any:
    """Recursively strip absolute repo / workspace / home paths from API JSON.

    Also replaces lone surrogates so a stored bad string cannot 500 the encoder.
    """
    prefixes = _path_prefixes() if _prefixes is None else _prefixes
    if isinstance(value, str):
        text = value
        for prefix, repl in prefixes:
            if prefix and prefix in text:
                text = text.replace(prefix, repl)
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            text = text.encode("utf-8", "replace").decode("utf-8")
        return text
    if isinstance(value, Path):
        return scrub_public(str(value), prefixes)
    if isinstance(value, dict):
        return {
            (scrub_public(key, prefixes) if isinstance(key, str) else key): scrub_public(item, prefixes)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [scrub_public(item, prefixes) for item in value]
    return value


def health() -> dict[str, Any]:
    """Identify the real modules this UI calls. Not a mock map."""
    status = detection_status()
    return {
        "surface": "FraudForge app",
        "operator_face": True,
        "stranger_cli": False,
        "kernel_entrypoints_module": False,
        "db_default": False,
        "external": False,
        "ml_ready": bool(status.get("ml_ready")),
        "available": bool(status.get("available")),
        "calls": {
            "home": "ui.kernel.home",
            "guide": "ui.kernel.get_started",
            "how_to_run": "ui.kernel.how_to_run",
            "detection": "ui.kernel.detection_status",
            "score": "ui.kernel.detection_score",
            "export": "ui.kernel.detection_export",
        },
        "display": {
            "footer": "Detection · scoring · CSV/JSON export",
            "headline": HOME_HEADLINE,
            "sub": HOME_SUB,
        },
    }


def home(*, out: Path | None = None) -> dict[str, Any]:
    """Home payload. Fail closed. Emitter-only: no ``--db``, no db path."""
    status = detection_status()
    leads = _load_detection_leads(out=out)
    helper = (status.get("display") or {}).get("helper") or HOME_SUB
    return {
        "kernel": "ui.kernel.home",
        "ok": True,
        "app_status": "Online",
        "reachable": True,
        "status": "online",
        "ml_ready": bool(status.get("ml_ready")),
        "available": bool(status.get("available")),
        "lead_count": len(leads),
        "leads": leads,
        "scored": _detection_leads_stored(out=out),
        "db": False,
        "external": False,
        "display": {
            "headline": HOME_HEADLINE,
            "sub": HOME_SUB,
            "helper": helper,
            "score": "Score billing leads",
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
        },
    }


def get_started() -> dict[str, Any]:
    """In-app guided path for detection, scoring, and CSV/JSON export."""
    steps = [
        {"n": 1, "title": "Clone the repo", "helper": CLONE_HELPER, "cta": None},
        {"n": 2, "title": "Install & run", "helper": UVICORN_CMD, "cta": None},
        {"n": 3, "title": "Open Home", "helper": APP_URL, "cta": None},
        {
            "n": 4,
            "title": "Score billing leads",
            "helper": "synthetic billing-code rows",
            "cta": "Open Detection",
            "jump": "detect",
        },
        {
            "n": 5,
            "title": "Review ranked leads",
            "helper": "rank, provider id, score",
            "cta": "Score billing leads",
            "jump": "detect",
        },
        {
            "n": 6,
            "title": "Export CSV or JSON",
            "helper": "ranked review leads only",
            "cta": "Export CSV",
            "jump": "detect",
        },
    ]
    return {
        "kernel": "ui.kernel.get_started",
        "title": GUIDE_TITLE,
        "lede": GUIDE_LEDE,
        "steps": steps,
        "ctas": list(GUIDE_CTAS),
        "db": False,
        "external": False,
        "display": {
            "title": GUIDE_TITLE,
            "lede": GUIDE_LEDE,
            "empty": GUIDE_LEDE,
        },
    }


def how_to_run() -> dict[str, Any]:
    """Clone, venv, and uvicorn from the README."""
    return {
        "kernel": "ui.kernel.how_to_run",
        "title": HOWTO_TITLE,
        "source": "README.md",
        "also": "ui/README.md",
        "clone": CLONE_HELPER,
        "venv": VENV_HELPER,
        "install": PIP_UI,
        "uvicorn": UVICORN_CMD,
        "open": APP_URL,
        "db": False,
        "external": False,
        "display": {
            "title": HOWTO_TITLE,
            "lede": "Clone, make a venv, then run the app.",
            "steps": [
                {"label": "Clone", "command": CLONE_HELPER},
                {"label": "venv", "command": VENV_HELPER},
                {"label": "Install", "command": PIP_UI},
                {"label": "Run", "command": UVICORN_CMD},
            ],
        },
    }


def refuse_ml_train() -> dict[str, Any]:
    """Live train / promote stay gated."""
    return {
        "ok": False,
        "train_enabled": False,
        "promote": False,
        "error": PLAIN_PROMOTE_GATED,
        "db": False,
        "external": False,
        "display": {
            "promote_helper": PLAIN_PROMOTE_GATED,
            "summary": f"{PLAIN_PROMOTE_GATED} {PLAIN_MODEL_HELD}. {PLAIN_NOT_PROMOTE}.",
        },
    }


def _detection_cli() -> Any | None:
    """Load detection.cli without importing the engine package.

    ``detection/__init__.py`` pulls pandas/xgboost. Core UI tests must stay
    green when requirements-ml.txt is not installed.
    """
    path = repo_root() / "detection" / "cli.py"
    if not path.is_file():
        return None
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("fraudforge_detection_cli", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _detection_fallback(*, error: str, status: str = RUN_BLOCKED) -> dict[str, Any]:
    return {
        "kernel": "ui.kernel.detection_score",
        "ok": False,
        "scored": False,
        "available": False,
        "ml_ready": False,
        "leads": [],
        "count": 0,
        "error": error,
        "status": status,
        "train_enabled": False,
        "promote": False,
        "db": False,
        "external": False,
        "display": {
            "title": "Billing-code leads",
            "helper": error,
            "empty": PLAIN_NO_LEADS,
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
            "score": "Score billing leads",
        },
    }


def detection_status() -> dict[str, Any]:
    """Safe hook: report whether detection scoring can run. Never trains."""
    cli = _detection_cli()
    if cli is None:
        return _detection_fallback(error=PLAIN_DETECTION_MISSING)
    ml_ready = bool(cli.ml_requirements_ready())
    engine = bool(cli.engine_ready())
    profiles: list[str] = []
    try:
        profiles = list(cli.list_profiles())
    except Exception:
        profiles = list(getattr(cli, "PROFILE_NAMES", ()))
    helper = PLAIN_ML_EXTRAS if not ml_ready else (
        "Score synthetic billing-code rows with a native .json or .ubj model."
        if engine
        else PLAIN_DETECTION_MISSING
    )
    leads = _load_detection_leads()
    if ml_ready and engine and leads:
        helper = f"{len(leads)} ranked review leads"
    stored_profile = ""
    if leads:
        stored_profile = str(leads[0].get("profile") or "")
    return {
        "kernel": "ui.kernel.detection_status",
        "ok": True,
        "available": engine,
        "ml_ready": ml_ready,
        "profiles": profiles,
        "profile": stored_profile,
        "leads": leads,
        "count": len(leads),
        "scored": _detection_leads_stored(),
        "error": None if ml_ready and engine else helper,
        "status": "ready" if ml_ready and engine else RUN_BLOCKED,
        "train_enabled": False,
        "promote": False,
        "db": False,
        "external": False,
        "display": {
            "title": "Billing-code leads",
            "helper": helper,
            "empty": PLAIN_NO_LEADS,
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
            "score": "Score billing leads",
        },
    }


def _store_detection_leads(leads: list[dict[str, Any]], *, out: Path | None = None) -> Path:
    dest = builder_workspace(out) / DETECTION_LEADS_JSON
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _state_guard(builder_workspace(out)):
        _atomic_write_text(dest, json.dumps({"leads": leads}, indent=2) + "\n")
    return dest


def _detection_leads_stored(*, out: Path | None = None) -> bool:
    dest = builder_workspace(out) / DETECTION_LEADS_JSON
    if dest.is_symlink() or not dest.is_file():
        return False
    return plain_file_inside(dest, (_anchored(dest.parent),))


def _load_detection_leads(*, out: Path | None = None) -> list[dict[str, Any]]:
    dest = builder_workspace(out) / DETECTION_LEADS_JSON
    if dest.is_symlink() or not dest.is_file():
        return []
    if not plain_file_inside(dest, (_anchored(dest.parent),)):
        return []
    try:
        payload = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = payload.get("leads") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    return [dict(row) for row in rows if isinstance(row, dict)]


def detection_score(
    *,
    profile: str | None = None,
    kind: str | None = None,
    model: str | None = None,
    synthetic: bool = True,
    out: Path | None = None,
) -> dict[str, Any]:
    """Safe model-scoring hook. Native .json/.ubj only. Fail closed without extras."""
    cli = _detection_cli()
    if cli is None:
        return _detection_fallback(error=PLAIN_DETECTION_MISSING)
    if not cli.ml_requirements_ready():
        return _detection_fallback(error=PLAIN_ML_EXTRAS)
    if not cli.engine_ready():
        return _detection_fallback(error=PLAIN_DETECTION_MISSING)
    chosen_profile = (profile or "hospice").strip() or "hospice"
    chosen_kind = (kind or ("hospice" if chosen_profile == "hospice" else "general")).strip()
    model_path = (model or "").strip()
    if model_path:
        if "\x00" in model_path or ".." in Path(model_path).parts:
            return _detection_fallback(error=PLAIN_NATIVE_MODEL)
        suffix = Path(model_path).suffix.lower()
        if suffix in {".pkl", ".pickle", ".pt", ".pth", ".db", ".duckdb"}:
            return _detection_fallback(error=PLAIN_NATIVE_MODEL)
        if suffix not in {".json", ".ubj"}:
            return _detection_fallback(error=PLAIN_NATIVE_MODEL)
    try:
        rows = cli.synthetic_rows(chosen_kind) if synthetic else []
        if model_path:
            leads = cli.score_with_model_path(
                model_path, rows, kind=chosen_kind, profile=chosen_profile
            )
        else:
            leads = cli.scan_rows(chosen_profile, rows)
        ranked = cli.rank_leads(leads, profile=chosen_profile, kind=chosen_kind)
    except Exception as exc:
        message = str(exc) or PLAIN_DETECTION_MISSING
        if "requirements-ml.txt" in message:
            message = PLAIN_ML_EXTRAS
        return _detection_fallback(error=message)
    _store_detection_leads(ranked, out=out)
    return {
        "kernel": "ui.kernel.detection_score",
        "ok": True,
        "scored": True,
        "available": True,
        "ml_ready": True,
        "profile": chosen_profile,
        "kind": chosen_kind,
        "leads": ranked,
        "count": len(ranked),
        "error": None,
        "status": RUN_DONE,
        "train_enabled": False,
        "promote": False,
        "db": False,
        "external": False,
        "display": {
            "title": "Billing-code leads",
            "helper": f"{len(ranked)} ranked review leads",
            "empty": PLAIN_NO_LEADS,
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
            "score": "Score billing leads",
        },
    }


def detection_export(
    *,
    fmt: str = "csv",
    out: Path | None = None,
) -> dict[str, Any]:
    """Neutral CSV/JSON lead export. Does not train or promote."""
    cli = _detection_cli()
    kind = (fmt or "csv").strip().lower()
    if kind not in {"csv", "json"}:
        return {
            **_detection_fallback(error="Export format must be csv or json."),
            "kernel": "ui.kernel.detection_export",
        }
    leads = _load_detection_leads(out=out)
    if not leads:
        payload = _detection_fallback(error=PLAIN_NO_LEADS)
        payload["kernel"] = "ui.kernel.detection_export"
        payload["format"] = kind
        payload["body"] = ""
        return payload
    if cli is None:
        body = json.dumps({"leads": leads}, indent=2) + "\n" if kind == "json" else ""
        if kind == "csv":
            header = "rank,npi,score,profile,kind,label\n"
            lines = [header]
            for row in leads:
                lines.append(
                    ",".join(
                        str(row.get(field, ""))
                        for field in ("rank", "npi", "score", "profile", "kind", "label")
                    )
                    + "\n"
                )
            body = "".join(lines)
    else:
        body = cli.leads_as_json(leads) if kind == "json" else cli.leads_as_csv(leads)
    filename = f"detection-leads.{kind}"
    dest = builder_workspace(out) / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    with _state_guard(builder_workspace(out)):
        _atomic_write_text(dest, body)
    return {
        "kernel": "ui.kernel.detection_export",
        "ok": True,
        "format": kind,
        "filename": filename,
        "count": len(leads),
        "leads": leads,
        "body": body,
        "error": None,
        "status": RUN_DONE,
        "train_enabled": False,
        "promote": False,
        "db": False,
        "external": False,
        "display": {
            "title": "Billing-code leads",
            "helper": f"Exported {len(leads)} ranked review leads as {kind.upper()}",
            "empty": PLAIN_NO_LEADS,
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
            "score": "Score billing leads",
        },
    }
