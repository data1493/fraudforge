"""Phase 3 — one-command package builder loop. No external data. No .db. No send."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from hunger.ranker import validate_ticket
from packages.feedstock_gate import BOUNCE_B11
from packages.package_builder import (
    BLOCKED_NPIS,
    DEFAULT_BOUNCE_JSON,
    DEFAULT_READY_JSON,
    DEFAULT_DRAFT,
    DEFAULT_TICKET_DIR,
    STRENGTH_FLOOR,
    BuilderError,
    main,
    run_loop,
)
from packages.strength import load_package, score_package

ROOT = Path(__file__).resolve().parents[1]
READY_JSON = ROOT / DEFAULT_READY_JSON
BOUNCE_JSON = ROOT / DEFAULT_BOUNCE_JSON
REBUILD = ROOT / DEFAULT_DRAFT
FAIL_FIX = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000992-v1.md"
TICKET = ROOT / DEFAULT_TICKET_DIR / "SYN-0881.json"
BUILDER_SRC = ROOT / "packages" / "package_builder.py"
LIVE_REVIEW = ROOT / "packages" / "inbox" / "human_review"
LIVE_SENT = ROOT / "packages" / "inbox" / "sent"
LIVE_HUNGER = ROOT / "hunger" / "tickets"
EXTERNAL_PREFIX = "/path/to/external-data/"


def _landed_file(out: Path, result) -> Path:
    dest = out / "human_review" / f"{result.package_id}.md"
    if dest.is_file():
        return dest
    if result.landed_path:
        alt = Path(result.landed_path)
        if alt.is_file():
            return alt
    matches = list((out / "human_review").glob("pkg-*.md"))
    assert matches, result
    return matches[0]


def test_default_command_lands_benchmark_class_draft(tmp_path: Path):
    out = tmp_path / "builder_out"
    result = run_loop(out=out, root=ROOT)
    assert result.outcome == "landed"
    assert result.eligible_for_inbox is True
    assert result.strength_total is not None
    assert result.strength_total >= STRENGTH_FLOOR
    assert result.package_id == "pkg-20260906-0000000881-v1"
    assert result.npi == "0000000881"
    assert result.sent_written is False
    dest = _landed_file(out, result)
    text = dest.read_text(encoding="utf-8")
    scored = score_package(text, path=str(dest))
    assert scored.eligible_for_inbox is True
    assert scored.total >= STRENGTH_FLOOR
    assert "Sunday, September 6, 2026" in text
    assert "List of Excluded Individuals/Entities (LEIE)" in text
    assert text.lower().count("list of excluded individuals/entities") == 1
    assert "RICO" not in text
    body = text.split("## 2. One-paragraph theory", 1)[1]
    body = body.split("## 7. Provenance banner", 1)[0]
    for banned in ("LEAD", "Gate 7", "Gate 2", "the package builder"):
        assert banned not in body, banned
    assert not (out / "sent").exists() or not any((out / "sent").iterdir())


def test_bounce_json_writes_b11_ticket_not_inbox(tmp_path: Path):
    out = tmp_path / "builder_out"
    result = run_loop(from_json=BOUNCE_JSON, out=out, root=ROOT)
    assert result.outcome == "bounced"
    assert BOUNCE_B11 in result.bounce_ids
    assert result.landed_path is None
    assert result.eligible_for_inbox is False
    ticket_path = out / "hunger" / f"{result.bounce_ticket_id}.json"
    assert ticket_path.is_file()
    ticket = json.loads(ticket_path.read_text(encoding="utf-8"))
    validate_ticket(ticket)
    assert ticket["gap_type"] == "package_bounce"
    assert "B11" in ticket["reason"]
    assert list((out / "human_review").glob("pkg-*.md")) == []


def test_pull_demo_ticket_lands(tmp_path: Path):
    out = tmp_path / "builder_out"
    result = run_loop(pull_dir=ROOT / DEFAULT_TICKET_DIR, out=out, root=ROOT)
    assert result.outcome == "landed"
    assert result.ticket_id == "SYN-0881"
    assert _landed_file(out, result).is_file()


def test_ticket_path_lands(tmp_path: Path):
    out = tmp_path / "builder_out"
    result = run_loop(ticket_path=TICKET, out=out, root=ROOT)
    assert result.outcome == "landed"
    assert result.ticket_id == "SYN-0881"


def test_fail_fixture_bounces_b3(tmp_path: Path):
    out = tmp_path / "builder_out"
    result = run_loop(package=FAIL_FIX, out=out, root=ROOT)
    assert result.outcome == "bounced"
    assert "B3" in result.bounce_ids
    ticket = json.loads((out / "hunger" / f"{result.bounce_ticket_id}.json").read_text())
    validate_ticket(ticket)
    assert "B3" in ticket["reason"]






def test_builder_refuses_sent_out(tmp_path: Path):
    with pytest.raises(BuilderError, match="sent"):
        run_loop(from_json=READY_JSON, out=LIVE_SENT, root=ROOT)
    fake_sent = tmp_path / "human_review"
    fake_sent.mkdir()
    sent = tmp_path / "sent"
    sent.mkdir()
    with pytest.raises(BuilderError, match="sent"):
        run_loop(from_json=READY_JSON, out=sent, root=ROOT)


def test_live_inbox_hunger_and_sent_untouched(tmp_path: Path):
    hunger_before = {p.name for p in LIVE_HUNGER.glob("SYN-*.json")}
    run_loop(from_json=READY_JSON, out=tmp_path / "a", root=ROOT)
    run_loop(from_json=BOUNCE_JSON, out=tmp_path / "b", root=ROOT)
    extras = [p for p in LIVE_REVIEW.glob("*.md") if p.name != "README.md"]
    assert extras == []
    sent = [p for p in LIVE_SENT.glob("*") if p.name != "README.md"]
    assert sent == []
    hunger_after = {p.name for p in LIVE_HUNGER.glob("SYN-*.json")}
    assert hunger_after == hunger_before
    assert not any(LIVE_HUNGER.glob("SYN-3*.json"))


def test_phase2_demo_files_still_in_place():
    assert READY_JSON.is_file()
    assert BOUNCE_JSON.is_file()
    assert REBUILD.is_file()
    assert REBUILD.parent == ROOT / "packages" / "demo"
    result = score_package(load_package(REBUILD), path=str(REBUILD))
    assert result.eligible_for_inbox is True
    assert result.total >= STRENGTH_FLOOR


def test_cli_exit_codes(tmp_path: Path):
    land_out = tmp_path / "land"
    bounce_out = tmp_path / "bounce"
    assert main(["--out", str(land_out)]) == 0
    assert main(["--from-json", str(BOUNCE_JSON), "--out", str(bounce_out)]) == 2
    assert main(["--from-json", str(tmp_path / "missing.json"), "--out", str(tmp_path / "x")]) == 1


def test_cli_self_test():
    assert main(["--self-test"]) == 0


def test_builder_source_stays_offline_and_allow_listed():
    tree = ast.parse(BUILDER_SRC.read_text(encoding="utf-8"))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {"sqlite3", "duckdb", "pandas", "numpy", "torch", "smtplib"}
    assert forbidden.isdisjoint(imports)
    text = BUILDER_SRC.read_text(encoding="utf-8")
    assert "src.core.main" not in text
    assert "src.drills" not in text
    assert EXTERNAL_PREFIX not in text
    assert "--db" not in text or "not a flag" in text.lower() or "operator-only" in text.lower()


