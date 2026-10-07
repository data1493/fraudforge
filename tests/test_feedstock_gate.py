"""Phase 1 package builder gate — npi_feedstock / lawyer_ready / month×AO.

In-memory SQLite only. No external data. No .db files written. No lawyer contact.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from packages.feedstock_gate import (
    ACTIVITY_MONTH_PRED,
    BOUNCE_B11,
    PATH_REFERRAL,
    PATH_TIP_ONLY,
    FeedstockGateError,
    ao_from_person_entity_links,
    compute_month_ao_readiness,
    dump_probe,
    gate_from_package_text,
    main,
    override_is_named,
    probe_from_record,
    probe_npi_feedstock,
    require_referral_ready,
)


GATE_SRC = Path(__file__).resolve().parents[1] / "packages" / "feedstock_gate.py"

READY_NPI = "0000000104"
PAID_ZERO_NPI = "0000000102"
NO_AO_NPI = "0000000105"
NO_MONTHS_NPI = "0000000103"
MISSING_NPI = "0000000107"
NPPES_ONLY_NPI = "0000000101"


def _schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE people (
            person_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            name_key TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'manual',
            confidence REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL DEFAULT '2026-09-04T00:00:00Z'
        );
        CREATE TABLE person_entity_links (
            link_id INTEGER PRIMARY KEY,
            person_id INTEGER NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            role TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'manual',
            confidence REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL DEFAULT '2026-09-04T00:00:00Z'
        );
        CREATE TABLE nppes_active (
            NPI TEXT PRIMARY KEY,
            "Provider Organization Name (Legal Business Name)" TEXT
        );
        CREATE TABLE medicaid_patterns (
            NPI TEXT NOT NULL,
            HCPCS_Code TEXT NOT NULL,
            year_month TEXT NOT NULL,
            Total_Paid REAL,
            Total_Claims INTEGER,
            Total_Beneficiaries INTEGER
        );
        CREATE TABLE npi_feedstock (
            npi TEXT PRIMARY KEY,
            org_name TEXT,
            has_medicaid_months INTEGER NOT NULL DEFAULT 0,
            month_count INTEGER NOT NULL DEFAULT 0,
            medicaid_paid REAL NOT NULL DEFAULT 0,
            medicaid_claims INTEGER NOT NULL DEFAULT 0,
            medicaid_benes INTEGER NOT NULL DEFAULT 0,
            ao_name TEXT,
            ao_source TEXT,
            lawyer_ready INTEGER NOT NULL DEFAULT 0
        );
        """
    )


def _seed(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO people (person_id, full_name, name_key) VALUES (1, 'ADA AO', 'ada ao')"
    )
    conn.execute(
        """INSERT INTO person_entity_links
           (person_id, entity_type, entity_id, role, source)
           VALUES (1, 'npi', ?, 'authorized_official', 'nppes_authorized_official')""",
        (READY_NPI,),
    )
    conn.execute(
        """INSERT INTO person_entity_links
           (person_id, entity_type, entity_id, role, source)
           VALUES (1, 'npi', ?, 'authorized_official', 'nppes_authorized_official')""",
        (PAID_ZERO_NPI,),
    )
    conn.execute(
        """INSERT INTO person_entity_links
           (person_id, entity_type, entity_id, role, source)
           VALUES (1, 'npi', ?, 'authorized_official', 'nppes_authorized_official')""",
        (NO_MONTHS_NPI,),
    )
    # Slim NPPES — org name only. Must never become AO.
    conn.execute(
        'INSERT INTO nppes_active (NPI, "Provider Organization Name (Legal Business Name)") '
        "VALUES (?, 'NPPES-ONLY HOSPICE INC')",
        (NPPES_ONLY_NPI,),
    )
    conn.execute(
        'INSERT INTO nppes_active (NPI, "Provider Organization Name (Legal Business Name)") '
        "VALUES (?, 'READY LLC')",
        (READY_NPI,),
    )
    # Activity: paid + claims + benes
    conn.execute(
        """INSERT INTO medicaid_patterns
           (NPI, HCPCS_Code, year_month, Total_Paid, Total_Claims, Total_Beneficiaries)
           VALUES (?, 'T1019', '2023-01', 100, 4, 2)""",
        (READY_NPI,),
    )
    # paid=0 but claims/benes > 0 — still a month
    conn.execute(
        """INSERT INTO medicaid_patterns
           (NPI, HCPCS_Code, year_month, Total_Paid, Total_Claims, Total_Beneficiaries)
           VALUES (?, 'T1019', '2023-02', 0, 3, 1)""",
        (PAID_ZERO_NPI,),
    )
    # months, no AO
    conn.execute(
        """INSERT INTO medicaid_patterns
           (NPI, HCPCS_Code, year_month, Total_Paid, Total_Claims, Total_Beneficiaries)
           VALUES (?, '0659', '2022-06', 50, 1, 1)""",
        (NO_AO_NPI,),
    )
    conn.executemany(
        """INSERT INTO npi_feedstock (
            npi, has_medicaid_months, month_count, medicaid_paid,
            medicaid_claims, medicaid_benes, ao_name, ao_source, lawyer_ready
        ) VALUES (?,?,?,?,?,?,?,?,?)""",
        [
            (READY_NPI, 1, 1, 100, 4, 2, "ADA AO", "nppes_authorized_official", 1),
            (PAID_ZERO_NPI, 1, 1, 0, 3, 1, "ADA AO", "nppes_authorized_official", 1),
            (NO_AO_NPI, 1, 1, 50, 1, 1, None, None, 0),
            (NO_MONTHS_NPI, 0, 0, 0, 0, 0, "ADA AO", "nppes_authorized_official", 0),
            (NPPES_ONLY_NPI, 0, 0, 0, 0, 0, None, None, 0),
        ],
    )
    conn.commit()


@pytest.fixture
def conn() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    _schema(c)
    _seed(c)
    yield c
    c.close()


def test_lawyer_ready_opens_referral(conn: sqlite3.Connection) -> None:
    probe = probe_npi_feedstock(conn, READY_NPI)
    assert probe.row_found is True
    assert probe.lawyer_ready is True
    assert probe.month_ao_ready is True
    assert probe.path == PATH_REFERRAL
    assert probe.bounce is None
    require_referral_ready(probe)


def test_paid_zero_with_claims_benes_is_activity(conn: sqlite3.Connection) -> None:
    live = compute_month_ao_readiness(conn, PAID_ZERO_NPI)
    assert live.has_months is True
    assert live.medicaid_paid == 0
    assert live.medicaid_claims == 3
    assert live.medicaid_benes == 1
    assert live.month_ao_ready is True
    probe = probe_npi_feedstock(conn, PAID_ZERO_NPI)
    assert probe.path == PATH_REFERRAL
    assert "SUM(Total_Paid)" not in ACTIVITY_MONTH_PRED
    assert "Total_Claims" in ACTIVITY_MONTH_PRED
    assert "Total_Beneficiaries" in ACTIVITY_MONTH_PRED


def test_not_lawyer_ready_is_tip_only(conn: sqlite3.Connection) -> None:
    probe = probe_npi_feedstock(conn, NO_AO_NPI)
    assert probe.lawyer_ready is False
    assert probe.month_ao_ready is False
    assert probe.path == PATH_TIP_ONLY
    assert probe.bounce == BOUNCE_B11
    with pytest.raises(FeedstockGateError, match="B11"):
        require_referral_ready(probe)


def test_ao_without_months_is_tip_only(conn: sqlite3.Connection) -> None:
    probe = probe_npi_feedstock(conn, NO_MONTHS_NPI)
    assert probe.ao_name == "ADA AO"
    assert probe.has_medicaid_months is False
    assert probe.path == PATH_TIP_ONLY


def test_missing_row_is_tip_only(conn: sqlite3.Connection) -> None:
    probe = probe_npi_feedstock(conn, MISSING_NPI)
    assert probe.row_found is False
    assert probe.lawyer_ready is False
    assert probe.path == PATH_TIP_ONLY
    assert probe.bounce == BOUNCE_B11


def test_explicit_override_named_allows_referral(conn: sqlite3.Connection) -> None:
    probe = probe_npi_feedstock(
        conn, NO_AO_NPI, explicit_override=True, named_by="approver"
    )
    assert probe.path == PATH_REFERRAL
    assert probe.bounce is None
    require_referral_ready(probe)


def test_override_flag_without_approver_name_stays_tip_only(
    conn: sqlite3.Connection,
) -> None:
    probe = probe_npi_feedstock(
        conn, NO_AO_NPI, explicit_override=True, named_by="clerk"
    )
    assert probe.path == PATH_TIP_ONLY
    assert override_is_named("clerk", True) is False
    assert override_is_named("approver", True) is True


def test_ao_never_from_nppes_active(conn: sqlite3.Connection) -> None:
    name, source = ao_from_person_entity_links(conn, NPPES_ONLY_NPI)
    assert name is None
    live = compute_month_ao_readiness(conn, NPPES_ONLY_NPI)
    assert live.has_ao is False
    assert live.ao_from == "person_entity_links"
    probe = probe_npi_feedstock(conn, NPPES_ONLY_NPI)
    assert probe.path == PATH_TIP_ONLY
    src = GATE_SRC.read_text(encoding="utf-8")
    assert "FROM nppes_active" not in src
    assert "authorized_official" in src
    assert "person_entity_links" in src


def test_live_verify_fail_closed_if_feedstock_stale(
    conn: sqlite3.Connection,
) -> None:
    conn.execute(
        "UPDATE npi_feedstock SET lawyer_ready=1, ao_name='STALE' WHERE npi=?",
        (NO_AO_NPI,),
    )
    conn.commit()
    probe = probe_npi_feedstock(conn, NO_AO_NPI)
    assert probe.lawyer_ready is False
    assert probe.path == PATH_TIP_ONLY
    assert any("live month×AO failed" in n for n in probe.notes)


def test_gate_from_package_text_ready_and_override() -> None:
    ready = gate_from_package_text(
        "DRAFT — APPROVER REVIEW\nlawyer_ready=1\nAO from person_entity_links\n"
    )
    assert ready.path == PATH_REFERRAL
    missing = gate_from_package_text("DRAFT — APPROVER REVIEW\nno feedstock cite\n")
    assert missing.path == PATH_TIP_ONLY
    assert missing.bounce == BOUNCE_B11
    over = gate_from_package_text(
        "Cover: approver named override for NPI 0000000105. Still not a send.\n"
    )
    assert over.path == PATH_REFERRAL
    forbidden = gate_from_package_text(
        "lawyer_ready=1 but AO from nppes_active authorized official\n"
    )
    assert forbidden.path == PATH_TIP_ONLY


def test_citeable_json_record_and_cli(tmp_path: Path) -> None:
    record = {
        "npi": READY_NPI,
        "lawyer_ready": 1,
        "has_medicaid_months": 1,
        "month_count": 1,
        "medicaid_claims": 4,
        "medicaid_benes": 2,
        "ao_name": "ADA AO",
        "ao_source": "nppes_authorized_official",
    }
    probe = probe_from_record(record)
    assert probe.path == PATH_REFERRAL
    path = tmp_path / "probe.json"
    path.write_text(dump_probe(probe))
    assert main(["--from-json", str(path), "--require-referral"]) == 0
    tip = tmp_path / "tip.json"
    tip.write_text(
        dump_probe(probe_from_record({"npi": NO_AO_NPI, "lawyer_ready": 0}))
    )
    assert main(["--from-json", str(tip), "--require-referral"]) == 2
    pkg = tmp_path / "draft.md"
    pkg.write_text("no cite\n")
    assert main(["--from-package", str(pkg), "--require-referral"]) == 2
    # No external data default when db omitted.
    assert main(["--npi", READY_NPI]) == 2
