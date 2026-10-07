"""Rule-based hunger-ticket priority. Offline. No external data. No .db.

Scoring rules: SCHEMA.md.
Prefers gaps that unblock package strength >= 70. Not a fraud %.

Usage (from repo root):

    python -m hunger.ranker hunger/fixtures/seed_tickets.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_DOC = "hunger/SCHEMA.md"
HYGIENE_DOC = "hunger/SCHEMA.md"

STRENGTH_FLOOR = 70

# Higher weight = pull sooner. Hygiene rank (1-based) is stamped after sort.
# Strength-unblocking types sit above label_debt / unworked_cluster.
GAP_TYPE_BASE: dict[str, int] = {
    "package_bounce": 90,
    "escalate_missing_dates": 85,
    "weak_lead": 80,
    "provenance_hole": 75,
    "missing_graph": 70,
    "stale_score": 60,
    "label_debt": 50,
    "unworked_cluster": 40,
}

STRENGTH_UNBLOCKING = frozenset(
    {
        "package_bounce",
        "escalate_missing_dates",
        "weak_lead",
        "provenance_hole",
        "missing_graph",
    }
)

GAP_TYPES = frozenset(GAP_TYPE_BASE)
RETIRED_GAP_TYPES = {
    "closure_peer_gap": "label_debt",
    "sos_state_coverage": "missing_graph",
    "leie_stale": "stale_score",
}

STATUSES = frozenset(
    {
        "open",
        "claimed",
        "done",
        "blocked",
        "pulled",
        "scored",
        "packaged",
        "closed",
    }
)
PULLABLE_STATUSES = frozenset({"open"})
CLOSED_STATUSES = frozenset({"done", "scored", "packaged", "closed"})
SUBJECT_KINDS = frozenset({"npi", "person", "state", "cluster"})

HINT_BONUS = 5
NEVER_ATTEMPTED_BONUS = 3
BLOCKED_PENALTY = 50
DONE_SCORE = 0

EXTERNAL_MARKERS = ("/path/to/external-data",)
SEND_CLAIM_RE = re.compile(
    r"\b(ready to (send|file)|already sent|sent to counsel|courtesy copy)\b",
    re.IGNORECASE,
)
BOUNCE_ID_RE = re.compile(r"\bB(?:10|[1-9])\b")
PILLAR_RE = re.compile(
    r"\b(evidence|dates|graph|no scaffold|provenance|asks|strength)\b",
    re.IGNORECASE,
)

REQUIRED_FIELDS = (
    "id",
    "gap_type",
    "subject",
    "reason",
    "status",
    "created_at",
    "updated_at",
)


class TicketError(ValueError):
    """A ticket is missing a required field or fails hygiene validation."""


def _text_blob(*parts: Any) -> str:
    chunks: list[str] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, list):
            chunks.extend(str(item) for item in part)
        else:
            chunks.append(str(part))
    return "\n".join(chunks)


def _hint_text(ticket: dict[str, Any]) -> str:
    return _text_blob(ticket.get("pull_bound"), ticket.get("evidence_hint"))


def _hint_nonempty(ticket: dict[str, Any]) -> bool:
    return bool(_hint_text(ticket).strip())


def _never_attempted(ticket: dict[str, Any]) -> bool:
    attempt = ticket.get("last_attempt")
    return attempt is None or attempt == ""


def _has_external(text: str) -> bool:
    return any(marker in text for marker in EXTERNAL_MARKERS)


def validate_ticket(ticket: dict[str, Any]) -> None:
    if not isinstance(ticket, dict):
        raise TicketError("each ticket must be a JSON object")
    missing = [name for name in REQUIRED_FIELDS if name not in ticket]
    if missing:
        raise TicketError(f"ticket missing fields: {missing}")

    gap_type = ticket["gap_type"]
    if gap_type in RETIRED_GAP_TYPES:
        raise TicketError(
            f"retired gap_type {gap_type!r}; use {RETIRED_GAP_TYPES[gap_type]!r} "
            f"({HYGIENE_DOC})"
        )
    if gap_type not in GAP_TYPES:
        raise TicketError(f"unknown gap_type {gap_type!r}; see {HYGIENE_DOC}")

    status = ticket["status"]
    if status not in STATUSES:
        raise TicketError(f"unknown status {status!r}; see {SCHEMA_DOC}")

    subject = ticket["subject"]
    if not isinstance(subject, dict):
        raise TicketError("subject must be an object {kind, id}")
    kind = subject.get("kind")
    if kind not in SUBJECT_KINDS:
        raise TicketError(
            f"unknown subject.kind {kind!r}; expected npi|person|state|cluster"
        )
    if not subject.get("id"):
        raise TicketError("subject.id is required")

    bound = _text_blob(
        ticket.get("pull_bound"),
        ticket.get("evidence_hint"),
        ticket.get("pointers"),
    )
    if _has_external(bound):
        raise TicketError("pull_bound/evidence_hint/pointers cite external data; halt (Gate 5)")

    reason = str(ticket.get("reason") or "")
    if SEND_CLAIM_RE.search(reason):
        raise TicketError("ticket treats LEAD/package as send; Gate 7")

    if gap_type == "package_bounce":
        if not BOUNCE_ID_RE.search(reason) and not PILLAR_RE.search(reason):
            raise TicketError(
                "package_bounce must carry bounce id (B1–B10) or pillar deficits "
                f"({HYGIENE_DOC})"
            )


def score_ticket(ticket: dict[str, Any]) -> int:
    """Return the approver priority weight for one ticket.

    Closed statuses dump as 0. Stored `priority_score` is ignored.
    """
    validate_ticket(ticket)
    if ticket["status"] in CLOSED_STATUSES:
        return DONE_SCORE

    score = GAP_TYPE_BASE[ticket["gap_type"]]
    if _hint_nonempty(ticket):
        score += HINT_BONUS
    if _never_attempted(ticket):
        score += NEVER_ATTEMPTED_BONUS
    if ticket["status"] == "blocked":
        score -= BLOCKED_PENALTY
    return score


def is_pullable(ticket: dict[str, Any]) -> bool:
    validate_ticket(ticket)
    return ticket["status"] in PULLABLE_STATUSES


def rank_tickets(
    tickets: list[dict[str, Any]],
    *,
    pullable_only: bool = False,
) -> list[dict[str, Any]]:
    """Return tickets with `priority_score` and hygiene `rank` stamped.

    Higher weight first; `rank` is 1-based (lower = pull first).
    Tie-break: `id` ascending. Does not mutate the input dicts.
    """
    ranked: list[dict[str, Any]] = []
    for raw in tickets:
        validate_ticket(raw)
        if pullable_only and not is_pullable(raw):
            continue
        stamped = dict(raw)
        stamped["priority_score"] = score_ticket(raw)
        ranked.append(stamped)
    ranked.sort(key=lambda t: (-t["priority_score"], t["id"]))
    for index, ticket in enumerate(ranked, start=1):
        ticket["rank"] = index
    return ranked


def load_tickets(path: Path | str) -> list[dict[str, Any]]:
    """Load a JSON list of tickets, or a directory of one-ticket JSON files."""
    target = Path(path)
    if target.is_dir():
        tickets: list[dict[str, Any]] = []
        for child in sorted(target.glob("*.json")):
            payload = json.loads(child.read_text(encoding="utf-8"))
            if isinstance(payload, list):
                tickets.extend(payload)
            else:
                tickets.append(payload)
        return tickets

    payload = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return [payload]
    raise TicketError(f"{target} must be a ticket object or a list of tickets")


def format_table(tickets: list[dict[str, Any]]) -> str:
    if not tickets:
        return (
            "Hunger list empty. Approver writes tickets from documented gaps. "
            "Scout does not query a database."
        )
    headers = ("rank", "id", "score", "gap_type", "status", "subject")
    rows = [headers]
    for ticket in tickets:
        subject = ticket["subject"]
        rows.append(
            (
                str(ticket.get("rank") or ""),
                ticket["id"],
                str(ticket["priority_score"]),
                ticket["gap_type"],
                ticket["status"],
                f"{subject['kind']}:{subject['id']}",
            )
        )
    widths = [max(len(row[col]) for row in rows) for col in range(len(headers))]
    lines = []
    for row in rows:
        lines.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)))
    return "\n".join(lines)


def _self_test() -> int:
    """Score the synthetic fixture and assert pullable order. No pytest needed."""
    if STRENGTH_FLOOR != 70:
        print(f"FAIL STRENGTH_FLOOR {STRENGTH_FLOOR} != 70", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parent
    fixture = root / "fixtures" / "seed_tickets.json"
    expected = [
        "SYN-0001",
        "SYN-0002",
        "SYN-0003",
        "SYN-0004",
        "SYN-0005",
        "SYN-0006",
        "SYN-0007",
        "SYN-0008",
    ]
    expected_scores = {
        "SYN-0001": 98,
        "SYN-0002": 93,
        "SYN-0003": 88,
        "SYN-0004": 83,
        "SYN-0005": 78,
        "SYN-0006": 68,
        "SYN-0007": 53,
        "SYN-0008": 48,
        "SYN-0009": 48,
        "SYN-0010": 90,
        "SYN-0011": 0,
    }
    tickets = load_tickets(fixture)
    present = {t["gap_type"] for t in tickets}
    if present != set(GAP_TYPES):
        print(f"FAIL fixture types {present} != {set(GAP_TYPES)}", file=sys.stderr)
        return 1
    for ticket in tickets:
        got = score_ticket(ticket)
        want = expected_scores[ticket["id"]]
        if got != want:
            print(f"FAIL {ticket['id']}: score {got} != {want}", file=sys.stderr)
            return 1
    ranked = rank_tickets(tickets, pullable_only=True)
    got_ids = [t["id"] for t in ranked]
    if got_ids != expected:
        print(f"FAIL order {got_ids} != {expected}", file=sys.stderr)
        return 1
    if ranked[0]["rank"] != 1 or ranked[-1]["rank"] != len(expected):
        print("FAIL hygiene rank not 1-based", file=sys.stderr)
        return 1
    first_ring = next(i for i, t in enumerate(ranked) if t["gap_type"] == "unworked_cluster")
    last_unblock = max(
        i for i, t in enumerate(ranked) if t["gap_type"] in STRENGTH_UNBLOCKING
    )
    if last_unblock > first_ring:
        print("FAIL strength-unblocking type ranked after unworked_cluster", file=sys.stderr)
        return 1
    print(format_table(ranked))
    print(f"self-test ok (strength floor {STRENGTH_FLOOR})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rank hunger tickets (offline; no external data; no .db)."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="hunger/fixtures/seed_tickets.json",
        help="JSON file or directory of tickets",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include non-open statuses (default: open / pullable only)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Score seed fixtures and assert documented order",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    target = Path(args.path)
    if not target.exists():
        print(format_table([]))
        print(
            f"\nNo tickets at {args.path} (path not found). The live queue "
            "hunger/tickets/ is not in this clone; the approver creates it with "
            "the first ticket. Synthetic examples: "
            "hunger/fixtures/seed_tickets.json. Do not browse .db or external data.",
            file=sys.stderr,
        )
        return 0
    try:
        tickets = load_tickets(target)
        ranked = rank_tickets(tickets, pullable_only=not args.all)
    except json.JSONDecodeError as exc:
        print(f"hunger.ranker: {args.path} is not valid JSON ({exc.msg}, line {exc.lineno})", file=sys.stderr)
        return 2
    except (TicketError, OSError, UnicodeError) as exc:
        print(f"hunger.ranker: cannot rank {args.path}: {exc}", file=sys.stderr)
        return 2
    print(format_table(ranked))
    if not ranked and not tickets:
        return 0
    if not ranked:
        print(
            "\nNo pullable (open) tickets. Approver writes the next ticket. "
            "Do not browse .db or external data.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
