"""Counsel CRM + explicit approval draft state machine. No external data. No .db. No SMTP."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from counsel.crm import (
    CounselError,
    firm_by_id,
    load_firms,
    validate_firm,
)
from counsel.labels import ALLOWED_LABELS, load_jsonl, record_label
from counsel.states import (
    AUTO_SEND,
    FORCECOMMAND_FLAG,
    STATES,
    TRIAD,
    can_transition,
    load_draft,
    transition,
)
from packages.strength import STRENGTH_FLOOR, load_package, score_package

ROOT = Path(__file__).resolve().parents[1]
COUNSEL = ROOT / "counsel"
FIXTURES = COUNSEL / "fixtures"
INBOX = COUNSEL / "inbox"
LIVE_FIRMS = COUNSEL / "firms.json"
FIRMS_FIX = FIXTURES / "firms.json"
LABELS_FIX = FIXTURES / "labels.jsonl"
EXAMPLE_JSON = INBOX / "human_review" / "draft-20260904-0000000991-v1.json"
EXAMPLE_MD = INBOX / "human_review" / "draft-20260904-0000000991-v1.md"
PASS_PKG = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000991-v1.md"
EMAIL_TPL = COUNSEL / "DRAFT_EMAIL_TEMPLATE.md"
COVER_TPL = COUNSEL / "COVER_TEMPLATE.md"
RUNBOOK = COUNSEL / "research_runbook.md"
STATES_SRC = COUNSEL / "states.py"
CRM_SRC = COUNSEL / "crm.py"
LABELS_SRC = COUNSEL / "labels.py"


def _forbidden_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {
        "sqlite3",
        "duckdb",
        "pandas",
        "numpy",
        "torch",
        "smtplib",
        "poplib",
        "imaplib",
        "httpx",
        "requests",
    }
    return forbidden.intersection(imports)


def _example() -> tuple:
    draft = load_draft(EXAMPLE_JSON)
    firms = load_firms(FIRMS_FIX)
    firm = firm_by_id(firms, draft.firm_id)
    return draft, firm


def test_auto_send_stays_false_and_forcecommand_named():
    assert AUTO_SEND is False
    assert FORCECOMMAND_FLAG == "explicit_approval"
    assert "sent" in STATES
    assert TRIAD == frozenset({"send", "fix", "decline"})
    src = STATES_SRC.read_text(encoding="utf-8")
    assert "explicit_approval" in src
    assert "explicit approval" in src
    assert "AUTO_SEND = False" in src


def test_live_crm_empty_fixtures_are_synthetic():
    live = load_firms(LIVE_FIRMS)
    assert live == []
    rows = load_firms(FIRMS_FIX)
    assert len(rows) == 3
    ids = {row["firm_id"] for row in rows}
    assert ids == {"firm-fixture-001", "firm-fixture-002", "firm-fixture-003"}
    for row in rows:
        assert row["do_not_contact"] is True
        assert row["last_contact"] is None
        assert row["status"] == "research"
        assert "FIXTURE" in (row.get("notes") or "").upper() or "fixture" in row["firm"].lower()
        for url in row["source_urls"]:
            assert "example.test" in url
            assert "mailto:" not in url


def test_firm_rejects_engagement_and_contact_flip():
    base = load_firms(FIRMS_FIX)[0]
    bad = dict(base)
    bad["do_not_contact"] = False
    with pytest.raises(CounselError, match="do_not_contact"):
        validate_firm(bad)
    retained = dict(base)
    retained["status"] = "engaged"
    with pytest.raises(CounselError, match="engagement|engaged"):
        validate_firm(retained)
    mailed = dict(base)
    mailed["last_contact"] = "2026-09-04T00:00:00Z"
    with pytest.raises(CounselError, match="last_contact"):
        validate_firm(mailed)
    spam = dict(base)
    spam["source_urls"] = ["mailto:counsel@example.test"]
    with pytest.raises(CounselError, match="mailto"):
        validate_firm(spam)


def test_example_draft_binds_floor_70_package():
    draft, firm = _example()
    assert draft.state == "human_review"
    assert draft.do_not_contact is True
    assert draft.package_id == "pkg-20260904-0000000991-v1"
    assert draft.triad.replace(" ", "") == "send|fix|decline"
    assert "DRAFT" in draft.classification
    assert firm["do_not_contact"] is True
    scored = score_package(load_package(ROOT / draft.package_path), path=draft.package_path)
    assert scored.total >= STRENGTH_FLOOR
    assert scored.eligible_for_inbox is True
    assert EXAMPLE_MD.is_file()
    body = EXAMPLE_MD.read_text(encoding="utf-8")
    assert "I am the approver" in body
    assert "send | fix | decline" in body
    assert "DRAFT ONLY" in body
    assert "not been sent" in body.lower() or "not sent" in body.lower()


def test_cannot_jump_to_sent_without_explicit_approval():
    draft, firm = _example()
    ok, reason = can_transition(
        "human_review",
        "sent",
        explicit_approval=False,
        actor="approver",
        draft=draft,
        firm=firm,
        package_eligible=True,
    )
    assert ok is False
    assert "explicit_approval" in reason
    with pytest.raises(CounselError, match="explicit_approval"):
        transition(
            "send",
            "sent",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
        )
    with pytest.raises(CounselError, match="explicit_approval"):
        transition(
            "draft",
            "sent",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )


def test_cannot_jump_to_sent_even_with_flag_from_wrong_state():
    draft, firm = _example()
    with pytest.raises(CounselError, match="cannot jump"):
        transition(
            "draft",
            "sent",
            explicit_approval=True,
            actor="approver",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )
    with pytest.raises(CounselError, match="cannot jump"):
        transition(
            "human_review",
            "sent",
            explicit_approval=True,
            actor="approver",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )


def test_clerk_cannot_write_sent_even_with_flag():
    draft, firm = _example()
    with pytest.raises(CounselError, match="approver"):
        transition(
            "send",
            "sent",
            explicit_approval=True,
            actor="clerk",
            draft=draft,
            firm=firm,
        )
    with pytest.raises(CounselError, match="approver"):
        transition(
            "human_review",
            "send",
            explicit_approval=False,
            actor="clerk",
            draft=draft,
            firm=firm,
        )


def test_approver_triad_and_explicit_approval_sent():
    draft, firm = _example()
    assert (
        transition(
            "human_review",
            "fix",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
        )
        == "fix"
    )
    assert (
        transition(
            "human_review",
            "decline",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
        )
        == "decline"
    )
    assert (
        transition(
            "human_review",
            "send",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
        )
        == "send"
    )
    assert (
        transition(
            "send",
            "sent",
            explicit_approval=True,
            actor="approver",
            draft=draft,
            firm=firm,
        )
        == "sent"
    )


def test_clerk_can_enter_inbox_from_draft_not_from_decline():
    draft, firm = _example()
    assert (
        transition(
            "draft",
            "human_review",
            explicit_approval=False,
            actor="clerk",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )
        == "human_review"
    )
    with pytest.raises(CounselError):
        transition(
            "decline",
            "human_review",
            explicit_approval=False,
            actor="clerk",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )
    assert (
        transition(
            "fix",
            "draft",
            explicit_approval=False,
            actor="clerk",
            draft=draft,
            firm=firm,
        )
        == "draft"
    )


def test_weak_package_cannot_enter_human_review():
    draft, firm = _example()
    with pytest.raises(CounselError, match="70"):
        transition(
            "draft",
            "human_review",
            explicit_approval=False,
            actor="clerk",
            draft=draft,
            firm=firm,
            package_eligible=False,
        )


def test_labels_jsonl_is_training_signal_not_outbound():
    rows = load_jsonl(LABELS_FIX)
    assert {row["label"] for row in rows} == ALLOWED_LABELS
    assert all(row["outbound"] is False for row in rows)
    assert all(row["training_signal"] is True for row in rows)
    signal = record_label(
        "fix",
        draft_id="draft-fixture-fix",
        package_id="pkg-20260904-0000000991-v1",
        firm_id="firm-fixture-002",
        at="2026-09-04T00:00:00Z",
    )
    assert signal["outbound"] is False
    assert signal["kind"] == "approver_triad"
    with pytest.raises(CounselError):
        record_label(
            "shipped",
            draft_id="x",
            package_id="pkg-20260904-0000000991-v1",
        )


def test_templates_are_approver_first_person_and_draft_only():
    email = EMAIL_TPL.read_text(encoding="utf-8")
    cover = COVER_TPL.read_text(encoding="utf-8")
    runbook = RUNBOOK.read_text(encoding="utf-8")
    for text in (email, cover):
        assert "I am the approver" in text
        assert "send | fix | decline" in text
        assert "DRAFT" in text
        assert "explicit_approval" in text
        assert "PACKAGE TEMPLATE" in text
    assert "public" in runbook.lower()
    assert "do-not-contact" in runbook.lower() or "do_not_contact" in runbook
    assert "mailto:" in runbook  # forbidden list
    assert "external data" in runbook


def test_live_sent_and_triad_dirs_have_no_drafts():
    for state in ("draft", "send", "fix", "decline", "sent"):
        extras = [
            p
            for p in (INBOX / state).iterdir()
            if p.name != "README.md" and not p.name.startswith(".")
        ]
        assert extras == [], extras


def test_source_has_no_db_or_smtp():
    assert _forbidden_imports(STATES_SRC) == set()
    assert _forbidden_imports(CRM_SRC) == set()
    assert _forbidden_imports(LABELS_SRC) == set()
    for path in (STATES_SRC, CRM_SRC, LABELS_SRC):
        text = path.read_text(encoding="utf-8")
        assert "smtplib" not in text
        assert "import sqlite3" not in text


def test_counsel_schema_keeps_do_not_contact():
    schema = json.loads((COUNSEL / "schema.json").read_text(encoding="utf-8"))
    assert schema["properties"]["do_not_contact"]["const"] is True
