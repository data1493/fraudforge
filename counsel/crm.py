"""Counsel CRM rows. Offline. No SMTP. No external data. No .db.

Load and validate firm JSON. do_not_contact stays true. last_contact stays
empty. Status never implies a retainer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_DOC = "counsel/SCHEMA.md"
GATES_DOC = "counsel/SCHEMA.md"

REQUIRED_FIELDS = (
    "firm_id",
    "firm",
    "lawyers",
    "specialty",
    "venue",
    "prior_fwa_work",
    "source_urls",
    "last_contact",
    "status",
    "do_not_contact",
)

FIRM_STATUSES = frozenset({"research", "hold", "closed"})
FORBIDDEN_STATUSES = frozenset(
    {"engaged", "retained", "contacted", "sent", "ready", "in_market"}
)
EXTERNAL_MARKERS = ("/path/to/external-data",)
MAILTO_RE_NEEDLE = "mailto:"
ENGAGEMENT_NEEDLES = (
    "we retained",
    "under retainer",
    "our counsel",
    "engagement letter",
    "they agreed to take",
    "already contacted",
)


class CounselError(ValueError):
    """CRM row or draft fails a counsel rule."""


def _has_external(text: str) -> bool:
    return any(marker in text for marker in EXTERNAL_MARKERS)


def _blob(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=True)


def validate_firm(row: dict[str, Any]) -> dict[str, Any]:
    """Return the row if it is a legal CRM fixture/live object."""
    if not isinstance(row, dict):
        raise CounselError("firm row must be an object")
    missing = [name for name in REQUIRED_FIELDS if name not in row]
    if missing:
        raise CounselError(f"firm missing {missing}; see {SCHEMA_DOC}")

    firm_id = str(row["firm_id"]).strip()
    if not firm_id.startswith("firm-"):
        raise CounselError("firm_id must start with firm-")

    lawyers = row["lawyers"]
    if not isinstance(lawyers, list) or not lawyers:
        raise CounselError("lawyers must be a non-empty array")
    for person in lawyers:
        if not isinstance(person, dict) or not str(person.get("name", "")).strip():
            raise CounselError("each lawyer needs a name")
        if person.get("email") or person.get("phone"):
            raise CounselError("no personal email/phone on CRM rows (public URL only)")

    urls = row["source_urls"]
    if not isinstance(urls, list) or not urls:
        raise CounselError("source_urls must be a non-empty array")
    for url in urls:
        text = str(url)
        if _has_external(text):
            raise CounselError("source_urls cites external data; halt (Gate 5)")
        if MAILTO_RE_NEEDLE in text.lower():
            raise CounselError("source_urls must not harvest mailto: (not a spam list)")
        if not (text.startswith("https://") or text.startswith("http://")):
            raise CounselError("source_urls must be http(s) public pages")

    status = str(row["status"]).strip()
    if status in FORBIDDEN_STATUSES:
        raise CounselError(
            f"status {status!r} implies engagement/contact; forbidden ({SCHEMA_DOC})"
        )
    if status not in FIRM_STATUSES:
        raise CounselError(f"status must be one of {sorted(FIRM_STATUSES)}")

    if row["do_not_contact"] is not True:
        raise CounselError(
            "do_not_contact must be true; LEAD / ready does not flip it "
            f"({GATES_DOC} §2)"
        )

    if row["last_contact"] not in (None, ""):
        raise CounselError(
            "last_contact must stay null until approver records a send in the changelog"
        )

    blob = _blob(row).lower()
    if _has_external(blob):
        raise CounselError("firm row cites external data; halt (Gate 5)")
    for needle in ENGAGEMENT_NEEDLES:
        if needle in blob:
            raise CounselError(f"CRM has no implied engagement ({needle!r})")

    return row


def load_firms(path: Path | str) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, dict) and "firms" in payload:
        rows = payload["firms"]
    elif isinstance(payload, list):
        rows = payload
    else:
        raise CounselError(f"{path} must be {{firms: [...]}} or an array")
    if not isinstance(rows, list):
        raise CounselError(f"{path} firms must be an array")
    return [validate_firm(row) for row in rows]


def firm_by_id(rows: list[dict[str, Any]], firm_id: str) -> dict[str, Any]:
    for row in rows:
        if row["firm_id"] == firm_id:
            return row
    raise CounselError(f"unknown firm_id {firm_id!r}")
