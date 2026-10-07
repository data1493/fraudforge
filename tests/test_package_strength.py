"""Package builder — Strength v1 + bounce rules. No external data. No .db. No torch."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from hunger.ranker import STRENGTH_UNBLOCKING, validate_ticket
from packages.strength import (
    PILLAR_MAX,
    STRENGTH_FLOOR,
    PackageError,
    advance,
    bounce_to_hunger,
    can_advance,
    find_scaffold,
    load_package,
    score_package,
)

ROOT = Path(__file__).resolve().parents[1]
PASS_FIX = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000991-v1.md"
FAIL_FIX = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000992-v1.md"
REBUILD = ROOT / "packages" / "demo" / "pkg-20260906-0000000881-v1.md"
TEMPLATE = ROOT / "packages" / "TEMPLATE.md"
STRENGTH_SRC = ROOT / "packages" / "strength.py"
INBOX = ROOT / "packages" / "inbox"

REQUIRED_HEADINGS = (
    "1. Cover",
    "2. One-paragraph theory",
    "3. Subject roster",
    "4. Dated billing exhibit",
    "5. Graph / control",
    "6. Public-record / enforcement audit",
    "7. Provenance banner",
    "8. Asks",
    "9. What we are not claiming",
    "10. Appendix",
)


def _inline(**sections: str) -> str:
    """Minimal package-shaped markdown for bounce-rule units."""
    cover = sections.pop(
        "cover",
        "DRAFT — APPROVER REVIEW\n"
        "pkg-20260904-0000000999-v1\n"
        "Date 2026-09-04\n"
        "Triad send | fix | decline\n"
        "lawyer_ready=1\n"
        "| Evidence | Dates |\n",
    )
    defaults = {
        "theory": "One cold paragraph naming a package builder shape.",
        "roster": "NPI 0000000999 Fixture Only LLC. Inventory escalate.",
        "exhibit": (
            "Window 2020-01 to 2020-02. Last-paid 2020-02. "
            "0659 1 claim $100 Medi-Cal. Source packages/fixtures/README.md."
        ),
        "graph": (
            "Proven: singleton NPI 0000000999. Inferred: none. "
            "Search log 2026-09-04. This graph does not prove intent."
        ),
        "enforcement": "LEIE none found 2026-09-04.",
        "provenance": (
            "Fixture data only. external data is not attached. "
            "SHAP internals are not attached. Medi-Cal tag on the $100 cell."
        ),
        "asks": "1. Confirm whether a public LEIE caption exists for 0000000999.",
        "not_claiming": (
            "No revenue, no book of business, no first sale. "
            "No beneficiary names. LEAD / ML is not a legal finding."
        ),
        "appendix": (
            "pipeline (rule-based) fixture. sML fixture. "
            "GIP tier FIXTURE-TIER-1. Fixture model label."
        ),
    }
    defaults.update(sections)
    return "\n\n".join(
        [
            "## 1. Cover\n" + cover,
            "## 2. One-paragraph theory\n" + defaults["theory"],
            "## 3. Subject roster\n" + defaults["roster"],
            "## 4. Dated billing exhibit\n" + defaults["exhibit"],
            "## 5. Graph / control\n" + defaults["graph"],
            "## 6. Public-record / enforcement audit\n" + defaults["enforcement"],
            "## 7. Provenance banner\n" + defaults["provenance"],
            "## 8. Asks\n" + defaults["asks"],
            "## 9. What we are not claiming\n" + defaults["not_claiming"],
            "## 10. Appendix\n" + defaults["appendix"],
        ]
    )


def test_strength_floor_is_70():
    assert STRENGTH_FLOOR == 70
    assert sum(PILLAR_MAX.values()) == 100


def test_template_has_required_sections_in_order():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "PACKAGE TEMPLATE" in text
    positions = [text.index(heading) for heading in REQUIRED_HEADINGS]
    assert positions == sorted(positions)
    result = score_package(text, path=str(TEMPLATE))
    assert result.eligible_for_inbox is False


def test_benchmark_class_rebuild_scores_at_or_above_floor():
    result = score_package(load_package(REBUILD), path=str(REBUILD))
    assert result.package_id == "pkg-20260906-0000000881-v1"
    assert result.total >= STRENGTH_FLOOR
    assert result.pillars["no_scaffold"] == 20
    assert result.eligible_for_inbox is True
    assert result.bounces == []


def test_pass_fixture_scores_at_or_above_floor():
    result = score_package(load_package(PASS_FIX), path=str(PASS_FIX))
    assert result.package_id == "pkg-20260904-0000000991-v1"
    assert result.total >= STRENGTH_FLOOR
    assert result.pillars["no_scaffold"] == 20
    assert result.eligible_for_inbox is True
    assert result.bounces == []
    assert result.clerk_triad_present is True
    assert result.recommended_action == "hold"


def test_fail_fixture_scaffold_bounces():
    result = score_package(load_package(FAIL_FIX), path=str(FAIL_FIX))
    assert result.package_id == "pkg-20260904-0000000992-v1"
    assert result.total < STRENGTH_FLOOR
    assert result.pillars["no_scaffold"] == 0
    assert "B3" in result.bounces
    assert result.eligible_for_inbox is False
    hits = find_scaffold(load_package(FAIL_FIX))
    assert "XX.X%" in hits
    assert "{{" in hits


def test_bounce_to_hunger_is_valid_package_bounce():
    failed = score_package(load_package(FAIL_FIX), path=str(FAIL_FIX))
    ticket = bounce_to_hunger(
        failed,
        ticket_id="SYN-0092",
        subject={"kind": "npi", "id": "0000000992"},
        package_path="packages/fixtures/pkg-20260904-0000000992-v1.md",
        created_at="2026-09-04T00:00:00Z",
    )
    validate_ticket(ticket)
    assert ticket["gap_type"] == "package_bounce"
    assert "B3" in ticket["reason"]
    assert "package_bounce" in STRENGTH_UNBLOCKING


def test_scaffold_cannot_enter_human_review():
    failed = score_package(load_package(FAIL_FIX))
    ok, reason = can_advance(
        "draft_package", "human_review", failed, actor="clerk"
    )
    assert ok is False
    assert "bounce" in reason or "scaffold" in reason or "floor" in reason
    with pytest.raises(PackageError):
        advance("draft_package", "human_review", failed, actor="clerk")


def test_pass_can_enter_human_review_but_builder_cannot_send():
    passed = score_package(load_package(PASS_FIX))
    assert advance("draft_package", "human_review", passed, actor="clerk") == (
        "human_review"
    )
    with pytest.raises(PackageError, match="approver"):
        advance("human_review", "sent", passed, actor="clerk")
    with pytest.raises(PackageError, match="approver"):
        advance("human_review", "approved_hold", passed, actor="clerk")
    assert advance("human_review", "sent", passed, actor="approver") == "sent"


def test_b4_untagged_dollar_zeroes_provenance():
    text = _inline(
        exhibit="Window 2020-01 to 2020-02. Paid $50000 with no program tag. 2 claims.",
        provenance="external data is not attached. SHAP internals are not attached.",
    )
    result = score_package(text)
    assert result.pillars["provenance"] == 0
    assert "B4" in result.bounces
    assert result.eligible_for_inbox is False


def test_b5_hospice_one_signal():
    text = _inline(
        exhibit=(
            "Window 2020-01 to 2020-02. Hospice 0659 1 claim $100 Medi-Cal. "
            "Source packages/fixtures/README.md. sML named. Dual-signal incomplete."
        ),
        appendix="pipeline (rule-based) fixture. sML fixture. Watchlist band omitted.",
    )
    result = score_package(text)
    assert "B5" in result.bounces


def test_b5_cms_late_and_gip_percent_with_ml_is_not_false_positive():
    """package builder 042e9aea: rebuild citing v28-hospice + CMS late + GIP % is dual-signal."""
    text = _inline(
        exhibit=(
            "Window 2020-01 to 2020-02. Hospice 0659 1 claim $100 Medi-Cal. "
            "Source packages/fixtures/README.md. 86% GIP. "
            "CMS late live discharge 71.1% (CMS quality)."
        ),
        appendix="v28-hospice sML fixture. No watchlist-tier token on purpose.",
    )
    result = score_package(text)
    assert "B5" not in result.bounces


def test_b5_gip_quality_family_without_ml_still_bounces():
    text = _inline(
        exhibit=(
            "Window 2020-01 to 2020-02. Hospice 0659 1 claim $100 Medi-Cal. "
            "Source packages/fixtures/README.md. 86% GIP. CMS late live discharge."
        ),
        appendix="No live-engine block. Fixture model label only.",
    )
    result = score_package(text)
    assert "B5" in result.bounces


def test_missing_cover_strength_table_is_b2():
    """package builder 042e9aea: Cover Strength table absence is B2, not a note-only miss."""
    text = _inline(
        cover=(
            "DRAFT — APPROVER REVIEW\n"
            "pkg-20260904-0000000999-v1\n"
            "Date 2026-09-04\n"
            "Triad send | fix | decline\n"
        )
    )
    result = score_package(text)
    assert "B2" in result.bounces
    assert "cover_strength_table" in result.missing_sections
    assert result.eligible_for_inbox is False
    assert any("Strength table missing" in note for note in result.notes)


def test_b6_external_path_declines():
    text = _inline(
        provenance=(
            "Fixture data only. "
            "Pulled from /path/to/external-data/x. "
            "external data is not attached. SHAP internals are not attached. Medi-Cal."
        )
    )
    result = score_package(text)
    assert "B6" in result.bounces
    assert result.recommended_action == "decline"


def test_b7_contact_shaped_ask():
    text = _inline(asks="1. Please call the defendant and email counsel.")
    result = score_package(text)
    assert "B7" in result.bounces
    assert result.pillars["asks"] == 0


def test_b9_lead_treated_as_sent():
    text = _inline()
    text = text.replace(
        "DRAFT — APPROVER REVIEW",
        "DRAFT — APPROVER REVIEW\nThis LEAD file was already sent to counsel.\n",
    )
    result = score_package(text)
    assert "B9" in result.bounces


def test_b10_commercial_claim_declines():
    text = _inline(theory="We sold a package. Our users love the ARR.")
    result = score_package(text)
    assert "B10" in result.bounces
    assert result.recommended_action == "decline"


def test_section_nine_does_not_trigger_b10():
    result = score_package(load_package(PASS_FIX))
    assert "B10" not in result.bounces


def test_b11_missing_feedstock_cite_is_tip_only():
    text = _inline(cover="DRAFT — APPROVER REVIEW\npkg-20260904-0000000999-v1\n"
                    "Date 2026-09-04\nTriad send | fix | decline\n| Evidence | Dates |\n")
    result = score_package(text)
    assert "B11" in result.bounces
    assert result.eligible_for_inbox is False


def test_pass_fixture_cites_lawyer_ready():
    result = score_package(load_package(PASS_FIX), path=str(PASS_FIX))
    assert "B11" not in result.bounces
    assert result.eligible_for_inbox is True


def test_live_inbox_has_no_package_markdown():
    for state in (
        "collecting",
        "draft_package",
        "human_review",
        "approved_hold",
        "sent",
    ):
        md = list((INBOX / state).glob("*.md"))
        extras = [p for p in md if p.name != "README.md"]
        assert extras == [], extras


def test_strength_source_has_no_db_or_external_defaults():
    tree = ast.parse(STRENGTH_SRC.read_text(encoding="utf-8"))
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {"sqlite3", "duckdb", "pandas", "numpy", "torch"}
    assert forbidden.isdisjoint(imports)


