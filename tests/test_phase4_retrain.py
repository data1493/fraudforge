"""Phase 4 — fail-close live retrain. No external data. No .db. No apply."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from hunger.ranker import validate_ticket
from retrain.attempt import (
    ATTEMPT_APPLY_ALLOWED,
    ATTEMPT_ID,
    CANDIDATE_VERSION,
    FREEZE_ID,
    FREEZE_NPIS,
    AS_OF,
    HUNGER_TICKET_ID,
    count_confirmed_closures,
    harvest_builder_labels,
    run_attempt,
)
from retrain.eval_gate import APPLY_ALLOWED, DECISION_FAIL, EVAL_FLOOR
from retrain.trigger import CLOSURE_DELTA_N, CALENDAR_FLOOR_DAYS, load_registry

ROOT = Path(__file__).resolve().parents[1]
ATTEMPT_SRC = ROOT / "retrain" / "attempt.py"
LIVE_REGISTRY = ROOT / "retrain" / "registry.json"
LIVE_REVIEW = ROOT / "packages" / "inbox" / "human_review"
LIVE_SENT = ROOT / "packages" / "inbox" / "sent"
LIVE_HUNGER = ROOT / "hunger" / "tickets"
ATTEMPTS = ROOT / "retrain" / "attempts"
FREEZE_DIR = ROOT / "retrain" / "freezes" / FREEZE_ID
LABELS = ROOT / "retrain" / "labels" / "builder_labels-2026-09-06-phase4.json"
POLICY = ROOT / "retrain" / "POLICY.md"
README = ROOT / "README.md"
EXTERNAL_PREFIX = "/path/to/external-data/"


def _forbidden_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {"sqlite3", "duckdb", "pandas", "numpy", "torch", "xgboost", "smtplib"}
    return forbidden.intersection(imports)


def test_named_constants_unchanged():
    assert CLOSURE_DELTA_N == 10
    assert CALENDAR_FLOOR_DAYS == 28
    assert EVAL_FLOOR == 0.80
    assert APPLY_ALLOWED is False
    assert ATTEMPT_APPLY_ALLOWED is False


def test_live_registry_stays_empty():
    live = load_registry(LIVE_REGISTRY)
    assert live["models"] == []


def test_confirmed_closure_count_reads_synthetic_files(tmp_path: Path):
    (tmp_path / "0000000301_sample.md").write_text(
        "Synthetic closure. HHS OIG instrument cited for review only.\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("skip\n", encoding="utf-8")
    count, npis = count_confirmed_closures(tmp_path)
    assert count == 1
    assert npis == ["0000000301"]


def test_builder_labels_come_from_phase3_loop():
    labels = harvest_builder_labels(root=ROOT)
    npis = {row.npi for row in labels}
    assert "0000000881" in npis
    assert "0000000882" in npis
    assert "0000000991" in npis
    assert "0000000992" in npis
    outcomes = {row.npi: row.outcome for row in labels}
    assert outcomes["0000000881"] == "landed"
    assert outcomes["0000000882"] == "bounced"
    assert {row.y for row in labels} == {0, 1}


def test_live_attempt_is_documented_miss():
    result = run_attempt(root=ROOT)
    assert result.attempt_id == ATTEMPT_ID
    assert result.human_date == AS_OF
    assert result.freeze_id == FREEZE_ID
    assert result.decision == DECISION_FAIL
    assert result.keep_incumbent is True
    assert result.apply is False
    assert result.old_score is None
    assert result.new_score == 1.0
    assert set(result.freeze_npis) == set(FREEZE_NPIS)
    assert result.hunger_ticket is not None
    assert result.hunger_ticket["id"] == HUNGER_TICKET_ID
    validate_ticket(result.hunger_ticket)
    assert result.hunger_ticket["gap_type"] == "stale_score"
    assert EXTERNAL_PREFIX not in json.dumps(result.to_dict())


def test_committed_attempt_matches_live_miss():
    """Public clone has no private attempt JSON. The live function is the record."""
    result = run_attempt(root=ROOT)
    assert result.decision == DECISION_FAIL
    assert result.keep_incumbent is True
    assert result.apply is False
    assert result.freeze_id == FREEZE_ID
    assert result.old_score is None
    assert result.new_score == 1.0
    assert result.candidate["version"] == CANDIDATE_VERSION
    assert not (ATTEMPTS / f"{ATTEMPT_ID}.json").exists()
    assert not (ATTEMPTS / f"{HUNGER_TICKET_ID}.json").exists()
    assert (FREEZE_DIR / "membership.json").is_file()
    assert LABELS.is_file()
    freeze = json.loads((FREEZE_DIR / "membership.json").read_text(encoding="utf-8"))
    assert freeze["held_out_before_train"] is True
    assert freeze["external"] is False


def test_live_queues_untouched():
    extras = [p for p in LIVE_REVIEW.glob("*.md") if p.name != "README.md"]
    assert extras == []
    sent = [p for p in LIVE_SENT.glob("*") if p.name != "README.md"]
    assert sent == []
    assert not (LIVE_HUNGER / f"{HUNGER_TICKET_ID}.json").is_file()


def test_source_has_no_db_torch_or_smtp():
    assert _forbidden_imports(ATTEMPT_SRC) == set()
    text = ATTEMPT_SRC.read_text(encoding="utf-8")
    assert 'add_argument(\n        "--apply"' not in text
    assert 'add_argument("--apply"' not in text
    assert "sqlite3" not in text
    assert EXTERNAL_PREFIX not in text


def test_phase2_demo_and_phase3_builder_still_present():
    assert (ROOT / "packages/demo/feedstock/demo-0000000881-ready.json").is_file()
    assert (ROOT / "packages/demo/feedstock/demo-0000000882-bounce.json").is_file()
    assert (ROOT / "packages/demo/pkg-20260906-0000000881-v1.md").is_file()
    assert (ROOT / "packages/package_builder.py").is_file()
    rebuild = (ROOT / "packages/demo/pkg-20260906-0000000881-v1.md").read_text(
        encoding="utf-8"
    )
    assert "Sunday, September 6, 2026" in rebuild
    assert "List of Excluded Individuals/Entities (LEIE)" in rebuild
    assert "RICO" not in rebuild
