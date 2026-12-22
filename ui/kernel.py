"""Thin adapters around allow-listed kernel modules.

The SPA must not reimplement Strength, the package builder loop, feedstock gates,
or commercial tiles in JavaScript. Every mutation / score / tile here
imports the real Python module.

App only. No ``--db``. No external data. No SMTP. explicit approval send DISABLED.
Watch list is not send-ready. Packages sold = 0.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from commercial.wrapper import (
    AUTO_SEND,
    HAS_SEND_BUTTON,
    TILES,
    build_report,
    format_report,
)
from hunger.ranker import TicketError, load_tickets, rank_tickets
from packages.feedstock_gate import (
    BOUNCE_B11,
    PATH_REFERRAL,
    PATH_TIP_ONLY,
    probe_from_record,
)
from packages.package_builder import (
    BLOCKED_NPIS,
    DEFAULT_BOUNCE_JSON,
    DEFAULT_OUT,
    DEFAULT_READY_JSON,
    DEFAULT_TICKET_DIR,
    BuilderError,
    extract_npi,
    find_draft_for_npi,
    run_loop,
)
from packages.strength import (
    PILLAR_MAX,
    PKG_ID_RE,
    STRENGTH_FLOOR,
    load_package,
    score_package,
)

PLAIN_B11 = "Blocked — missing affiliation"
RUN_DONE = "done"
RUN_BLOCKED = "blocked"
PLAIN_READY = "Ready"
PLAIN_RUNNING = "Running…"
PLAIN_DONE = "Done"
PLAIN_BLOCKED = "Blocked"
PLAIN_NO_RUNS = "No runs yet"
PLAIN_NO_ARTIFACTS = "No artifacts yet"
PLAIN_NOTHING_LANDED = "Nothing landed"
PLAIN_PACKAGE_READY = "Package ready"
PLAIN_PREVIEW_TITLE = "Package preview"
PLAIN_PREVIEW_EMPTY = "—"
PLAIN_PREVIEW_HELPER = "Nothing ready yet — build a package and review first"
PLAIN_PREVIEW_ACTION = "Preview package"
PLAIN_DOWNLOAD = "Download pack"
PLAIN_NO_DOWNLOAD = "No pack to download yet"
PLAIN_SAMPLE = "Sample only"
PROGRESS_NAME = ".ui_progress.json"
CHROME_ACTION = {
    "demo": "Demo",
    "builder": "Build package",
    "review": "Review",
    "commercial": "Commercial",
}
CHROME_STATUS = {
    "done": PLAIN_DONE,
    "blocked": PLAIN_BLOCKED,
    "running": PLAIN_RUNNING,
    "ready": PLAIN_READY,
}
RUN_FAILED = "failed"
FIXTURE_PREFIXES = ("packages/fixtures/", "packages/demo/")
PLAIN_WATCH = "Watch list — not send-ready"
PLAIN_WATCH_CHIP = "Watch list · not send"
PLAIN_SOLD = "No sales yet"
PLAIN_SEND_OFF = "Your approval to send is off"
PLAIN_SEND_LOCK = "Your approval to send · Lawyer send only · locked here"
PLAIN_PRIVATE_DB = "Private database (not in this clone)"
PLAIN_MODEL_HELD = "Model not updated — kept current"
PLAIN_NONE_YET = "None yet"
LAST_RUN_NAME = ".ui_last_run.json"
HOME_SNAPSHOT_REL = "ui/home_snapshot.v0.json"
HOME_SNAPSHOT_SCHEMA = "fraudforge.ui.home_snapshot.v0"
HOME_SNAPSHOT_EMITTER = "ui/home_snapshot.v0.json"
HOME_SNAPSHOT_DOC = "ui/home_snapshot.v0.schema.json"
PEOPLE_MAP_SNAPSHOT_REL = "ui/people_map.v0.json"
PEOPLE_MAP_SNAPSHOT_SCHEMA = "fraudforge.ui.people_map.v0"
PEOPLE_MAP_SNAPSHOT_DOC = "ui/people_map.v0.schema.json"
PEOPLE_MAP_SNAPSHOT_EMITTER = "ui/people_map.v0.json"
PEOPLE_MAP_TITLE = "People map"
ML_DESK_TITLE = "ML desk"
PLAIN_NEED_SNAPSHOT = "Need data snapshot"
PLAIN_NOT_PROMOTE = "not a promote"
PLAIN_SCORE_NOW = "Score now"
PLAIN_SEARCH_CASES = "Search cases"
PLAIN_SCORE_BATCH = "Score batch"
PLAIN_NOTHING_SCORED = "Nothing scored yet"
PLAIN_NO_CASES = "No cases — run Demo or Build package first"
PLAIN_PROMOTE = "Promote"
PLAIN_PROMOTE_GATED = "Promotion gated — Your approval to send stays locked"
PLAIN_ML_NOT_CALLABLE = "Live scoring is not callable for this query"
PLAIN_ML_NO_PACKAGE = "No package for this query — run Demo or Build package first"
PLAIN_ML_NO_QUERY = "No query — enter an NPI, case id, or paste a draft"
PLAIN_ML_NO_SELECTION = "Score batch needs a case first"
PLAIN_ML_TRAIN_LOCKED = "Live train is locked here"
PLAIN_QUERY_PLACEHOLDER = "NPI / case / paste"
CASE_SEARCH_TITLE = "Case search"
WATCH_LIST_TITLE = "Watch list"
WHY_SCORE_TITLE = "Why this score"
ENFORCEMENT_TITLE = "Enforcement timeline"
WORKSPACES_TITLE = "Saved workspaces"
SIMILAR_TITLE = "Similar NPIs"
PLAIN_NO_EXPLANATION = "No explanation yet — score a case first"
PLAIN_NOT_WIRED = "not wired yet"
PLAIN_WATCH_LOCAL = "Watch is local interest only — not a send"
PLAIN_WATCH_ONLY = "Watch only"
PLAIN_NO_EVENTS = "No enforcement events in this clone"
PLAIN_NO_WORKSPACES = "No saved views yet"
PLAIN_WORKSPACE_FAIL = "Could not save this view"
WATCH_ONLY_TICKET_IDS = ("SYN-0112", "SYN-0113", "SYN-0115", "SYN-0125")
WATCH_PINS_NAME = ".ui_watch.json"
WORKSPACES_NAME = ".ui_workspaces.json"
BUYER_ROOMS = (
    "search",
    "watch",
    "why",
    "enforce",
    "workspaces",
    "similar",
)
PASTE_MARKERS = (
    "DRAFT — APPROVER REVIEW",
    "DRAFT - APPROVER REVIEW",
    "PACKAGE TEMPLATE",
    "## Evidence",
    "| Evidence |",
)
LINK_TYPE_LABELS = {
    "affiliation": "affiliation",
    "ao": "authorized official",
    "enforcement": "enforcement",
    "feedstock": "case data",
}
HOME_HEADLINE = "Home"
HOME_SUB = "Run Demo, build a package, and review — no chat needed."
GUIDE_TITLE = "Get started"
GUIDE_LEDE = "Follow these steps to run without chat."
DILIGENCE_TITLE = "Diligence"
HOWTO_TITLE = "How to run"
PLAIN_GHOST = "Not in this clone"
PLAIN_GHOST_KIND = "diligence ghost"
PLAIN_UNKNOWN = "UNKNOWN"
CLONE_HELPER = "git clone https://github.com/data1493/fraudforge.git\ncd fraudforge"
VENV_HELPER = "python3.11 -m venv .venv\nsource .venv/bin/activate"
PIP_UI = "pip install -r ui/requirements.txt"
UVICORN_CMD = "uvicorn ui.server:app --host 127.0.0.1 --port 8765"
APP_URL = "http://127.0.0.1:8765"
GUIDE_CTAS = ("Open Demo", "Build package", "Package ready")
DILIGENCE_LABELS = {
    "people_graph_size": "People graph",
    "escalate_markdown": "Priority",
    "closure_markdown": "Closed / enforced",
    "human_review_live": "Ready for review",
    "packages_sold": "Sales",
    "model_eval_trend": "Model",
    "arr": "ARR",
    "users": "Users",
    "valuation": "Valuation",
    "counsel_sent": "Counsel sent",
    "transmissions": "Transmissions",
}

READY_JSON_REL = "packages/demo/feedstock/demo-0000000881-ready.json"
BOUNCE_JSON_REL = "packages/demo/feedstock/demo-0000000882-bounce.json"
REBUILD_REL = "packages/demo/pkg-20260906-0000000881-v1.md"
DEMO_TICKETS_REL = "packages/demo/tickets"
BUILDER_OUT_REL = "packages/builder_out"
LIVE_REVIEW_REL = "packages/inbox/human_review"
LIVE_SENT_REL = "packages/inbox/sent"

BuilderMode = Literal["ready", "bounce", "pull"]


class UiError(ValueError):
    """Hard stop in the app. Not a send. Not a .db open."""


# ---------------------------------------------------------------------------
# Runtime state files (.ui_progress / .ui_last_run / .ui_watch / .ui_workspaces)
#
# Every read-modify-write runs under one process-wide lock plus an advisory
# file lock (POSIX), and every write is atomic: temp file in the same folder,
# fsync, then os.replace. Concurrent clicks or a second server on the same
# workspace can no longer interleave writes or leave half-written JSON.
# ---------------------------------------------------------------------------
_STATE_LOCK = threading.RLock()
STATE_LOCK_NAME = ".ui_state.lock"
WORKSPACE_NAME_MAX = 64
WORKSPACE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]*$")
PIN_ID_MAX = 64
PIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]*$")
VIEW_BLOB_MAX = 4096
PLAIN_WORKSPACE_NAME_RULE = (
    "View names: 1-64 characters; letters, digits, space, dot, dash, underscore."
)


_STATE_DEPTH = [0]


@contextmanager
def _state_guard(workspace: Path):
    """Serialize state-file read-modify-write within and across processes.

    Re-entrant: nested guards in the same thread reuse the outer locks
    (flock on a second descriptor of the same file would self-deadlock).
    """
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


def _atomic_write_json(dest: Path, data: Any) -> None:
    """Write JSON atomically: temp file in the same dir, fsync, os.replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, allow_nan=False) + "\n"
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


def _json_safe_blob(value: Any, *, limit: int = VIEW_BLOB_MAX) -> bool:
    """True when value is strict JSON (no NaN/inf), UTF-8 clean, and small."""
    try:
        text = json.dumps(value, allow_nan=False, ensure_ascii=False)
        size = len(text.encode("utf-8"))
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return False
    return size <= limit


def valid_workspace_name(name: Any) -> bool:
    """Saved-view names: short, printable ASCII, no markup or quote characters."""
    if not isinstance(name, str):
        return False
    text = name.strip()
    if not text or len(text) > WORKSPACE_NAME_MAX:
        return False
    return bool(WORKSPACE_NAME_RE.match(text))


def valid_pin_id(ident: Any) -> bool:
    """Watch pins: an NPI or case id. No markup, quotes, slashes, or spaces."""
    if not isinstance(ident, str):
        return False
    text = ident.strip()
    if not text or len(text) > PIN_ID_MAX:
        return False
    return bool(PIN_ID_RE.match(text))


ECHO_MAX = 200


def echo_query(value: Any) -> Any:
    """Echo at most ECHO_MAX characters of a user query back to the browser."""
    if not isinstance(value, str) or len(value) <= ECHO_MAX:
        return value
    return value[:ECHO_MAX] + "…"


def _anchored(directory: Path) -> Path:
    """Resolve the parent but keep the last component, so a symlinked
    directory (e.g. human_review -> /elsewhere) does not become the root."""
    try:
        return directory.parent.resolve() / directory.name
    except (OSError, RuntimeError, ValueError):
        return directory


def plain_file_inside(path: Path, roots: list[Path] | tuple[Path, ...]) -> bool:
    """True only for a regular, non-symlink file that resolves inside a root.

    Every UI listing / reading / download path goes through this, so a
    ``pkg-*.md`` symlink to an outside file is skipped, never followed.
    """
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


def _plain_gate_reason(
    *,
    bounce: str | None = None,
    path: str | None = None,
    bounce_ids: list[str] | None = None,
    notes: list[str] | None = None,
) -> str | None:
    """Map kernel bounce / tip-only to a chrome-safe sentence.

    Prefers a kernel note when it already names the affiliation gap.
    Does not rename bounce ids on the raw probe.
    """
    ids = list(bounce_ids or [])
    if bounce:
        ids.append(bounce)
    blocked = BOUNCE_B11 in ids or path == PATH_TIP_ONLY
    if not blocked:
        return None
    for note in notes or []:
        lower = str(note).lower()
        if "authorized official" in lower or "affiliation" in lower:
            return PLAIN_B11
    return PLAIN_B11


def _plain_gap(gap_type: str | None) -> str:
    raw = (gap_type or "").strip()
    if raw.startswith("escalate"):
        return "Priority"
    if raw in {"candidate", "candidates"}:
        return "Backlog"
    return raw or "—"


def _fixture_flagged(rel: str | None) -> bool:
    path = (rel or "").replace("\\", "/")
    return path.startswith(FIXTURE_PREFIXES)


def _skip_secret_path(path: str) -> bool:
    text = path.lower()
    if text.endswith((".db", ".duckdb", ".sqlite", ".sqlite3")):
        return True
    if "external" in text:
        return True
    return False


def _progress_artifacts(artifacts: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Progress never carries a Package score. Strength stays on Review artifacts."""
    rows: list[dict[str, Any]] = []
    for item in artifacts or []:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        copy["strength"] = None
        rows.append(copy)
    return rows


def _strength_null_progress_row(row: dict[str, Any]) -> dict[str, Any]:
    """Progress rows stay Strength-null, including nested artifacts."""
    cleaned = dict(row)
    cleaned["strength"] = None
    arts = cleaned.get("artifacts")
    if isinstance(arts, list):
        cleaned["artifacts"] = _progress_artifacts(
            [item for item in arts if isinstance(item, dict)]
        )
    return cleaned


def _artifact_row(
    *,
    path: str | None,
    kind: str,
    bin_label: str,
    fixture: bool | None = None,
    name: str | None = None,
    strength: int | None = None,
    preview: str | None = None,
) -> dict[str, Any] | None:
    """List one output. Strength only after real score_package on Review."""
    if not path or _skip_secret_path(str(path)):
        return None
    flagged = _fixture_flagged(path) if fixture is None else bool(fixture)
    dest = Path(path)
    if not dest.is_file():
        dest = repo_root() / path
    mtime = _mtime_iso(dest) if dest.is_file() else None
    row: dict[str, Any] = {
        "name": name or Path(path).name,
        "path": path,
        "kind": kind,
        "bin": bin_label,
        "fixture": flagged,
        "strength": strength if isinstance(strength, int) else None,
        "mtime": mtime or "",
        "mtime_display": _human_stamp(mtime) if mtime else "—",
    }
    if preview:
        row["preview"] = preview
    return row


def _progress_file(workspace: Path) -> Path:
    return workspace / PROGRESS_NAME


def _read_progress_rows(workspace: Path) -> list[dict[str, Any]]:
    dest = _progress_file(workspace)
    if not dest.is_file():
        return []
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return []
    if isinstance(data, dict):
        rows = data.get("runs")
        if isinstance(rows, list):
            return [
                _strength_null_progress_row(row)
                for row in rows
                if isinstance(row, dict)
            ]
    if isinstance(data, list):
        return [
            _strength_null_progress_row(row)
            for row in data
            if isinstance(row, dict)
        ]
    return []


PROGRESS_KEEP = 200


def _append_progress(workspace: Path, row: dict[str, Any]) -> dict[str, Any]:
    dest = _progress_file(workspace)
    try:
        with _state_guard(workspace):
            rows = _read_progress_rows(workspace)
            rows.append(row)
            _atomic_write_json(dest, {"runs": rows[-PROGRESS_KEEP:]})
    except (OSError, ValueError):
        return row
    return row


def _run_envelope(
    action: str,
    status: str,
    summary: str,
    *,
    artifacts: list[dict[str, Any]] | None = None,
    error: str | None = None,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Progress the SPA can paint. Never invents Strength / LEAD / send.

    Row-level Strength stays null. Nested progress artifacts are stripped too.
    """
    at = _utc_now()
    chrome_action = CHROME_ACTION.get(action, action)
    chrome_status = CHROME_STATUS.get(status, status)
    if status == RUN_BLOCKED and summary:
        shown = summary if str(summary).startswith(PLAIN_BLOCKED) else f"{PLAIN_BLOCKED} — {summary}"
    else:
        shown = chrome_status
    display = f"{chrome_action} · {shown} · {_human_stamp(at)}"
    row = {
        "action": action,
        "status": status,
        "summary": summary,
        "error": error,
        "artifacts": _progress_artifacts(list(artifacts or [])),
        "at": at,
        "display": display,
        "chrome": {
            "action": chrome_action,
            "status": chrome_status,
            "reason": summary if status == RUN_BLOCKED else None,
        },
        "strength": None,
    }
    if workspace is not None:
        _append_progress(workspace, row)
    return row


def list_progress(*, out: Path | None = None) -> dict[str, Any]:
    """Honest run log. Empty clone → No runs yet. Never invents a score."""
    root = repo_root()
    workspace = builder_workspace(out)
    rows = _read_progress_rows(workspace)
    return {
        "kernel": "ui.kernel.list_progress",
        "title": "Progress",
        "empty": PLAIN_NO_RUNS,
        "rows": rows,
        "db": False,
        "external": False,
        "display": {
            "title": "Progress",
            "empty": PLAIN_NO_RUNS,
            "ready": PLAIN_READY,
            "running": PLAIN_RUNNING,
            "done": PLAIN_DONE,
            "blocked": PLAIN_BLOCKED,
        },
    }


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def builder_workspace(out: Path | None = None) -> Path:
    """Directory for builder and UI runtime writes.

    ``FRAUDFORGE_WORKSPACE`` redirects those writes (tests use a temp dir).
    Fixture reads stay under ``repo_root()``.
    """
    if out is not None:
        return out
    override = os.environ.get("FRAUDFORGE_WORKSPACE")
    if override:
        return Path(override)
    return repo_root() / DEFAULT_OUT


def _rel(path: Path, root: Path | None = None) -> str:
    base = root or repo_root()
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _human_stamp(iso: str | None) -> str:
    if not iso:
        return PLAIN_NONE_YET
    return iso.replace("T", " ").replace("+00:00", " UTC")


def _mtime_iso(path: Path) -> str | None:
    if not path.is_file():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(
        microsecond=0
    ).isoformat()


def _last_run_file(workspace: Path) -> Path:
    return workspace / LAST_RUN_NAME


def _read_last_run(workspace: Path) -> dict[str, Any]:
    dest = _last_run_file(workspace)
    if not dest.is_file():
        return {}
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _stamp_last_run(
    kind: str,
    *,
    workspace: Path,
    path: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Record an actual API run. Fail closed: never invent a stamp on read."""
    dest = _last_run_file(workspace)
    try:
        with _state_guard(workspace):
            data = _read_last_run(workspace)
            row: dict[str, Any] = {"at": _utc_now(), "path": path}
            if extra:
                row.update(extra)
            data[kind] = row
            _atomic_write_json(dest, data)
    except (OSError, ValueError):
        return


def _latest_workspace_artifact(workspace: Path) -> Path | None:
    candidates: list[Path] = []
    review_dir = workspace / "human_review"
    hunger_dir = workspace / "hunger"
    if review_dir.is_dir() and not review_dir.is_symlink():
        root = (_anchored(review_dir),)
        candidates.extend(
            path
            for path in review_dir.glob("pkg-*.md")
            if path.name != "README.md" and plain_file_inside(path, root)
        )
    if hunger_dir.is_dir() and not hunger_dir.is_symlink():
        root = (_anchored(hunger_dir),)
        candidates.extend(
            path
            for path in hunger_dir.glob("SYN-*.json")
            if plain_file_inside(path, root)
        )
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _last_run_row(
    *,
    stamp: dict[str, Any] | None,
    artifact: Path | None,
    root: Path,
) -> dict[str, Any]:
    """Prefer a recorded API stamp; else an artifact the server already knows."""
    at = None
    path = None
    if isinstance(stamp, dict):
        at = stamp.get("at")
        path = stamp.get("path")
    if not at and artifact is not None:
        at = _mtime_iso(artifact)
        path = _rel(artifact, root)
    if not at:
        return {"at": None, "path": None, "display": PLAIN_NONE_YET}
    return {
        "at": at,
        "path": path,
        "display": _human_stamp(str(at) if at else None),
    }


def health() -> dict[str, Any]:
    """Identify the real modules this UI calls. Not a mock map."""
    return {
        "surface": "FraudForge app",
        "operator_face": True,
        "stranger_cli": False,
        "kernel_entrypoints_module": False,
        "packages_sold": 0,
        "score_is_send": False,
        "explicit_approval_send": False,
        "has_send_button": False,
        "auto_send": False,
        "db_default": False,
        "external": False,
        "phase6": False,
        "blocked_npis": sorted(BLOCKED_NPIS),
        "strength_floor": STRENGTH_FLOOR,
        "calls": {
            "home": "ui.kernel.home",
            "demo": "packages.feedstock_gate.probe_from_record",
            "builder": "packages.package_builder.run_loop",
            "review": "packages.strength.score_package",
            "package": "ui.kernel.package_preview",
            "download": "ui.kernel.package_download",
            "commercial": "python -m commercial.wrapper --json",
            "hunger": "hunger.ranker.rank_tickets",
            "run": "ui.kernel.run_one",
            "guide": "ui.kernel.get_started",
            "diligence": "ui.kernel.diligence",
            "how_to_run": "ui.kernel.how_to_run",
            "people_map": "ui.kernel.people_map",
            "ml_desk": "ui.kernel.ml_desk",
            "case_search": "ui.kernel.case_search",
            "watch_list": "ui.kernel.watch_list",
            "why_this_score": "ui.kernel.why_this_score",
            "enforcement_timeline": "ui.kernel.enforcement_timeline",
            "workspaces": "ui.kernel.list_workspaces",
            "similar_npis": "ui.kernel.similar_npis",
        },
        "sources": {
            "demo_ready": READY_JSON_REL,
            "demo_bounce": BOUNCE_JSON_REL,
            "rebuild": REBUILD_REL,
            "builder_out": BUILDER_OUT_REL,
            "home_snapshot": HOME_SNAPSHOT_REL,
            "home_snapshot_emitter": HOME_SNAPSHOT_EMITTER,
            "home_snapshot_doc": HOME_SNAPSHOT_DOC,
            "people_map_snapshot": PEOPLE_MAP_SNAPSHOT_REL,
            "people_map_snapshot_emitter": PEOPLE_MAP_SNAPSHOT_EMITTER,
            "people_map_snapshot_doc": PEOPLE_MAP_SNAPSHOT_DOC,
            "last_retrain_attempt": last_attempt_rel(repo_root()),
        },
        "display": {
            "footer": f"App · {PLAIN_SOLD}",
            "sales": PLAIN_SOLD,
            "watch_list": PLAIN_WATCH,
            "send": PLAIN_SEND_OFF,
            "private_db": PLAIN_PRIVATE_DB,
            "headline": HOME_HEADLINE,
            "sub": HOME_SUB,
        },
    }


def run_demo(kind: Literal["ready", "bounce"]) -> dict[str, Any]:
    """Phase 2 demo JSON through the real feedstock gate. No .db."""
    root = repo_root()
    rel = READY_JSON_REL if kind == "ready" else BOUNCE_JSON_REL
    path = root / rel
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise UiError(f"Demo case data missing: {rel}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UiError(f"Demo case data is not valid JSON: {rel}") from exc
    if not isinstance(record, dict):
        raise UiError(f"{rel} is not a citeable probe object")
    probe = probe_from_record(record)
    expect_path = PATH_REFERRAL if kind == "ready" else PATH_TIP_ONLY
    expect_bounce = None if kind == "ready" else BOUNCE_B11
    payload = probe.to_dict()
    reason = _plain_gate_reason(
        bounce=probe.bounce,
        path=probe.path,
        notes=list(probe.notes),
    )
    blocked = probe.path == PATH_TIP_ONLY or bool(probe.bounce)
    if not blocked and kind == "ready" and probe.path == PATH_REFERRAL:
        summary = "Ready — referral path from case data."
        status = RUN_DONE
    else:
        summary = reason or PLAIN_B11
        status = RUN_BLOCKED
    artifact = _artifact_row(
        path=rel,
        kind="case_data",
        bin_label="Case data",
        fixture=True,
        name=Path(rel).name,
    )
    artifacts = [artifact] if artifact else []
    _stamp_last_run("demo", workspace=builder_workspace(), path=rel, extra={"kind": kind})
    return {
        "kernel": "packages.feedstock_gate.probe_from_record",
        "source": rel,
        "kind": kind,
        "probe": payload,
        "expect": {
            "path": expect_path,
            "bounce": expect_bounce,
        },
        "matched_expect": probe.path == expect_path and probe.bounce == expect_bounce,
        "db": False,
        "external": False,
        "sent_written": False,
        "run": _run_envelope(
            "demo",
            status,
            summary,
            artifacts=artifacts,
            workspace=builder_workspace(),
        ),
        "artifacts": artifacts,
        "display": {
            "summary": summary,
            "reason": reason,
            "input_file": rel,
            "label": "Case data",
            "status": status,
            "bin": "Case data",
            "lawyer_ready": bool(probe.lawyer_ready),
        },
    }


def run_builder(mode: BuilderMode = "ready", *, out: Path | None = None) -> dict[str, Any]:
    """Phase 3 package builder loop. Imports ``packages.package_builder.run_loop``. No send."""
    root = repo_root()
    workspace = builder_workspace(out)
    kwargs: dict[str, Any] = {"out": workspace, "root": root}
    if mode == "ready":
        kwargs["from_json"] = root / DEFAULT_READY_JSON
    elif mode == "bounce":
        kwargs["from_json"] = root / DEFAULT_BOUNCE_JSON
    elif mode == "pull":
        kwargs["pull_dir"] = root / DEFAULT_TICKET_DIR
    else:
        raise UiError(f"unknown package builder mode: {mode}")
    try:
        result = run_loop(**kwargs)
    except BuilderError as exc:
        raise UiError(str(exc)) from exc
    except FileNotFoundError as exc:
        raise UiError(
            "Package builder input missing: " + (public_path(exc.filename) or "case data")
        ) from exc
    except json.JSONDecodeError as exc:
        raise UiError(
            "Package builder input is not valid JSON "
            f"(line {exc.lineno}). Check the demo case data or tickets."
        ) from exc
    except (OSError, UnicodeError, KeyError, TypeError, AttributeError) as exc:
        raise UiError(
            f"Package builder could not read its input ({type(exc).__name__})."
        ) from exc
    payload = result.to_dict()
    payload["kernel"] = "packages.package_builder.run_loop"
    payload["mode"] = mode
    payload["db"] = False
    payload["external"] = False
    payload["score_is_send"] = False
    reason = _plain_gate_reason(
        bounce_ids=list(payload.get("bounce_ids") or []),
        notes=list(payload.get("notes") or []),
    )
    artifacts: list[dict[str, Any]] = []
    if payload.get("outcome") == "landed":
        summary = "Package built — saved to Drafts."
        status = RUN_DONE
        landed = _artifact_row(
            path=payload.get("landed_path"),
            kind="human_review",
            bin_label="Drafts",
            fixture=False,
            name=payload.get("package_id"),
            strength=None,
        )
        if landed:
            artifacts.append(landed)
    elif payload.get("outcome") == "bounced":
        summary = reason or PLAIN_B11
        status = RUN_BLOCKED
        bounced = _artifact_row(
            path=payload.get("bounce_ticket_path"),
            kind="hunger",
            bin_label="Priority list",
            fixture=False,
            name=payload.get("bounce_ticket_id"),
        )
        if bounced:
            artifacts.append(bounced)
    else:
        summary = "Package builder finished."
        status = RUN_DONE
    payload["run"] = _run_envelope(
        "builder", status, summary, artifacts=artifacts, workspace=workspace
    )
    payload["artifacts"] = artifacts
    payload["display"] = {
        "summary": summary,
        "reason": reason,
        "workspace": "Drafts",
        "score_label": "Package score",
        "status": status,
    }
    _stamp_last_run(
        "builder",
        workspace=workspace,
        path=payload.get("landed_path") or payload.get("bounce_ticket_path"),
        extra={"mode": mode, "outcome": payload.get("outcome")},
    )
    return payload


def _latest_markdown(directory: Path) -> Path | None:
    if directory.is_symlink() or not directory.is_dir():
        return None
    root = (_anchored(directory),)
    files = [
        path
        for path in directory.glob("pkg-*.md")
        if path.name != "README.md" and plain_file_inside(path, root)
    ]
    if not files:
        return None
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0]


def _count_packages(directory: Path) -> int:
    if directory.is_symlink() or not directory.is_dir():
        return 0
    root = (_anchored(directory),)
    return sum(
        1
        for path in directory.glob("pkg-*.md")
        if path.name != "README.md" and plain_file_inside(path, root)
    )


def _count_non_readme(directory: Path) -> int:
    if directory.is_symlink() or not directory.is_dir():
        return 0
    return sum(1 for path in directory.iterdir() if path.name != "README.md")


def review_latest(*, out: Path | None = None, record: bool = False) -> dict[str, Any]:
    """Read the latest builder_out/human_review draft and score it with Strength.

    This is the only UI path that attaches a Package score. Demo / Build
    package / in-flight runs stay Strength-null.

    ``record=False`` (the default, and the only mode a GET can reach) is a
    read: same score, but no Progress row or last-run stamp. Only POST
    (``/api/run/review``) passes ``record=True``.
    """
    root = repo_root()
    workspace = builder_workspace(out)
    log_to = workspace if record else None
    review_dir = workspace / "human_review"
    latest = _latest_markdown(review_dir) if review_dir.is_dir() else None
    inbox = {
        "triad": "send | fix | decline",
        "silence_is_not_send": True,
        "live_human_review": _count_packages(root / LIVE_REVIEW_REL),
        "builder_out_human_review": _count_packages(review_dir),
        "live_sent": _count_non_readme(root / LIVE_SENT_REL),
        "note": (
            "Drafts is the builder workspace. "
            "Ready for review is the live review inbox. "
            "Neither is a send."
        ),
    }
    empty_summary = "No draft in Drafts yet."
    display = {
        "inbox": {
            "drafts": inbox["builder_out_human_review"],
            "ready_for_review": inbox["live_human_review"],
            "note": inbox["note"],
        },
        "score_label": "Package score",
        "empty": empty_summary,
        "status": RUN_DONE,
        "summary": empty_summary,
    }
    if latest is None:
        return {
            "kernel": "packages.strength.score_package",
            "found": False,
            "draft": None,
            "strength": None,
            "inbox": inbox,
            "run": _run_envelope(
                "review", RUN_DONE, empty_summary, workspace=log_to
            ),
            "artifacts": [],
            "display": display,
            "db": False,
            "external": False,
            "sent_written": False,
        }
    text = load_package(latest)
    scored = score_package(text, path=str(latest))
    rel = _rel(latest, root)
    draft_bin = (
        "Ready for review" if rel.startswith(LIVE_REVIEW_REL) else "Drafts"
    )
    artifact = _artifact_row(
        path=rel,
        kind="human_review",
        bin_label=draft_bin,
        fixture=_fixture_flagged(rel),
        name=scored.package_id,
        strength=scored.total if isinstance(scored.total, int) else None,
        preview=text[:400],
    )
    artifacts = [artifact] if artifact else []
    summary = (
        f"Package score {scored.total} — saved under {draft_bin}."
        if isinstance(scored.total, int)
        else f"Draft scored — saved under {draft_bin}."
    )
    display = {
        **display,
        "summary": summary,
        "status": RUN_DONE,
        "bin": draft_bin,
    }
    if record:
        _stamp_last_run(
            "review",
            workspace=workspace,
            path=rel,
            extra={"package_id": scored.package_id},
        )
    return {
        "kernel": "packages.strength.score_package",
        "found": True,
        "draft": {
            "path": rel,
            "package_id": scored.package_id,
            "text": text,
        },
        "strength": scored.to_dict(),
        "inbox": inbox,
        "run": _run_envelope(
            "review", RUN_DONE, summary, artifacts=artifacts, workspace=log_to
        ),
        "artifacts": artifacts,
        "display": display,
        "floor": STRENGTH_FLOOR,
        "db": False,
        "external": False,
        "sent_written": False,
        "score_is_send": False,
    }


def _review_roots(root: Path, workspace: Path) -> list[Path]:
    """Fail-closed roots: builder_out human_review + live Ready for review."""
    return [
        _anchored(workspace / "human_review"),
        _anchored(root / LIVE_REVIEW_REL),
    ]


def _is_allowed_draft(path: Path, root: Path, workspace: Path) -> bool:
    """Only pkg-*.md under builder_out / review inbox. No .db. No external data. No traversal."""
    if "\x00" in str(path):
        return False
    if not plain_file_inside(path, _review_roots(root, workspace)):
        return False
    try:
        resolved = path.resolve()
        if not resolved.is_file():
            return False
    except (OSError, RuntimeError, ValueError):
        return False
    if resolved.name == "README.md":
        return False
    if not resolved.name.startswith("pkg-") or resolved.suffix != ".md":
        return False
    rel = _rel(resolved, root)
    if _skip_secret_path(str(resolved)) or _skip_secret_path(rel):
        return False
    for allowed in _review_roots(root, workspace):
        try:
            resolved.relative_to(allowed)
            return True
        except ValueError:
            continue
    return False


def _latest_allowed_draft(root: Path, workspace: Path) -> Path | None:
    found: list[Path] = []
    for directory in _review_roots(root, workspace):
        if not directory.is_dir():
            continue
        for path in directory.glob("pkg-*.md"):
            if _is_allowed_draft(path, root, workspace):
                found.append(path)
    if not found:
        return None
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[0]


def _resolve_preview_draft(
    rel_path: str | None, root: Path, workspace: Path
) -> Path | None:
    """Fail closed: unknown / secret / outside builder_out+review → None."""
    if rel_path is None or str(rel_path).strip() == "":
        return _latest_allowed_draft(root, workspace)
    raw = str(rel_path).strip().replace("\\", "/")
    if "\x00" in raw or len(raw) > 512:
        return None
    if raw.startswith("/") or ".." in Path(raw).parts or _skip_secret_path(raw):
        return None
    candidate = (root / raw).resolve()
    if not _is_allowed_draft(candidate, root, workspace):
        return None
    return candidate


def _empty_package_preview() -> dict[str, Any]:
    return {
        "kernel": "packages.strength.score_package",
        "title": PLAIN_PREVIEW_TITLE,
        "found": False,
        "eligible": False,
        "download_enabled": False,
        "draft": None,
        "strength": None,
        "package_score": None,
        "fixture": False,
        "sample_only": False,
        "inbox": None,
        "db": False,
        "external": False,
        "sent_written": False,
        "score_is_send": False,
        "explicit_approval_send": False,
        "phase6": False,
        "display": {
            "title": PLAIN_PREVIEW_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": PLAIN_PREVIEW_HELPER,
            "line": PLAIN_PREVIEW_EMPTY,
            "download": PLAIN_DOWNLOAD,
            "download_helper": PLAIN_NO_DOWNLOAD,
            "sample": PLAIN_SAMPLE,
            "score_label": "Package score",
            "entry": PLAIN_PACKAGE_READY,
            "preview_action": PLAIN_PREVIEW_ACTION,
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def package_preview(
    *, out: Path | None = None, rel_path: str | None = None
) -> dict[str, Any]:
    """Counsel-ready pack metadata. Score only after real score_package.

    Looks at builder_out/human_review and packages/inbox/human_review.
    Never invents Package score, LEAD, or send. Download stays off unless
    the kernel found a draft and marked it eligible for review.
    """
    root = repo_root()
    workspace = builder_workspace(out)
    empty = _empty_package_preview()
    latest = _resolve_preview_draft(rel_path, root, workspace)
    if latest is None:
        return empty
    text = load_package(latest)
    scored = score_package(text, path=str(latest))
    rel = _rel(latest, root)
    fixture = _fixture_flagged(rel)
    eligible = bool(scored.eligible_for_inbox)
    score = scored.total if isinstance(scored.total, int) else None
    package_id = scored.package_id
    basename = latest.name
    line_parts: list[str] = []
    if package_id:
        line_parts.append(str(package_id))
    if score is not None:
        line_parts.append(f"Package score {score}")
    line_parts.append(basename)
    line = " · ".join(line_parts)
    display = dict(empty["display"])
    display["line"] = line
    display["helper"] = ""
    display["download_helper"] = "" if eligible else PLAIN_NO_DOWNLOAD
    display["basename"] = basename
    display["package_id"] = package_id
    if fixture:
        display["sample"] = PLAIN_SAMPLE
    return {
        "kernel": "packages.strength.score_package",
        "title": PLAIN_PREVIEW_TITLE,
        "found": True,
        "eligible": eligible,
        "download_enabled": eligible,
        "draft": {
            "path": rel,
            "basename": basename,
            "package_id": package_id,
            "text": text,
        },
        "strength": scored.to_dict(),
        "package_score": score,
        "fixture": fixture,
        "sample_only": fixture,
        "floor": STRENGTH_FLOOR,
        "db": False,
        "external": False,
        "sent_written": False,
        "score_is_send": False,
        "explicit_approval_send": False,
        "phase6": False,
        "display": display,
    }


def package_download(
    *, out: Path | None = None, rel_path: str | None = None
) -> dict[str, Any] | None:
    """Bytes only when kernel found a draft and eligible_for_inbox is true.

    Fail closed: path must sit under builder_out/human_review or the live
    review inbox. Never a send. Never a .db. Never external data.
    """
    root = repo_root()
    workspace = builder_workspace(out)
    latest = _resolve_preview_draft(rel_path, root, workspace)
    if latest is None or not _is_allowed_draft(latest, root, workspace):
        return None
    text = load_package(latest)
    scored = score_package(text, path=str(latest))
    if not scored.eligible_for_inbox:
        return None
    return {
        "kernel": "packages.strength.score_package",
        "path": latest,
        "filename": latest.name,
        "media_type": "text/markdown",
        "package_id": scored.package_id,
        "eligible": True,
        "sent_written": False,
        "db": False,
        "external": False,
    }


def commercial_surface(*, record: bool = False) -> dict[str, Any]:
    """Phase 5 wrapper tiles. UI does not invent UNKNOWN values."""
    report = build_report(root=repo_root())
    payload = report.to_dict()
    payload["kernel"] = "commercial.wrapper.build_report"
    payload["formatted"] = format_report(report)
    payload["explicit_approval_send"] = False
    payload["send_disabled"] = True
    payload["has_send_button"] = HAS_SEND_BUTTON
    payload["auto_send"] = AUTO_SEND
    payload["db"] = False
    payload["external"] = False
    # Wrapper tiles stay authoritative — UI must not overwrite UNKNOWN.
    payload["tiles"] = dict(TILES)
    payload["tiles"]["packages_sold"] = 0
    painted = _diligence_items(payload["tiles"])
    payload["ghosts"] = [row for row in painted if row.get("ghost")]
    payload["chips"] = [PLAIN_SOLD, PLAIN_WATCH_CHIP, PLAIN_UNKNOWN]
    summary = f"{PLAIN_SOLD}. {PLAIN_WATCH}. {PLAIN_PRIVATE_DB}. {PLAIN_MODEL_HELD}."
    payload["run"] = _run_envelope(
        "commercial", RUN_DONE, summary, workspace=builder_workspace() if record else None
    )
    payload["artifacts"] = []
    payload["display"] = {
        "buyer": (
            "You are buying detection software and the rules that keep it honest. "
            "You are not buying a lawyer network, a claim warehouse, or a user census. "
            f"{PLAIN_PRIVATE_DB}. {PLAIN_SOLD}. {PLAIN_WATCH}. "
            "This surface has no send button."
        ),
        "summary": summary,
        "sales": PLAIN_SOLD,
        "watch_list": PLAIN_WATCH,
        "private_db": PLAIN_PRIVATE_DB,
        "model": PLAIN_MODEL_HELD,
        "send": PLAIN_SEND_OFF,
        "priority": "Priority",
        "backlog": "Backlog",
        "status": RUN_DONE,
        "ghost": PLAIN_GHOST,
        "ghost_kind": PLAIN_GHOST_KIND,
        "unknown": PLAIN_UNKNOWN,
        "chips": [PLAIN_SOLD, PLAIN_WATCH_CHIP, PLAIN_UNKNOWN],
    }
    return payload


def _diligence_items(tiles: dict[str, Any]) -> list[dict[str, Any]]:
    """Paint wrapper tiles honestly. UNKNOWN stays UNKNOWN. Never invent sold."""
    items: list[dict[str, Any]] = []
    for key, label in DILIGENCE_LABELS.items():
        value = tiles.get(key)
        unknown = value == PLAIN_UNKNOWN
        sold_zero = key == "packages_sold" and value == 0
        shown: Any = PLAIN_SOLD if sold_zero else value
        if unknown:
            shown = PLAIN_UNKNOWN
        items.append(
            {
                "key": key,
                "label": label,
                "value": value,
                "shown": shown,
                "unknown": unknown,
                "ghost": PLAIN_GHOST if unknown else "",
                "kind": PLAIN_GHOST_KIND if unknown else "",
            }
        )
    items.append(
        {
            "key": "private_db",
            "label": "Private database",
            "value": None,
            "shown": PLAIN_GHOST,
            "unknown": True,
            "ghost": PLAIN_GHOST,
            "kind": PLAIN_GHOST_KIND,
        }
    )
    return items


def get_started() -> dict[str, Any]:
    """In-app guided path. Six steps. Never a send step."""
    steps = [
        {
            "n": 1,
            "title": "Clone the repo",
            "helper": CLONE_HELPER,
            "cta": None,
            "send": False,
        },
        {
            "n": 2,
            "title": "Install & run",
            "helper": UVICORN_CMD,
            "cta": None,
            "send": False,
        },
        {
            "n": 3,
            "title": "Open Home",
            "helper": APP_URL,
            "cta": None,
            "send": False,
        },
        {
            "n": 4,
            "title": "Run Demo",
            "helper": "ready vs blocked",
            "cta": "Open Demo",
            "jump": "demo",
            "send": False,
        },
        {
            "n": 5,
            "title": "Build package",
            "helper": "then Review",
            "cta": "Build package",
            "jump": "builder",
            "send": False,
        },
        {
            "n": 6,
            "title": "Preview / download pack",
            "helper": "Package ready",
            "cta": "Package ready",
            "jump": "review",
            "send": False,
        },
    ]
    return {
        "kernel": "ui.kernel.get_started",
        "title": GUIDE_TITLE,
        "lede": GUIDE_LEDE,
        "steps": steps,
        "ctas": list(GUIDE_CTAS),
        "send_step": False,
        "explicit_approval_send": False,
        "sent_written": False,
        "packages_sold": 0,
        "db": False,
        "external": False,
        "phase6": False,
        "display": {
            "title": GUIDE_TITLE,
            "lede": GUIDE_LEDE,
            "empty": GUIDE_LEDE,
        },
    }


def how_to_run() -> dict[str, Any]:
    """Buyer-plain clone, venv, and uvicorn from the README."""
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
        "send": False,
        "explicit_approval_send": False,
        "sent_written": False,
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


def diligence() -> dict[str, Any]:
    """Honest diligence tiles from commercial.wrapper.build_report.

    Label matches source. UNKNOWN stays UNKNOWN. Never invent ARR/users/sold.
    """
    report = build_report(root=repo_root())
    tiles = dict(report.tiles)
    items = _diligence_items(tiles)
    ghosts = [row for row in items if row.get("ghost")]
    return {
        "kernel": "commercial.wrapper.build_report",
        "title": DILIGENCE_TITLE,
        "tiles": tiles,
        "items": items,
        "ghosts": ghosts,
        "chips": [PLAIN_SOLD, PLAIN_WATCH_CHIP, PLAIN_UNKNOWN],
        "packages_sold": int(report.packages_sold),
        "unknown_stays_unknown": True,
        "invented": False,
        "send": False,
        "explicit_approval_send": False,
        "sent_written": False,
        "has_send_button": False,
        "db": False,
        "external": False,
        "phase6": False,
        "display": {
            "title": DILIGENCE_TITLE,
            "sales": PLAIN_SOLD,
            "watch_list": PLAIN_WATCH_CHIP,
            "unknown": PLAIN_UNKNOWN,
            "ghost": PLAIN_GHOST,
            "ghost_kind": PLAIN_GHOST_KIND,
            "chips": [PLAIN_SOLD, PLAIN_WATCH_CHIP, PLAIN_UNKNOWN],
        },
    }


_UNLOCK_SEND_FLAGS = (
    "explicit_approval_send_enabled",
    "unlock_send",
    "send_enabled",
    "has_send_button",
)
_DB_OPEN_KEYS = ("db_path", "sqlite", "sqlite3", "duckdb", "--db", "database")


def _snapshot_unlocks_send(data: dict[str, Any]) -> bool:
    """True if the snapshot tries to unlock explicit approval send."""
    if any(data.get(key) is True for key in _UNLOCK_SEND_FLAGS):
        return True
    flag = data.get("explicit_approval_send")
    if flag is True:
        return True
    if isinstance(flag, dict) and (
        flag.get("enabled") is True or flag.get("locked") is False
    ):
        return True
    gates = data.get("gates")
    if isinstance(gates, dict) and gates.get("explicit_approval_send") is True:
        return True
    return False


def _snapshot_opens_db(data: dict[str, Any]) -> bool:
    """Home never opens .db. Soft-reject any snapshot that asks to."""
    if data.get("db") is True or data.get("external") is True:
        return True
    if any(data.get(key) for key in _DB_OPEN_KEYS):
        return True
    return False


def _load_home_snapshot(root: Path, dest: Path | None = None) -> dict[str, Any] | None:
    """Optional Data desk snapshot. Invalid / missing / send-unlock / .db → None.

    Soft-rejects ``explicit_approval_send_enabled: true``. Home never opens a ``.db``
    path; ``--db`` is emitter-only.
    """
    dest = dest or (root / HOME_SNAPSHOT_REL)
    if not dest.is_file():
        return None
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("schema") != HOME_SNAPSHOT_SCHEMA:
        return None
    if _snapshot_opens_db(data):
        return None
    if _snapshot_unlocks_send(data):
        return None
    return data


def home_snapshot(*, root: Path | None = None, path: Path | None = None) -> dict[str, Any] | None:
    """Public snapshot loader. Never opens ``.db``. Soft-rejects send unlocks."""
    base = root or repo_root()
    return _load_home_snapshot(base, dest=path)


_SOLD_LINE = re.compile(r"Packages sold\s+(\d+)", re.IGNORECASE)
_SOLD_EQ = re.compile(r"\bsold\s*=\s*(\d+)\b", re.IGNORECASE)


def _parse_wrapper_sold_text(text: str) -> int | None:
    """Parse human wrapper stdout. Fail closed if sold is not recitable."""
    if not text:
        return None
    match = _SOLD_LINE.search(text) or _SOLD_EQ.search(text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except (TypeError, ValueError):
        return None


def _wrapper_sold_from_cli(root: Path) -> tuple[int | None, str]:
    """Phase 5 SSOT: invoke ``python -m commercial.wrapper``. Never hardcode sold."""
    cmd_json = [sys.executable, "-m", "commercial.wrapper", "--json"]
    try:
        proc = subprocess.run(
            cmd_json,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, "commercial.wrapper"
    if proc.returncode == 0 and proc.stdout.strip():
        try:
            payload = json.loads(proc.stdout)
            if isinstance(payload, dict) and "packages_sold" in payload:
                return int(payload["packages_sold"]), "python -m commercial.wrapper --json"
        except (json.JSONDecodeError, TypeError, ValueError):
            parsed = _parse_wrapper_sold_text(proc.stdout)
            if parsed is not None:
                return parsed, "python -m commercial.wrapper --json"
    try:
        human = subprocess.run(
            [sys.executable, "-m", "commercial.wrapper"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, "commercial.wrapper"
    parsed = _parse_wrapper_sold_text(human.stdout)
    if parsed is None:
        return None, "python -m commercial.wrapper"
    return parsed, "python -m commercial.wrapper"


def _sold_fail_closed(
    wrapper_sold: int | None, snapshot: dict[str, Any] | None
) -> int | None:
    """Dual sold sources. Disagreement → None. Never invent sold>0."""
    if wrapper_sold is None:
        return None
    try:
        wrapper_n = int(wrapper_sold)
    except (TypeError, ValueError):
        return None
    if snapshot is None or "sold" not in snapshot:
        return wrapper_n
    try:
        snap_n = int(snapshot["sold"])
    except (TypeError, ValueError):
        return None
    if snap_n != wrapper_n:
        return None
    return wrapper_n


def _artifact_items(
    directory: Path,
    pattern: str,
    *,
    root: Path,
    bin_label: str,
    kind: str,
) -> list[dict[str, Any]]:
    if directory.is_symlink() or not directory.is_dir():
        return []
    items: list[dict[str, Any]] = []
    anchor = (_anchored(directory),)
    for path in sorted(directory.glob(pattern)):
        if path.name == "README.md" or not plain_file_inside(path, anchor):
            continue
        rel = _rel(path, root)
        items.append(
            {
                "name": path.name,
                "path": rel,
                "mtime": _mtime_iso(path) or "",
                "kind": kind,
                "bin": bin_label,
                "fixture": _fixture_flagged(rel),
                "strength": None,
            }
        )
    return items


def list_artifacts(*, out: Path | None = None) -> dict[str, Any]:
    """Drafts / Ready for review / fixture-flagged paths the server already knows."""
    root = repo_root()
    workspace = builder_workspace(out)
    review_dir = workspace / "human_review"
    snapshot = home_snapshot(root=root)
    snap_artifacts: list[dict[str, Any]] = []
    if snapshot:
        raw_arts = snapshot.get("artifacts")
        if isinstance(raw_arts, list):
            for row in raw_arts:
                if not isinstance(row, dict):
                    continue
                path = row.get("path")
                kind = row.get("kind")
                fixture = bool(row.get("fixture"))
                if fixture:
                    bin_label = "Case data"
                elif kind == "human_review":
                    bin_label = "Drafts"
                elif kind == "hunger":
                    bin_label = "Priority list"
                else:
                    bin_label = "Case data"
                snap_artifacts.append(
                    {
                        "path": path,
                        "kind": kind,
                        "fixture": fixture,
                        "strength": row.get("strength")
                        if isinstance(row.get("strength"), int)
                        else None,
                        "bin": bin_label,
                        "name": Path(str(path)).name if path else "",
                    }
                )
    drafts = _artifact_items(
        review_dir, "pkg-*.md", root=root, bin_label="Drafts", kind="human_review"
    )
    ready = _artifact_items(
        root / LIVE_REVIEW_REL,
        "pkg-*.md",
        root=root,
        bin_label="Ready for review",
        kind="human_review",
    )
    hunger = _artifact_items(
        workspace / "hunger",
        "SYN-*.json",
        root=root,
        bin_label="Priority list",
        kind="hunger",
    )
    flat = list(drafts) + list(ready) + list(hunger) + list(snap_artifacts)
    items = [row for row in flat if not _skip_secret_path(str(row.get("path") or ""))]
    return {
        "kernel": "ui.kernel.list_artifacts",
        "title": "Artifacts",
        "empty": PLAIN_NO_ARTIFACTS,
        "nothing_landed": PLAIN_NOTHING_LANDED,
        "drafts": drafts,
        "hunger": hunger,
        "ready_for_review": ready,
        "snapshot": snap_artifacts,
        "fixtures_flagged": True,
        "fixture_paths": ["packages/fixtures/", "packages/demo/"],
        "flat": flat,
        "items": items,
        "helper": "" if items else PLAIN_NO_ARTIFACTS,
        "db": False,
        "external": False,
        "sent_written": False,
        "display": {
            "title": "Artifacts",
            "empty": PLAIN_NO_ARTIFACTS,
            "nothing_landed": PLAIN_NOTHING_LANDED,
            "fixture": "Fixture",
        },
    }


def run_one(
    action: str,
    *,
    kind: str | None = None,
    mode: str | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    """One-click Demo / Build package / Review / Commercial. Real kernel only."""
    if action == "demo":
        if kind not in (None, "", "ready", "bounce"):
            raise UiError("demo kind must be ready or bounce")
        chosen = kind or "ready"
        return run_demo(chosen)  # type: ignore[arg-type]
    if action == "builder":
        if mode not in (None, "", "ready", "bounce", "pull"):
            raise UiError("build mode must be ready, bounce, or pull")
        chosen_mode = mode or "ready"
        return run_builder(chosen_mode, out=out)  # type: ignore[arg-type]
    if action == "review":
        return review_latest(out=out, record=True)
    if action == "commercial":
        return commercial_surface(record=True)
    raise UiError(
        f"unknown run action: {action}. Use demo, build (or builder), review, or commercial."
    )


def _ready_card(
    count: int | None,
    *,
    empty_helper: str,
    label: str,
    empty_value: Any = None,
) -> dict[str, Any]:
    """Empty is an em dash — never a fake score."""
    if count is None or count == 0:
        return {
            "value": empty_value,
            "display": "—",
            "helper": empty_helper,
            "count": count,
            "shown": "—",
            "label": label,
        }
    return {
        "value": count,
        "display": str(count),
        "helper": "",
        "count": count,
        "shown": count,
        "label": label,
    }


def home(*, out: Path | None = None) -> dict[str, Any]:
    """Home payload. Fail closed. Does not invent Strength / LEAD / send.

    Emitter-only: no ``--db``, no db path. Dual sold sources fail closed.
    explicit approval send stays off even if a snapshot claims otherwise.
    """
    root = repo_root()
    workspace = builder_workspace(out)
    review_dir = workspace / "human_review"

    kernel_ok = True
    try:
        info = health()
    except (OSError, ValueError, TypeError):
        info = {}
        kernel_ok = False

    wrapper_sold, sold_source = _wrapper_sold_from_cli(root)

    snapshot = home_snapshot(root=root)
    sold = _sold_fail_closed(wrapper_sold, snapshot)
    snap_probed = snapshot.get("last_probed_at") if snapshot else None
    snap_artifacts: list[dict[str, Any]] = []
    if snapshot:
        raw_arts = snapshot.get("artifacts")
        if isinstance(raw_arts, list):
            for row in raw_arts:
                if not isinstance(row, dict):
                    continue
                snap_artifacts.append(
                    {
                        "path": row.get("path"),
                        "kind": row.get("kind"),
                        "fixture": bool(row.get("fixture")),
                        "strength": row.get("strength")
                        if isinstance(row.get("strength"), int)
                        else None,
                    }
                )

    try:
        drafts = _count_packages(review_dir)
        ready_for_review = _count_packages(root / LIVE_REVIEW_REL)
    except OSError:
        drafts = 0
        ready_for_review = 0

    case_data_count: int | None = None
    if snapshot:
        feed = snapshot.get("feedstock")
        if isinstance(feed, dict):
            counts = feed.get("counts")
            if isinstance(counts, dict) and "case_data_ready" in counts:
                try:
                    case_data_count = int(counts["case_data_ready"])
                except (TypeError, ValueError):
                    case_data_count = None

    case_ready = bool(case_data_count and case_data_count > 0)
    # One name for the primary build action everywhere (Home, Build tab, docs).
    builder_label = "Build package"

    stamps = _read_last_run(workspace)
    demo_row = _last_run_row(stamp=stamps.get("demo"), artifact=None, root=root)
    builder_row = _last_run_row(
        stamp=stamps.get("builder"),
        artifact=_latest_workspace_artifact(workspace),
        root=root,
    )
    review_row = _last_run_row(
        stamp=stamps.get("review"),
        artifact=_latest_markdown(review_dir) if review_dir.is_dir() else None,
        root=root,
    )

    drafts_card = _ready_card(drafts, empty_helper="Nothing drafted yet", label="Drafts")
    review_card = _ready_card(
        ready_for_review,
        empty_helper="No packages waiting",
        label="Ready for review",
    )
    case_card = _ready_card(
        case_data_count,
        empty_helper="No case data loaded",
        label="Case data ready",
        empty_value=False,
    )

    sales_display = PLAIN_SOLD if sold == 0 else ("—" if sold is None else str(sold))
    status_label = "Online" if kernel_ok else "Offline"
    send_lock = {
        "enabled": False,
        "label": "Your approval to send",
        "locked": True,
        "helper": "Lawyer send only · locked here",
    }

    return {
        "ok": kernel_ok,
        "app_status": status_label,
        "sales": sales_display,
        "watch": PLAIN_WATCH_CHIP,
        "extra_packs": "Extra packs off",
        "closed": "Closed · enforced",
        "ready": {
            "drafts": drafts_card,
            "ready_for_review": review_card,
            "case_data_ready": case_card,
        },
        "last_run": {
            "last_demo": demo_row["at"],
            "last_build_package": builder_row["at"],
            "last_review": review_row["at"],
            "demo": demo_row,
            "builder": builder_row,
            "review": review_row,
        },
        "case_data_ready": case_ready,
        "builder_button_label": builder_label,
        "explicit_approval_send": send_lock,
        "kernel": "ui.kernel.home",
        "reachable": kernel_ok,
        "status": "online" if kernel_ok else "offline",
        "packages_sold": sold,
        "score_is_send": False,
        "has_send_button": False,
        "auto_send": False,
        "phase6": False,
        "db": False,
        "external": False,
        "sent_written": False,
        "whats_ready": {
            "drafts": drafts_card,
            "ready_for_review": review_card,
            "case_data_ready": case_card,
            "counsel_gate": None,
        },
        "calls": info.get("calls")
        or {
            "home": "ui.kernel.home",
            "demo": "packages.feedstock_gate.probe_from_record",
            "builder": "packages.package_builder.run_loop",
            "review": "packages.strength.score_package",
            "commercial": "python -m commercial.wrapper --json",
        },
        "sold_source": sold_source,
        "snapshot": {
            "schema": HOME_SNAPSHOT_SCHEMA,
            "path": HOME_SNAPSHOT_REL,
            "emitter": HOME_SNAPSHOT_EMITTER,
            "doc": HOME_SNAPSHOT_DOC,
            "present": snapshot is not None,
            "last_probed_at": snap_probed,
            "sold_label": (snapshot or {}).get("sold_label") if snapshot else None,
            "counts": (
                (snapshot.get("feedstock") or {}).get("counts")
                if isinstance(snapshot, dict)
                and isinstance(snapshot.get("feedstock"), dict)
                else None
            ),
        },
        "artifacts": {
            "drafts": _artifact_items(
                review_dir, "pkg-*.md", root=root, bin_label="Drafts", kind="human_review"
            ),
            "hunger": _artifact_items(
                workspace / "hunger",
                "SYN-*.json",
                root=root,
                bin_label="Priority list",
                kind="hunger",
            ),
            "ready_for_review": _artifact_items(
                root / LIVE_REVIEW_REL,
                "pkg-*.md",
                root=root,
                bin_label="Ready for review",
                kind="human_review",
            ),
            "snapshot": snap_artifacts,
            "fixtures_flagged": True,
            "fixture_paths": ["packages/fixtures/", "packages/demo/"],
        },
        "display": {
            "headline": HOME_HEADLINE,
            "sub": HOME_SUB,
            "status": status_label,
            "sales": sales_display,
            "watch_list": PLAIN_WATCH_CHIP,
            "sample": "Extra packs off",
            "closed": "Closed · enforced",
            "send_lock": PLAIN_SEND_LOCK,
            "none_yet": PLAIN_NONE_YET,
            "empty": "—",
            "operate": "Operate from here — Your approval to send stays locked.",
            "guide": GUIDE_TITLE,
            "guide_lede": GUIDE_LEDE,
            "diligence": DILIGENCE_TITLE,
            "how_to_run": HOWTO_TITLE,
            "ghost": PLAIN_GHOST,
        },
        "guide": get_started(),
        "diligence": diligence(),
        "how_to_run": how_to_run(),
    }


def hunger_rank() -> dict[str, Any]:
    """Read-only hunger rank of the Phase 3 demo tickets. Not a user list."""
    root = repo_root()
    try:
        tickets = load_tickets(root / DEMO_TICKETS_REL)
        ranked = rank_tickets(tickets, pullable_only=False)
    except FileNotFoundError as exc:
        raise UiError(f"Demo tickets missing: {DEMO_TICKETS_REL}") from exc
    except TicketError as exc:
        raise UiError(f"Demo tickets are not valid: {scrub_public(str(exc))}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UiError(f"Demo tickets are not valid JSON: {DEMO_TICKETS_REL}") from exc
    return {
        "kernel": "hunger.ranker.rank_tickets",
        "source": DEMO_TICKETS_REL,
        "tickets": [
            {
                "rank": row.get("rank"),
                "id": row.get("id"),
                "priority_score": row.get("priority_score"),
                "gap_type": row.get("gap_type"),
                "status": row.get("status"),
                "subject": row.get("subject"),
                "reason": row.get("reason"),
                "display": {
                    "gap": _plain_gap(
                        str(row.get("gap_type")) if row.get("gap_type") is not None else None
                    ),
                },
            }
            for row in ranked
        ],
        "live_hunger_note": (
            "Live priority tickets may be empty. "
            "This panel ranks demo tickets only. "
            f"{PLAIN_PRIVATE_DB}."
        ),
        "db": False,
        "external": False,
    }


def _load_people_map_snapshot(
    root: Path, dest: Path | None = None
) -> dict[str, Any] | None:
    """Optional graph snapshot. Invalid / missing / send-unlock / .db → None."""
    dest = dest or (root / PEOPLE_MAP_SNAPSHOT_REL)
    if not dest.is_file():
        return None
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("schema") != PEOPLE_MAP_SNAPSHOT_SCHEMA:
        return None
    if _snapshot_opens_db(data) or _snapshot_unlocks_send(data):
        return None
    return data


def _node_row(
    *,
    node_id: str,
    kind: str,
    label: str,
    role: str = "",
    fixture: bool = False,
    source: str = "",
) -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": kind,
        "label": label,
        "role": role,
        "fixture": bool(fixture),
        "source": source,
    }


def _edge_row(
    *,
    source_id: str,
    target_id: str,
    link_type: str,
    source: str,
    fixture: bool = False,
) -> dict[str, Any]:
    kind = link_type if link_type in LINK_TYPE_LABELS else "affiliation"
    return {
        "source": source_id,
        "target": target_id,
        "type": kind,
        "label": LINK_TYPE_LABELS[kind],
        "fixture": bool(fixture),
        "cite": source,
    }


def _snapshot_graph(snapshot: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Copy snapshot nodes/edges only when both ends exist. Never invent."""
    raw_nodes = snapshot.get("nodes")
    raw_edges = snapshot.get("edges")
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(raw_nodes, list):
        for row in raw_nodes:
            if not isinstance(row, dict):
                continue
            node_id = str(row.get("id") or "").strip()
            if not node_id or node_id in seen:
                continue
            seen.add(node_id)
            nodes.append(
                _node_row(
                    node_id=node_id,
                    kind=str(row.get("kind") or "npi"),
                    label=str(row.get("label") or node_id),
                    role=str(row.get("role") or ""),
                    fixture=bool(row.get("fixture")),
                    source=str(row.get("source") or PEOPLE_MAP_SNAPSHOT_REL),
                )
            )
    ids = {row["id"] for row in nodes}
    edges: list[dict[str, Any]] = []
    if isinstance(raw_edges, list):
        for row in raw_edges:
            if not isinstance(row, dict):
                continue
            src = str(row.get("source") or "").strip()
            dst = str(row.get("target") or "").strip()
            if not src or not dst or src not in ids or dst not in ids:
                continue
            edges.append(
                _edge_row(
                    source_id=src,
                    target_id=dst,
                    link_type=str(row.get("type") or "affiliation"),
                    source=str(row.get("cite") or PEOPLE_MAP_SNAPSHOT_REL),
                    fixture=bool(row.get("fixture")),
                )
            )
    return nodes, edges


def people_map(*, seed: str | None = None) -> dict[str, Any]:
    """People map. Snapshot only. Fail closed. Never invent edges.

    Binds ``ui/people_map.v0.json`` (``fraudforge.ui.people_map.v0``) only.
    UI does not open ``.db``. Missing / invalid snapshot → empty network.
    Wrapper People graph tile stays UNKNOWN / —. Never a full AO dump.
    """
    root = repo_root()
    report = build_report(root=root)
    tiles = dict(report.tiles)
    graph_size = tiles.get("people_graph_size")
    unknown_size = graph_size == PLAIN_UNKNOWN or graph_size is None
    size_display = "—" if unknown_size else graph_size

    snapshot = _load_people_map_snapshot(root)
    snap_nodes, snap_edges = _snapshot_graph(snapshot) if snapshot else ([], [])
    scope = snapshot.get("scope") if snapshot and isinstance(snapshot.get("scope"), dict) else {}
    seeds: list[dict[str, Any]] = []
    seen_seeds: set[str] = set()

    def _add_seed(npi: str, kind: str, label: str) -> None:
        text = str(npi or "").strip()
        if text.startswith("npi:"):
            text = text[4:]
        if not text or text in seen_seeds:
            return
        seen_seeds.add(text)
        seeds.append({"id": text, "kind": kind, "label": label or text, "fixture": False})

    if snapshot:
        for npi in list(scope.get("seeds") or []) + list(scope.get("on_call") or []):
            _add_seed(str(npi), "snapshot", str(npi))

    chosen = (seed or "").strip()
    nodes = list(snap_nodes)
    edges = list(snap_edges)
    if chosen:
        keep = {chosen, f"npi:{chosen}"}
        for edge in edges:
            if edge["source"] in keep or edge["target"] in keep:
                keep.add(edge["source"])
                keep.add(edge["target"])
        nodes = [row for row in nodes if row["id"] in keep]
        edges = [
            edge
            for edge in edges
            if edge["source"] in keep and edge["target"] in keep
        ]

    found = bool(edges)
    helper = PLAIN_GHOST
    need = PLAIN_NEED_SNAPSHOT
    if found:
        helper = ""
        need = ""

    enforcement = snapshot.get("enforcement") if snapshot else []
    closed_count = len(enforcement) if isinstance(enforcement, list) else 0

    return {
        "kernel": "ui.kernel.people_map",
        "title": PEOPLE_MAP_TITLE,
        "seed": chosen or None,
        "found": found,
        "nodes": nodes,
        "edges": edges,
        "seeds": seeds,
        "people_graph_size": graph_size,
        "graph_size_display": size_display,
        "unknown_size": unknown_size,
        "invented": False,
        "snapshot": {
            "schema": PEOPLE_MAP_SNAPSHOT_SCHEMA,
            "path": PEOPLE_MAP_SNAPSHOT_REL,
            "emitter": PEOPLE_MAP_SNAPSHOT_EMITTER,
            "doc": PEOPLE_MAP_SNAPSHOT_DOC,
            "present": snapshot is not None,
        },
        "closed_count": closed_count,
        "explicit_approval_send": False,
        "sent_written": False,
        "packages_sold": 0,
        "db": False,
        "external": False,
        "phase6": False,
        "display": {
            "title": PEOPLE_MAP_TITLE,
            "empty": PLAIN_GHOST,
            "need_snapshot": need,
            "ghost": PLAIN_GHOST,
            "size": size_display,
            "size_label": "People graph",
            "helper": helper,
            "link_types": list(LINK_TYPE_LABELS.values()),
        },
    }


def last_attempt_rel(root: Path) -> str | None:
    """Relative path of the newest saved attempt, or None when none exists."""
    folder = root / "retrain" / "attempts"
    if not folder.is_dir():
        return None
    anchor = (_anchored(folder),)
    found = sorted(
        path for path in folder.glob("attempt-*.json") if plain_file_inside(path, anchor)
    )
    if not found:
        return None
    return found[-1].relative_to(root).as_posix()


def _load_last_attempt(root: Path) -> dict[str, Any] | None:
    rel = last_attempt_rel(root)
    if rel is None:
        return None
    dest = root / rel
    if not dest.is_file():
        return None
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    return data if isinstance(data, dict) else None


def _ml_score_roots(root: Path, workspace: Path) -> list[Path]:
    """Fail-closed roots: builder_out, live review, demo rebuild, fixtures."""
    return [
        _anchored(workspace / "human_review"),
        _anchored(root / LIVE_REVIEW_REL),
        _anchored(root / "packages" / "demo"),
        _anchored(root / "packages" / "fixtures"),
    ]


def _is_scoreable_path(path: Path, root: Path, workspace: Path) -> bool:
    """Only pkg-*.md under builder_out / review / demo / fixtures. No .db. No external data."""
    if "\x00" in str(path):
        return False
    if not plain_file_inside(path, _ml_score_roots(root, workspace)):
        return False
    try:
        resolved = path.resolve()
        if not resolved.is_file():
            return False
    except (OSError, RuntimeError, ValueError):
        return False
    if resolved.name == "README.md":
        return False
    if not resolved.name.startswith("pkg-") or resolved.suffix != ".md":
        return False
    rel = _rel(resolved, root)
    if _skip_secret_path(str(resolved)) or _skip_secret_path(rel):
        return False
    if rel.startswith("packages/inbox/sent/"):
        return False
    for allowed in _ml_score_roots(root, workspace):
        try:
            resolved.relative_to(allowed)
            return True
        except ValueError:
            continue
    return False


def _looks_like_package_text(text: str) -> bool:
    raw = text or ""
    if raw.count("\n") < 2 and len(raw) < 120:
        return False
    if PKG_ID_RE.search(raw) and raw.count("\n") >= 2:
        return True
    return any(marker in raw for marker in PASTE_MARKERS)


def _unsafe_score_query(raw: str) -> bool:
    text = (raw or "").strip()
    if not text:
        return False
    if _skip_secret_path(text):
        return True
    if ".." in Path(text).parts:
        return True
    lower = text.lower()
    return lower.endswith((".db", ".duckdb", ".sqlite", ".sqlite3"))


def _case_row(path: Path, root: Path, workspace: Path) -> dict[str, Any] | None:
    if not _is_scoreable_path(path, root, workspace):
        return None
    rel = _rel(path, root)
    fixture = _fixture_flagged(rel)
    package_id = None
    match = PKG_ID_RE.search(path.stem)
    if match:
        package_id = match.group(0)
    npi = extract_npi(path.name)
    if fixture:
        bin_label = PLAIN_SAMPLE
    elif rel.startswith(LIVE_REVIEW_REL):
        bin_label = "Ready for review"
    else:
        bin_label = "Drafts"
    return {
        "id": package_id or npi or path.stem,
        "npi": npi,
        "package_id": package_id,
        "path": rel,
        "label": package_id or npi or path.name,
        "fixture": fixture,
        "sample_only": fixture,
        "bin": bin_label,
        "package_score": None,
    }


def _list_ml_cases(root: Path, workspace: Path) -> list[dict[str, Any]]:
    """List scoreable drafts. Never attach a Package score here."""
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for directory in _ml_score_roots(root, workspace):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("pkg-*.md")):
            row = _case_row(path, root, workspace)
            if row is None or row["path"] in seen:
                continue
            seen.add(row["path"])
            found.append(row)
    found.sort(key=lambda row: (row["fixture"], row["path"]))
    # One row per case id. A real draft (Drafts / Ready for review) wins over
    # the bundled sample of the same package, so 0000000881 is listed once.
    unique: list[dict[str, Any]] = []
    ids: set[str] = set()
    for row in found:
        key = str(row.get("id") or row["path"])
        if key in ids:
            continue
        ids.add(key)
        unique.append(row)
    return unique


def _find_package_for_npi(npi: str, root: Path, workspace: Path) -> Path | None:
    patterns = (f"pkg-*-{npi}-v*.md", f"pkg-*-{npi}-*.md")
    for directory in _ml_score_roots(root, workspace):
        if not directory.is_dir():
            continue
        for pattern in patterns:
            matches = sorted(
                path
                for path in directory.glob(pattern)
                if _is_scoreable_path(path, root, workspace)
            )
            if matches:
                return matches[0]
    rebuild = find_draft_for_npi(npi, root=root)
    if rebuild is not None and _is_scoreable_path(rebuild, root, workspace):
        return rebuild
    return None


def _find_package_for_id(package_id: str, root: Path, workspace: Path) -> Path | None:
    stem = package_id[:-3] if package_id.endswith(".md") else package_id
    name = f"{stem}.md"
    for directory in _ml_score_roots(root, workspace):
        candidate = directory / name
        if _is_scoreable_path(candidate, root, workspace):
            return candidate
    return None


def _resolve_score_target(
    query: str, root: Path, workspace: Path
) -> tuple[Path | None, str | None, str | None]:
    """Return (path, paste_text, block_reason). Never invent a score."""
    raw = (query or "").strip()
    if not raw:
        return None, None, PLAIN_ML_NO_QUERY
    if _looks_like_package_text(raw):
        return None, raw, None
    if _unsafe_score_query(raw):
        return None, None, PLAIN_ML_NO_PACKAGE
    pkg = PKG_ID_RE.search(raw)
    if pkg:
        found = _find_package_for_id(pkg.group(0), root, workspace)
        if found is not None:
            return found, None, None
        return None, None, PLAIN_ML_NO_PACKAGE
    npi = extract_npi(raw)
    if npi and raw.replace(" ", "").replace("-", "") == npi:
        found = _find_package_for_npi(npi, root, workspace)
        if found is not None:
            return found, None, None
        return None, None, PLAIN_ML_NO_PACKAGE
    if raw.isdigit() or re.fullmatch(r"npi[:\s]*\d{10}", raw, flags=re.I):
        digits = extract_npi(raw)
        if digits:
            found = _find_package_for_npi(digits, root, workspace)
            if found is not None:
                return found, None, None
        return None, None, PLAIN_ML_NO_PACKAGE
    maybe_name = Path(raw.replace("\\", "/")).name
    if maybe_name.startswith("pkg-") and maybe_name.endswith(".md"):
        found = _find_package_for_id(maybe_name, root, workspace)
        if found is not None:
            return found, None, None
    return None, None, PLAIN_ML_NOT_CALLABLE


def _score_package_payload(
    *, text: str, path: Path | None, root: Path
) -> dict[str, Any]:
    rel = _rel(path, root) if path is not None else None
    scored = score_package(text, path=str(path) if path is not None else None)
    total = scored.total if isinstance(scored.total, int) else None
    fixture = _fixture_flagged(rel)
    return {
        "kernel": "packages.strength.score_package",
        "ok": total is not None,
        "scored": total is not None,
        "package_id": scored.package_id,
        "package_score": total,
        "strength": scored.to_dict() if total is not None else None,
        "eligible": bool(scored.eligible_for_inbox),
        "path": rel,
        "fixture": fixture,
        "sample_only": fixture,
        "query_type": "paste" if path is None else "package",
    }


def _blocked_score_row(*, query: str | None, error: str) -> dict[str, Any]:
    return {
        "kernel": "packages.strength.score_package",
        "ok": False,
        "scored": False,
        "query": echo_query(query),
        "package_id": None,
        "package_score": None,
        "strength": None,
        "eligible": False,
        "path": None,
        "fixture": False,
        "sample_only": False,
        "error": error,
    }


def _split_batch_tokens(batch: str | None, selected: list[str] | None) -> list[str]:
    tokens: list[str] = []
    for item in selected or []:
        text = str(item or "").strip()
        if text:
            tokens.append(text)
    raw = (batch or "").strip()
    if raw:
        for part in re.split(r"[\s,;]+", raw):
            text = part.strip()
            if text:
                tokens.append(text)
    seen: set[str] = set()
    out: list[str] = []
    for token in tokens:
        if token in seen:
            continue
        seen.add(token)
        out.append(token)
    return out


def _ml_desk_display(
    *,
    cases: list[dict[str, Any]],
    status: str,
    summary: str,
    helper: str,
) -> dict[str, Any]:
    return {
        "title": ML_DESK_TITLE,
        "banner": PLAIN_MODEL_HELD,
        "not_a_promote": PLAIN_NOT_PROMOTE,
        "empty": PLAIN_PREVIEW_EMPTY,
        "helper": helper,
        "score": PLAIN_SCORE_NOW,
        "search": PLAIN_SEARCH_CASES,
        "batch": PLAIN_SCORE_BATCH,
        "cases_empty": PLAIN_NO_CASES,
        "sample": PLAIN_SAMPLE,
        "promote": PLAIN_PROMOTE,
        "promote_helper": PLAIN_PROMOTE_GATED,
        "placeholder": PLAIN_QUERY_PLACEHOLDER,
        "status": status,
        "summary": summary,
        "train": PLAIN_ML_TRAIN_LOCKED,
        "send_lock": PLAIN_SEND_LOCK,
    }


def ml_desk(*, out: Path | None = None) -> dict[str, Any]:
    """ML desk. Last attempt banner. Cases listed. No invented scores."""
    root = repo_root()
    workspace = builder_workspace(out)
    attempt_rel = last_attempt_rel(root)
    attempt = _load_last_attempt(root)
    keep = True
    if attempt is not None:
        keep = bool(attempt.get("keep_incumbent", True))
    decision = (attempt or {}).get("decision")
    attempt_id = (attempt or {}).get("attempt_id")
    cases = _list_ml_cases(root, workspace)
    return {
        "kernel": "ui.kernel.ml_desk",
        "title": ML_DESK_TITLE,
        "banner": PLAIN_MODEL_HELD,
        "not_a_promote": True,
        "promote": False,
        "train_enabled": False,
        "score_callable": True,
        "package_score": None,
        "scores": [],
        "cases": cases,
        "last_attempt": {
            "id": attempt_id,
            "path": attempt_rel if attempt else None,
            "decision": decision,
            "keep_incumbent": keep,
            "apply": False,
            "present": attempt is not None,
        },
        "explicit_approval_send": False,
        "sent_written": False,
        "packages_sold": 0,
        "db": False,
        "external": False,
        "phase6": False,
        "display": _ml_desk_display(
            cases=cases,
            status="ready",
            summary=PLAIN_NOTHING_SCORED,
            helper=PLAIN_NOTHING_SCORED,
        ),
    }


def _score_one_query(
    query: str, root: Path, workspace: Path
) -> dict[str, Any]:
    path, paste, blocked = _resolve_score_target(query, root, workspace)
    if blocked:
        return {**_blocked_score_row(query=query, error=blocked), "query": echo_query(query)}
    if paste is not None:
        row = _score_package_payload(text=paste, path=None, root=root)
        row["query"] = echo_query(query)
        row["query_type"] = "paste"
        return row
    if path is None:
        return {
            **_blocked_score_row(query=query, error=PLAIN_ML_NOT_CALLABLE),
            "query": echo_query(query),
        }
    text = load_package(path)
    row = _score_package_payload(text=text, path=path, root=root)
    row["query"] = echo_query(query)
    return row


def ml_desk_score(
    *,
    query: str | None = None,
    batch: str | None = None,
    selected: list[str] | None = None,
    action: str | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    """Score now / batch via real score_package. Never invent a total."""
    desk = ml_desk(out=out)
    root = repo_root()
    workspace = builder_workspace(out)
    mode = (action or "").strip().lower()
    tokens = _split_batch_tokens(batch, selected)
    use_batch = mode == "batch" or bool(tokens) and not (query or "").strip()
    if mode == "batch" or (use_batch and not (query or "").strip()):
        if not tokens:
            error = PLAIN_ML_NO_SELECTION
            return {
                **desk,
                "kernel": "packages.strength.score_package",
                "ok": False,
                "scored": False,
                "query": None,
                "package_score": None,
                "strength": None,
                "scores": [],
                "error": error,
                "status": RUN_BLOCKED,
                "display": _ml_desk_display(
                    cases=desk["cases"],
                    status=RUN_BLOCKED,
                    summary=f"{PLAIN_BLOCKED} — {error}",
                    helper=error,
                ),
            }
        rows = [_score_one_query(token, root, workspace) for token in tokens]
        scored_rows = [row for row in rows if row.get("scored")]
        blocked_only = not scored_rows
        package_score = None
        strength = None
        if len(scored_rows) == 1:
            package_score = scored_rows[0].get("package_score")
            strength = scored_rows[0].get("strength")
        status = RUN_BLOCKED if blocked_only else RUN_DONE
        if blocked_only:
            error = rows[0].get("error") or PLAIN_ML_NO_PACKAGE
            summary = f"{PLAIN_BLOCKED} — {error}"
            helper = error
        elif package_score is not None:
            error = None
            summary = f"Package score {package_score}"
            helper = ""
        else:
            error = None
            summary = PLAIN_DONE
            helper = ""
        return {
            **desk,
            "kernel": "packages.strength.score_package",
            "ok": not blocked_only,
            "scored": bool(scored_rows),
            "query": None,
            "package_score": package_score if isinstance(package_score, int) else None,
            "strength": strength,
            "scores": rows,
            "error": error,
            "status": status,
            "display": _ml_desk_display(
                cases=desk["cases"],
                status=status,
                summary=summary,
                helper=helper or PLAIN_NOTHING_SCORED,
            ),
        }

    raw = (query or "").strip()
    if not raw:
        error = PLAIN_ML_NO_QUERY
        return {
            **desk,
            "kernel": "packages.strength.score_package",
            "ok": False,
            "scored": False,
            "query": None,
            "package_score": None,
            "strength": None,
            "scores": [],
            "error": error,
            "status": RUN_BLOCKED,
            "display": _ml_desk_display(
                cases=desk["cases"],
                status=RUN_BLOCKED,
                summary=f"{PLAIN_BLOCKED} — {error}",
                helper=error,
            ),
        }
    row = _score_one_query(raw, root, workspace)
    scored = bool(row.get("scored"))
    total = row.get("package_score")
    if scored and isinstance(total, int):
        summary = f"Package score {total}"
        helper = ""
        status = RUN_DONE
        error = None
    else:
        error = str(row.get("error") or PLAIN_ML_NOT_CALLABLE)
        summary = f"{PLAIN_BLOCKED} — {error}"
        helper = error
        status = RUN_BLOCKED
        total = None
    return {
        **desk,
        "kernel": "packages.strength.score_package",
        "ok": scored,
        "scored": scored,
        "query": echo_query(raw),
        "package_score": total if isinstance(total, int) else None,
        "strength": row.get("strength") if scored else None,
        "scores": [row],
        "error": error,
        "status": status,
        "path": row.get("path"),
        "fixture": bool(row.get("fixture")),
        "sample_only": bool(row.get("sample_only")),
        "display": _ml_desk_display(
            cases=desk["cases"],
            status=status,
            summary=summary,
            helper=helper or PLAIN_NOTHING_SCORED,
        ),
    }


def refuse_ml_train() -> dict[str, Any]:
    """Live train / promote stay gated. Not a promote. explicit approval stays locked."""
    desk = ml_desk()
    return {
        **desk,
        "ok": False,
        "train_enabled": False,
        "promote": False,
        "error": PLAIN_PROMOTE_GATED,
        "display": {
            **desk["display"],
            "promote_helper": PLAIN_PROMOTE_GATED,
            "summary": f"{PLAIN_PROMOTE_GATED}. {PLAIN_MODEL_HELD}. {PLAIN_NOT_PROMOTE}.",
        },
    }


PLAIN_ML_EXTRAS = (
    "Install requirements-ml.txt to train or score XGBoost models. "
    "Core listing, scanning, and export still run without those extras."
)
PLAIN_DETECTION_MISSING = (
    "Detection scoring is not available in this clone yet. "
    "Install requirements-ml.txt after the detection modules land."
)
PLAIN_NATIVE_MODEL = "Load a native .json or .ubj XGBoost model. Pickle files are rejected."
PLAIN_NO_LEADS = "No ranked leads yet — score synthetic rows first"
DETECTION_LEADS_JSON = ".ui_detection_leads.json"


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
        "explicit_approval_send": False,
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
    return {
        "kernel": "ui.kernel.detection_status",
        "ok": True,
        "available": engine,
        "ml_ready": ml_ready,
        "profiles": profiles,
        "leads": [],
        "count": 0,
        "error": None if ml_ready and engine else helper,
        "status": "ready" if ml_ready and engine else RUN_BLOCKED,
        "train_enabled": False,
        "promote": False,
        "db": False,
        "external": False,
        "explicit_approval_send": False,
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
    dest.write_text(json.dumps({"leads": leads}, indent=2) + "\n", encoding="utf-8")
    return dest


def _load_detection_leads(*, out: Path | None = None) -> list[dict[str, Any]]:
    dest = builder_workspace(out) / DETECTION_LEADS_JSON
    if not dest.is_file():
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
        "explicit_approval_send": False,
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
    dest.write_text(body, encoding="utf-8")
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
        "explicit_approval_send": False,
        "display": {
            "title": "Billing-code leads",
            "helper": f"Exported {len(leads)} ranked review leads as {kind.upper()}",
            "empty": PLAIN_NO_LEADS,
            "export_csv": "Export CSV",
            "export_json": "Export JSON",
            "score": "Score billing leads",
        },
    }


def _buyer_lock() -> dict[str, Any]:
    """Shared refuse bits for buyer rooms. Never a send. Never a .db."""
    return {
        "explicit_approval_send": False,
        "sent_written": False,
        "packages_sold": 0,
        "score_is_send": False,
        "db": False,
        "external": False,
        "phase6": False,
    }


_explicit_approval_OFFER_KEYS = (
    "explicit_approval",
    "explicit_approval_send_enabled",
    "unlock_send",
    "send_enabled",
)


def _explicit_approval_receipt(*, explicit_approval: bool = False, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """refuse_send-shaped receipt. Flag is recorded as ignored, never honored."""
    extras = extra or {}
    offered = bool(explicit_approval) or any(extras.get(key) is True for key in _explicit_approval_OFFER_KEYS)
    return {
        "explicit_approval": False,
        "explicit_approval_honored": False,
        "ignored_flag": offered,
    }


def _people_index_rows(root: Path) -> list[dict[str, Any]]:
    """Citeable people-map seeds / nodes only. Never invent a package."""
    snapshot = _load_people_map_snapshot(root)
    if snapshot is None:
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    scope = snapshot.get("scope") if isinstance(snapshot.get("scope"), dict) else {}
    nodes = snapshot.get("nodes") if isinstance(snapshot.get("nodes"), list) else []
    labels: dict[str, str] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id") or "").strip()
        label = str(node.get("label") or "").strip()
        if node_id.startswith("npi:"):
            npi = node_id[4:]
            if npi:
                labels[npi] = label or npi
    for npi in list(scope.get("on_call") or []) + list(scope.get("seeds") or []):
        text = str(npi or "").strip()
        if text.startswith("npi:"):
            text = text[4:]
        if not text or text in seen:
            continue
        seen.add(text)
        rows.append(
            {
                "id": text,
                "npi": text,
                "kind": "index",
                "label": labels.get(text) or text,
                "source": PEOPLE_MAP_SNAPSHOT_REL,
                "package_score": None,
                "fixture": False,
            }
        )
    return rows


def _query_haystack(row: dict[str, Any]) -> str:
    parts = [
        row.get("id"),
        row.get("npi"),
        row.get("package_id"),
        row.get("path"),
        row.get("label"),
        row.get("bin"),
        row.get("kind"),
    ]
    return " ".join(str(part) for part in parts if part).lower()


def case_search(*, query: str | None = None, out: Path | None = None) -> dict[str, Any]:
    """Find citeable packages / cases. Never invent hits or scores."""
    root = repo_root()
    workspace = builder_workspace(out)
    raw = (query or "").strip()
    if _unsafe_score_query(raw):
        cases: list[dict[str, Any]] = []
        index: list[dict[str, Any]] = []
    else:
        listed = _list_ml_cases(root, workspace)
        index = _people_index_rows(root)
        if raw:
            needle = raw.lower()
            cases = [row for row in listed if needle in _query_haystack(row)]
            index = [row for row in index if needle in _query_haystack(row)]
        else:
            cases = listed
    found = bool(cases)
    helper = "" if found else PLAIN_NO_CASES
    return {
        "kernel": "ui.kernel.case_search",
        "title": CASE_SEARCH_TITLE,
        "query": echo_query(raw or None),
        "found": found,
        "cases": cases,
        "index": index,
        "invented": False,
        "package_score": None,
        **_buyer_lock(),
        "display": {
            "title": CASE_SEARCH_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": helper,
            "cases_empty": PLAIN_NO_CASES,
            "sample": PLAIN_SAMPLE,
            "placeholder": PLAIN_QUERY_PLACEHOLDER,
            "search": PLAIN_SEARCH_CASES,
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def _watch_file(workspace: Path) -> Path:
    return workspace / WATCH_PINS_NAME


def _read_watch_pins(workspace: Path) -> list[dict[str, Any]]:
    dest = _watch_file(workspace)
    if not dest.is_file():
        return []
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return []
    rows = data.get("pins") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ident = str(row.get("id") or row.get("npi") or row.get("case_id") or "").strip()
        if not valid_pin_id(ident) or _unsafe_score_query(ident):
            continue
        out.append(
            {
                "id": ident,
                "npi": row.get("npi") if isinstance(row.get("npi"), str) else None,
                "case_id": row.get("case_id") if isinstance(row.get("case_id"), str) else None,
                "kind": "pin",
                "label": ident,
                "send": False,
                "watch_only": True,
                "source": "local",
            }
        )
    return out


def _write_watch_pins(workspace: Path, pins: list[dict[str, Any]]) -> bool:
    dest = _watch_file(workspace)
    try:
        with _state_guard(workspace):
            _atomic_write_json(dest, {"pins": pins, "send": False})
        return True
    except (OSError, ValueError):
        return False


def _watch_only_tickets(root: Path) -> list[dict[str, Any]]:
    """Cite SYN-0112/0113/0115/0125 only when the ticket file exists."""
    rows: list[dict[str, Any]] = []
    for ticket_id in WATCH_ONLY_TICKET_IDS:
        dest = root / "hunger" / "tickets" / f"{ticket_id}.json"
        if not dest.is_file():
            continue
        try:
            data = json.loads(dest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            continue
        if not isinstance(data, dict) or str(data.get("id") or "") != ticket_id:
            continue
        subject = data.get("subject") if isinstance(data.get("subject"), dict) else {}
        label = str(subject.get("id") or ticket_id)
        rows.append(
            {
                "id": ticket_id,
                "kind": "watch_only",
                "label": label,
                "npi": subject.get("id") if subject.get("kind") == "npi" else None,
                "send": False,
                "watch_only": True,
                "source": _rel(dest, root),
            }
        )
    return rows


def _on_call_watch_rows(root: Path) -> list[dict[str, Any]]:
    snapshot = _load_people_map_snapshot(root)
    if snapshot is None:
        return []
    scope = snapshot.get("scope") if isinstance(snapshot.get("scope"), dict) else {}
    labels: dict[str, str] = {}
    for node in snapshot.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id") or "")
        if node_id.startswith("npi:"):
            labels[node_id[4:]] = str(node.get("label") or node_id[4:])
    rows: list[dict[str, Any]] = []
    for npi in scope.get("on_call") or []:
        text = str(npi or "").strip()
        if text.startswith("npi:"):
            text = text[4:]
        if not text:
            continue
        rows.append(
            {
                "id": text,
                "npi": text,
                "kind": "on_call",
                "label": labels.get(text) or text,
                "send": False,
                "watch_only": True,
                "source": PEOPLE_MAP_SNAPSHOT_REL,
            }
        )
    return rows


def watch_list(*, out: Path | None = None) -> dict[str, Any]:
    """Watch list board. On-call + local pins. Never a send."""
    root = repo_root()
    workspace = builder_workspace(out)
    on_call = _on_call_watch_rows(root)
    pins = _read_watch_pins(workspace)
    tickets = _watch_only_tickets(root)
    items = on_call + tickets + pins
    found = bool(items)
    return {
        "kernel": "ui.kernel.watch_list",
        "title": WATCH_LIST_TITLE,
        "found": found,
        "items": items,
        "on_call": on_call,
        "pins": pins,
        "watch_only": tickets,
        "send": False,
        "invented": False,
        **_buyer_lock(),
        "display": {
            "title": WATCH_LIST_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": PLAIN_WATCH_CHIP if found else PLAIN_WATCH_LOCAL,
            "watch": PLAIN_WATCH_CHIP,
            "local": PLAIN_WATCH_LOCAL,
            "watch_only": PLAIN_WATCH_ONLY,
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def watch_list_pin(
    *,
    npi: str | None = None,
    case_id: str | None = None,
    action: str | None = None,
    explicit_approval: bool = False,
    extra: dict[str, Any] | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    """Pin or unpin local interest. Fail closed. Never a send.

    ``explicit_approval`` (or similar) is ignored. Receipt matches refuse_send:
    ``ignored_flag`` is true when the client offered the flag; it is never honored.
    """
    receipt = _explicit_approval_receipt(explicit_approval=explicit_approval, extra=extra)
    workspace = builder_workspace(out)
    raw = (npi or case_id or "").strip()
    mode = (action or "pin").strip().lower()
    digits_only = raw.replace(" ", "").replace("-", "")
    shape_ok = valid_pin_id(raw) or (
        bool(extract_npi(raw)) and digits_only.isdigit() and len(digits_only) == 10
    )
    if not raw or not shape_ok or _unsafe_score_query(raw) or ".." in Path(raw).parts:
        board = watch_list(out=workspace)
        return {
            **board,
            **receipt,
            "ok": False,
            "error": "Watch needs a case or provider id",
            "display": {
                **board["display"],
                "helper": "Watch needs a case or provider id",
            },
        }
    ident = raw
    digits = extract_npi(raw)
    if digits and raw.replace(" ", "").replace("-", "") == digits:
        ident = digits
    try:
        with _state_guard(workspace):
            pins = _read_watch_pins(workspace)
            if mode == "unpin":
                pins = [row for row in pins if row.get("id") != ident]
            else:
                if not any(row.get("id") == ident for row in pins):
                    pins.append(
                        {
                            "id": ident,
                            "npi": digits,
                            "case_id": None if digits == ident else ident,
                            "kind": "pin",
                            "label": ident,
                            "send": False,
                            "watch_only": True,
                            "source": "local",
                        }
                    )
            wrote = _write_watch_pins(workspace, pins)
    except OSError:
        wrote = False
    board = watch_list(out=workspace)
    if not wrote:
        return {
            **board,
            **receipt,
            "ok": False,
            "error": PLAIN_WORKSPACE_FAIL,
            "display": {**board["display"], "helper": PLAIN_WORKSPACE_FAIL},
        }
    return {**board, **receipt, "ok": True}


def _why_factors(strength: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Pillars / notes / bounces already returned by score_package. No prose invent."""
    if not isinstance(strength, dict):
        return []
    pillars = strength.get("pillars")
    if not isinstance(pillars, dict):
        return []
    factors: list[dict[str, Any]] = []
    for name, cap in PILLAR_MAX.items():
        value = pillars.get(name)
        if not isinstance(value, int):
            continue
        factors.append({"key": name, "value": value, "max": cap, "kind": "pillar"})
    notes = strength.get("notes")
    if isinstance(notes, list):
        for note in notes:
            text = str(note or "").strip()
            if text:
                factors.append({"key": "note", "value": text, "kind": "note"})
    bounces = strength.get("bounces")
    if isinstance(bounces, list):
        for code in bounces:
            text = str(code or "").strip()
            if text:
                factors.append({"key": "bounce", "value": text, "kind": "bounce"})
    return factors


def why_this_score(*, query: str | None = None, out: Path | None = None) -> dict[str, Any]:
    """Explain a Package score from real score_package only. Fail closed."""
    raw = (query or "").strip()
    empty = {
        "kernel": "packages.strength.score_package",
        "title": WHY_SCORE_TITLE,
        "ok": False,
        "scored": False,
        "query": echo_query(raw or None),
        "package_score": None,
        "strength": None,
        "factors": [],
        "invented": False,
        **_buyer_lock(),
        "display": {
            "title": WHY_SCORE_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": PLAIN_NO_EXPLANATION,
            "ghost": PLAIN_NO_EXPLANATION,
            "score_label": "Package score",
            "send_lock": PLAIN_SEND_LOCK,
        },
    }
    if not raw:
        return empty
    if _unsafe_score_query(raw):
        return {
            **empty,
            "error": PLAIN_ML_NO_PACKAGE,
            "display": {**empty["display"], "helper": PLAIN_ML_NO_PACKAGE},
        }
    root = repo_root()
    workspace = builder_workspace(out)
    row = _score_one_query(raw, root, workspace)
    scored = bool(row.get("scored"))
    total = row.get("package_score")
    strength = row.get("strength") if scored else None
    if not scored or not isinstance(total, int) or not isinstance(strength, dict):
        error = str(row.get("error") or PLAIN_NO_EXPLANATION)
        return {
            **empty,
            "error": error,
            "path": row.get("path"),
            "display": {**empty["display"], "helper": error, "ghost": error},
        }
    factors = _why_factors(strength)
    return {
        "kernel": "packages.strength.score_package",
        "title": WHY_SCORE_TITLE,
        "ok": True,
        "scored": True,
        "query": echo_query(raw),
        "package_id": row.get("package_id"),
        "package_score": total,
        "strength": strength,
        "factors": factors,
        "path": row.get("path"),
        "fixture": bool(row.get("fixture")),
        "sample_only": bool(row.get("sample_only")),
        "invented": False,
        **_buyer_lock(),
        "display": {
            "title": WHY_SCORE_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": "",
            "ghost": "",
            "line": f"Package score {total}",
            "score_label": "Package score",
            "sample": PLAIN_SAMPLE if row.get("sample_only") else "",
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def _enforcement_event(row: dict[str, Any], *, labels: dict[str, str]) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    npi = str(row.get("npi") or "").strip()
    if npi.startswith("npi:"):
        npi = npi[4:]
    person = str(row.get("person_id") or "").strip()
    action = str(row.get("action_type") or row.get("link_type") or "").strip()
    if not npi and not person and not action:
        return None
    at = row.get("at") or row.get("date") or row.get("when")
    if not isinstance(at, str) or not at.strip():
        at = None
    return {
        "enforcement_id": row.get("enforcement_id"),
        "npi": npi or None,
        "person_id": person or None,
        "label": labels.get(npi) or labels.get(person) or npi or person or action,
        "action_type": action or None,
        "link_type": row.get("link_type"),
        "at": at,
        "at_display": _human_stamp(at) if at else PLAIN_PREVIEW_EMPTY,
        "source": PEOPLE_MAP_SNAPSHOT_REL,
        "cite": row.get("cite") or PEOPLE_MAP_SNAPSHOT_REL,
    }


def enforcement_timeline(*, seed: str | None = None) -> dict[str, Any]:
    """Dated public instruments from the people-map snapshot only."""
    root = repo_root()
    raw = (seed or "").strip()
    if raw.startswith("npi:"):
        raw = raw[4:]
    undated = 0
    if _unsafe_score_query(raw) or (raw and raw.endswith((".db", ".duckdb"))):
        events: list[dict[str, Any]] = []
        present = False
    else:
        snapshot = _load_people_map_snapshot(root)
        present = snapshot is not None
        labels: dict[str, str] = {}
        if snapshot:
            for node in snapshot.get("nodes") or []:
                if not isinstance(node, dict):
                    continue
                node_id = str(node.get("id") or "")
                label = str(node.get("label") or "")
                if node_id.startswith("npi:"):
                    labels[node_id[4:]] = label or node_id[4:]
                elif node_id.startswith("person:"):
                    labels[node_id[7:]] = label or node_id[7:]
            raw_events = snapshot.get("enforcement")
        else:
            raw_events = []
        events = []
        if isinstance(raw_events, list):
            for row in raw_events:
                item = _enforcement_event(row, labels=labels)
                if item is None:
                    continue
                if not item.get("at"):
                    # A timeline only shows dated instruments. Undated rows
                    # are counted, not painted with a blank date.
                    undated += 1
                    continue
                if raw and raw not in {
                    str(item.get("npi") or ""),
                    str(item.get("person_id") or ""),
                    str(item.get("label") or ""),
                }:
                    continue
                events.append(item)
        events.sort(
            key=lambda item: (
                item.get("at") or "",
                str(item.get("enforcement_id") or ""),
            )
        )
    found = bool(events)
    helper = "" if found else (PLAIN_NO_EVENTS if present else PLAIN_GHOST)
    return {
        "kernel": "ui.kernel.enforcement_timeline",
        "title": ENFORCEMENT_TITLE,
        "seed": raw or None,
        "found": found,
        "events": events,
        "undated_hidden": undated,
        "invented": False,
        "snapshot": {
            "schema": PEOPLE_MAP_SNAPSHOT_SCHEMA,
            "path": PEOPLE_MAP_SNAPSHOT_REL,
            "present": present,
        },
        **_buyer_lock(),
        "display": {
            "title": ENFORCEMENT_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": helper,
            "ghost": helper,
            "need_snapshot": "" if present else PLAIN_NEED_SNAPSHOT,
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


_WORKSPACE_ROOMS = frozenset(
    BUYER_ROOMS + ("home", "demo", "builder", "review", "commercial", "people", "ml")
)


def _workspaces_file(workspace: Path) -> Path:
    return workspace / WORKSPACES_NAME


def _read_workspaces(workspace: Path) -> list[dict[str, Any]]:
    dest = _workspaces_file(workspace)
    if not dest.is_file():
        return []
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return []
    rows = data.get("views") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not valid_workspace_name(name) or _unsafe_score_query(name):
            continue
        if _snapshot_opens_db(row) or _snapshot_unlocks_send(row):
            continue
        if not _json_safe_blob(row, limit=VIEW_BLOB_MAX * 2):
            continue
        room = str(row.get("room") or "").strip()
        if room and room not in BUYER_ROOMS and room not in {
            "home",
            "demo",
            "builder",
            "review",
            "commercial",
            "people",
            "ml",
        }:
            room = ""
        out.append(
            {
                "name": name,
                "filters": row.get("filters") if isinstance(row.get("filters"), dict) else {},
                "selected_case": row.get("selected_case")
                if isinstance(row.get("selected_case"), str)
                else None,
                "room": room or None,
                "layout": row.get("layout") if isinstance(row.get("layout"), dict) else {},
                "at": row.get("at") if isinstance(row.get("at"), str) else None,
            }
        )
    return out


def _write_workspaces(workspace: Path, views: list[dict[str, Any]]) -> bool:
    dest = _workspaces_file(workspace)
    try:
        with _state_guard(workspace):
            _atomic_write_json(dest, {"views": views, "send": False})
        return True
    except (OSError, ValueError):
        return False


def list_workspaces(*, out: Path | None = None) -> dict[str, Any]:
    """Local / session saved views. No cloud account. Fail closed."""
    workspace = builder_workspace(out)
    views = _read_workspaces(workspace)
    found = bool(views)
    return {
        "kernel": "ui.kernel.list_workspaces",
        "title": WORKSPACES_TITLE,
        "found": found,
        "views": views,
        "cloud": False,
        "invented": False,
        **_buyer_lock(),
        "display": {
            "title": WORKSPACES_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": "" if found else PLAIN_NO_WORKSPACES,
            "ghost": PLAIN_NO_WORKSPACES,
            "save": "Save view",
            "restore": "Open view",
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def save_workspace(
    *,
    name: str | None = None,
    filters: dict[str, Any] | None = None,
    selected_case: str | None = None,
    room: str | None = None,
    layout: dict[str, Any] | None = None,
    action: str | None = None,
    explicit_approval: bool = False,
    extra: dict[str, Any] | None = None,
    out: Path | None = None,
) -> dict[str, Any]:
    """Save or drop a named local view. Refuse .db / send unlocks.

    ``explicit_approval`` (or similar) is ignored. Receipt matches refuse_send:
    ``ignored_flag`` is true when the client offered the flag; it is never honored.
    """
    receipt = _explicit_approval_receipt(explicit_approval=explicit_approval, extra=extra)
    workspace = builder_workspace(out)
    raw = (name or "").strip()
    mode = (action or "save").strip().lower()
    payload = {
        "name": raw,
        "filters": filters if isinstance(filters, dict) else {},
        "selected_case": selected_case,
        "room": room,
        "layout": layout if isinstance(layout, dict) else {},
    }
    name_ok = valid_workspace_name(raw)
    blob_ok = _json_safe_blob(payload)
    if (
        not name_ok
        or not blob_ok
        or _unsafe_score_query(raw)
        or _snapshot_opens_db(payload)
        or _snapshot_unlocks_send(payload)
    ):
        listed = list_workspaces(out=workspace)
        reason = PLAIN_WORKSPACE_FAIL
        if raw and not name_ok:
            reason = f"{PLAIN_WORKSPACE_FAIL}. {PLAIN_WORKSPACE_NAME_RULE}"
        return {
            **listed,
            **receipt,
            "ok": False,
            "invalid": True,
            "error": reason,
            "display": {**listed["display"], "helper": reason},
        }
    clean_room = room if isinstance(room, str) and room in _WORKSPACE_ROOMS else None
    clean_case = (
        selected_case
        if isinstance(selected_case, str) and len(selected_case) <= 128
        else None
    )
    try:
        with _state_guard(workspace):
            views = _read_workspaces(workspace)
            if mode == "delete":
                views = [row for row in views if row.get("name") != raw]
            else:
                row = {
                    "name": raw,
                    "filters": payload["filters"],
                    "selected_case": clean_case,
                    "room": clean_room,
                    "layout": payload["layout"],
                    "at": _utc_now(),
                }
                views = [item for item in views if item.get("name") != raw] + [row]
            wrote = _write_workspaces(workspace, views)
    except OSError:
        wrote = False
    listed = list_workspaces(out=workspace)
    if not wrote:
        return {
            **listed,
            **receipt,
            "ok": False,
            "error": PLAIN_WORKSPACE_FAIL,
            "display": {**listed["display"], "helper": PLAIN_WORKSPACE_FAIL},
        }
    return {**listed, **receipt, "ok": True}


def similar_npis(*, npi: str | None = None) -> dict[str, Any]:
    """Honest shell. Kernel has no safe similarity path on this face."""
    raw = (npi or "").strip()
    if raw.startswith("npi:"):
        raw = raw[4:]
    if _unsafe_score_query(raw):
        raw = ""
    return {
        "kernel": "ui.kernel.similar_npis",
        "title": SIMILAR_TITLE,
        "npi": echo_query(raw or None),
        "wired": False,
        "found": False,
        "neighbors": [],
        "invented": False,
        "shell": True,
        **_buyer_lock(),
        "display": {
            "title": SIMILAR_TITLE,
            "empty": PLAIN_PREVIEW_EMPTY,
            "helper": PLAIN_NOT_WIRED,
            "ghost": PLAIN_NOT_WIRED,
            "shell": "shell",
            "send_lock": PLAIN_SEND_LOCK,
        },
    }


def refuse_send(*, explicit_approval: bool = False) -> dict[str, Any]:
    """explicit approval send is DISABLED on this UI. Never flip sent/."""
    return {
        "ok": False,
        "error": (
            "Your approval to send is disabled. This app cannot mark a package sent. "
            f"{PLAIN_WATCH}. Package score of 70 or more means ready for review only. "
            f"{PLAIN_SOLD}."
        ),
        "explicit_approval": False,
        "explicit_approval_honored": False,
        "ignored_flag": bool(explicit_approval),
        "sent_written": False,
        "packages_sold": 0,
        "display": {
            "summary": f"{PLAIN_SEND_OFF}. {PLAIN_WATCH}. {PLAIN_SOLD}.",
            "send": PLAIN_SEND_OFF,
        },
    }
