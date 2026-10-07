"""Hunger ranker — fixture ordering + approver hygiene. No external data. No .db."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from hunger.ranker import (
    GAP_TYPE_BASE,
    STRENGTH_FLOOR,
    STRENGTH_UNBLOCKING,
    TicketError,
    format_table,
    load_tickets,
    rank_tickets,
    score_ticket,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "hunger" / "fixtures" / "seed_tickets.json"
HYGIENE = ROOT / "docs" / "hunger" / "HUNGER_HYGIENE.md"
RANKER_SRC = ROOT / "hunger" / "ranker.py"

PULLABLE_ORDER = [
    "SYN-0001",
    "SYN-0002",
    "SYN-0003",
    "SYN-0004",
    "SYN-0005",
    "SYN-0006",
    "SYN-0007",
    "SYN-0008",
]

EXPECTED_SCORES = {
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

STEWARD_TYPES = {
    "escalate_missing_dates",
    "package_bounce",
    "weak_lead",
    "missing_graph",
    "provenance_hole",
    "label_debt",
    "stale_score",
    "unworked_cluster",
}


def _base_ticket(**overrides):
    ticket = {
        "id": "SYN-9999",
        "gap_type": "weak_lead",
        "subject": {"kind": "npi", "id": "0000000999"},
        "reason": "FIXTURE hygiene unit",
        "status": "open",
        "created_at": "2026-09-04T00:00:00Z",
        "updated_at": "2026-09-04T00:00:00Z",
        "pull_bound": "fixture package section order",
    }
    ticket.update(overrides)
    return ticket




def test_strength_floor_is_70():
    assert STRENGTH_FLOOR == 70


def test_gap_types_match_steward_hygiene():
    assert set(GAP_TYPE_BASE) == STEWARD_TYPES


def test_load_fixture_has_all_gap_types():
    tickets = load_tickets(FIXTURE)
    assert {t["gap_type"] for t in tickets} == STEWARD_TYPES


def test_score_matches_documented_rules():
    tickets = {t["id"]: t for t in load_tickets(FIXTURE)}
    for ticket_id, expected in EXPECTED_SCORES.items():
        assert score_ticket(tickets[ticket_id]) == expected


def test_pullable_order_prefers_strength_unblocking():
    ranked = rank_tickets(load_tickets(FIXTURE), pullable_only=True)
    assert [t["id"] for t in ranked] == PULLABLE_ORDER
    assert [t["rank"] for t in ranked] == list(range(1, len(PULLABLE_ORDER) + 1))
    first_ring = next(
        i for i, t in enumerate(ranked) if t["gap_type"] == "unworked_cluster"
    )
    last_unblock = max(
        i for i, t in enumerate(ranked) if t["gap_type"] in STRENGTH_UNBLOCKING
    )
    assert last_unblock < first_ring


def test_claimed_blocked_done_are_not_pullable():
    ranked = rank_tickets(load_tickets(FIXTURE), pullable_only=True)
    ids = {t["id"] for t in ranked}
    assert "SYN-0009" not in ids
    assert "SYN-0010" not in ids
    assert "SYN-0011" not in ids


def test_all_status_order():
    ranked = rank_tickets(load_tickets(FIXTURE), pullable_only=False)
    assert [t["id"] for t in ranked] == [
        "SYN-0001",
        "SYN-0002",
        "SYN-0010",
        "SYN-0003",
        "SYN-0004",
        "SYN-0005",
        "SYN-0006",
        "SYN-0007",
        "SYN-0008",
        "SYN-0009",
        "SYN-0011",
    ]


def test_unknown_gap_type_raises():
    with pytest.raises(TicketError, match="unknown gap_type"):
        score_ticket(_base_ticket(gap_type="invented_metric"))


def test_retired_gap_type_raises():
    with pytest.raises(TicketError, match="retired gap_type"):
        score_ticket(_base_ticket(gap_type="closure_peer_gap"))


def test_external_pull_bound_raises():
    with pytest.raises(TicketError, match="external data"):
        score_ticket(
            _base_ticket(
                pull_bound="/path/to/external-data/sos/"
            )
        )


def test_package_bounce_requires_bounce_id_or_pillar():
    with pytest.raises(TicketError, match="package_bounce"):
        score_ticket(
            _base_ticket(
                gap_type="package_bounce",
                reason="FIXTURE ONLY. package builder bounced something.",
            )
        )
    assert score_ticket(
        _base_ticket(
            gap_type="package_bounce",
            reason="FIXTURE ONLY. Bounce B1 — strength below floor 70.",
        )
    ) == GAP_TYPE_BASE["package_bounce"] + 5 + 3


def test_lead_as_send_raises():
    with pytest.raises(TicketError, match="send"):
        score_ticket(_base_ticket(reason="LEAD so already sent to counsel"))


def test_empty_queue_message():
    message = format_table([])
    assert "Approver writes tickets" in message
    assert "database" in message.lower()


def test_ranker_source_has_no_db_or_external_defaults():
    tree = ast.parse(RANKER_SRC.read_text(encoding="utf-8"))
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {"sqlite3", "duckdb", "pandas", "numpy"}
    assert forbidden.isdisjoint(imports)


