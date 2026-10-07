"""Fail-closed retrain trigger + eval gate. No external data. No .db. No torch."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from hunger.ranker import validate_ticket
from retrain.eval_gate import (
    APPLY_ALLOWED,
    DECISION_FAIL,
    DECISION_HOLD,
    EVAL_FLOOR,
    EvalGateError,
    decide_eval,
    decide_from_mapping as decide_eval_mapping,
    fail_to_hunger,
    load_eval,
)
from retrain.trigger import (
    CLOSURE_DELTA_N,
    CALENDAR_FLOOR_DAYS,
    TRIGGER_CLOSURE,
    TRIGGER_CALENDAR,
    TriggerError,
    decide_from_mapping,
    decide_retrain,
    incumbent_of,
    load_counts,
    load_registry,
)

ROOT = Path(__file__).resolve().parents[1]
RETRAIN = ROOT / "retrain"
FIXTURES = RETRAIN / "fixtures"
POLICY = RETRAIN / "POLICY.md"
SCHEMA = RETRAIN / "registry.schema.json"
LIVE_REGISTRY = RETRAIN / "registry.json"
TRIGGER_SRC = RETRAIN / "trigger.py"
EVAL_SRC = RETRAIN / "eval_gate.py"


def _forbidden_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module.split(".")[0])
    forbidden = {"sqlite3", "duckdb", "pandas", "numpy", "torch", "xgboost"}
    return forbidden.intersection(imports)


def test_named_constants_are_conservative():
    assert CLOSURE_DELTA_N == 10
    assert CALENDAR_FLOOR_DAYS == 28
    assert EVAL_FLOOR == 0.80
    assert APPLY_ALLOWED is False
    text = POLICY.read_text(encoding="utf-8")
    assert "CLOSURE_DELTA_N" in text
    assert "**10**" in text
    assert "KEEP OLD" in text
    assert "named approver OK" in text


def test_live_registry_empty_and_schema_present():
    assert SCHEMA.is_file()
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    required = set(schema["$defs"]["model"]["required"])
    assert required == {
        "version",
        "train_date",
        "eval_score",
        "closure_count_at_train",
        "status",
    }
    live = load_registry(LIVE_REGISTRY)
    assert live["models"] == []
    fixture = load_registry(FIXTURES / "registry.json")
    inc = incumbent_of(fixture)
    assert inc is not None
    assert inc["version"] == "fixture-v0"
    assert inc["closure_count_at_train"] == 15
    assert inc["eval_score"] == 0.81


def test_below_n_and_inside_calendar_does_not_trigger():
    decision = decide_from_mapping(load_counts(FIXTURES / "counts_below_n.json"))
    assert decision.should_retrain is False
    assert decision.can_start is False
    assert decision.trigger is None
    assert decision.closure_delta == 5
    assert decision.days_since_train == 10


def test_plus_n_closure_fires_and_can_start():
    decision = decide_from_mapping(load_counts(FIXTURES / "counts_at_n.json"))
    assert decision.should_retrain is True
    assert decision.can_start is True
    assert decision.trigger == TRIGGER_CLOSURE
    assert decision.closure_delta == CLOSURE_DELTA_N
    assert decision.freeze_present is True


def test_calendar_floor_fires_when_delta_below_n():
    decision = decide_from_mapping(load_counts(FIXTURES / "counts_calendar.json"))
    assert decision.should_retrain is True
    assert decision.can_start is True
    assert decision.trigger == TRIGGER_CALENDAR
    assert decision.closure_delta == 2
    assert decision.days_since_train == CALENDAR_FLOOR_DAYS


def test_missing_freeze_blocks_start():
    decision = decide_from_mapping(load_counts(FIXTURES / "counts_no_freeze.json"))
    assert decision.should_retrain is True
    assert decision.can_start is False
    assert decision.freeze_present is False
    assert "frozen eval" in decision.reason


def test_missing_train_date_does_not_fire_calendar():
    decision = decide_retrain(
        closure_count_now=3,
        closure_count_at_train=0,
        train_date=None,
        as_of="2026-09-04",
        freeze_id="freeze-2026-09-04-fixture",
    )
    assert decision.should_retrain is False
    assert decision.days_since_train is None
    assert "calendar does not fire" in decision.reason


def test_counts_cannot_retune_n():
    with pytest.raises(TriggerError, match="cannot retune"):
        decide_from_mapping(
            {
                "closure_count_now": 1,
                "closure_count_at_train": 0,
                "n": 1,
                "freeze_id": "freeze-x",
            }
        )


def test_external_freeze_id_halts():
    with pytest.raises(TriggerError, match="external data"):
        decide_retrain(
            closure_count_now=25,
            closure_count_at_train=15,
            train_date="2026-08-01",
            as_of="2026-09-04",
            freeze_id="/path/to/external-data/x",
        )


def test_eval_miss_keeps_incumbent():
    decision = decide_eval_mapping(load_eval(FIXTURES / "eval_miss.json"))
    assert decision.decision == DECISION_FAIL
    assert decision.keep_incumbent is True
    assert decision.apply is False
    assert decision.beat_incumbent is False
    assert decision.old_version == "fixture-v0"


def test_eval_beat_is_hold_not_apply():
    decision = decide_eval_mapping(load_eval(FIXTURES / "eval_beat.json"))
    assert decision.decision == DECISION_HOLD
    assert decision.keep_incumbent is True
    assert decision.apply is False
    assert decision.beat_incumbent is True
    assert decision.above_floor is True


def test_eval_tie_is_fail():
    decision = decide_eval_mapping(load_eval(FIXTURES / "eval_tie.json"))
    assert decision.decision == DECISION_FAIL
    assert decision.keep_incumbent is True
    assert decision.apply is False
    assert decision.beat_incumbent is False


def test_eval_below_floor_fails_even_if_beats_old():
    decision = decide_eval_mapping(load_eval(FIXTURES / "eval_below_floor.json"))
    assert decision.decision == DECISION_FAIL
    assert decision.beat_incumbent is True
    assert decision.above_floor is False
    assert decision.keep_incumbent is True
    assert decision.apply is False


def test_missing_scores_fail_closed():
    decision = decide_eval(
        old_score=0.81,
        new_score=None,
        freeze_id="freeze-2026-09-04-fixture",
        old_version="fixture-v0",
    )
    assert decision.decision == DECISION_FAIL
    assert decision.keep_incumbent is True
    assert "missing" in decision.reason


def test_eval_missing_freeze_fails():
    decision = decide_eval(old_score=0.81, new_score=0.90, freeze_id=None)
    assert decision.decision == DECISION_FAIL
    assert decision.keep_incumbent is True
    assert decision.apply is False


def test_fail_to_hunger_is_valid_stale_score():
    miss = decide_eval_mapping(load_eval(FIXTURES / "eval_miss.json"))
    ticket = fail_to_hunger(
        miss,
        ticket_id="SYN-0093",
        created_at="2026-09-04T00:00:00Z",
    )
    validate_ticket(ticket)
    assert ticket["gap_type"] == "stale_score"
    assert "Keep" in ticket["reason"] or "keep" in ticket["reason"]
    assert "/path/to/external-data" not in ticket["pull_bound"]


def test_eval_cannot_retune_floor():
    with pytest.raises(EvalGateError, match="EVAL_FLOOR"):
        decide_eval_mapping(
            {
                "old_score": 0.5,
                "new_score": 0.6,
                "freeze_id": "freeze-x",
                "eval_floor": 0.1,
            }
        )


def test_source_has_no_db_or_torch():
    assert _forbidden_imports(TRIGGER_SRC) == set()
    assert _forbidden_imports(EVAL_SRC) == set()


