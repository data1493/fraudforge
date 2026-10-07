"""approver triad → training-signal JSONL. Offline. Never outbound.

send | fix | decline are labels. They do not transmit. outbound is always false.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from counsel.crm import CounselError

ALLOWED_LABELS = frozenset({"send", "fix", "decline"})


def record_label(
    label: str,
    *,
    draft_id: str,
    package_id: str,
    firm_id: str | None = None,
    actor: str = "approver",
    at: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Build one training-signal object. Does not send mail."""
    cleaned = str(label).strip().lower()
    if cleaned not in ALLOWED_LABELS:
        raise CounselError(
            f"label must be send | fix | decline (got {label!r}); no fourth label"
        )
    if str(actor).strip().lower() != "approver":
        raise CounselError("training signals are approver triad labels only")
    stamp = at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = {
        "kind": "approver_triad",
        "label": cleaned,
        "draft_id": draft_id,
        "package_id": package_id,
        "firm_id": firm_id,
        "actor": "approver",
        "at": stamp,
        "outbound": False,
        "training_signal": True,
        "note": note
        or "label only — not a send. sent still requires explicit_approval=true.",
    }
    return row


def load_jsonl(path: Path | str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    text = Path(path).read_text(encoding="utf-8")
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise CounselError(f"{path}:{line_no} is not JSON") from exc
        if not isinstance(row, dict):
            raise CounselError(f"{path}:{line_no} must be an object")
        if row.get("outbound") is not False:
            raise CounselError(f"{path}:{line_no} outbound must be false")
        if row.get("label") not in ALLOWED_LABELS:
            raise CounselError(f"{path}:{line_no} label must be send | fix | decline")
        rows.append(row)
    return rows


def format_jsonl(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(row, ensure_ascii=True) + "\n" for row in rows)
