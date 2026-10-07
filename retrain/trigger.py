"""Fail-closed retrain trigger. Offline. No external data. No .db.

Given fixture (or Data desk-supplied) counts, decide should_retrain + reason.
Never opens SQLite/DuckDB. Never trains. Never applies weights.

Usage (from repo root):

    python -m retrain.trigger retrain/fixtures/counts_at_n.json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

POLICY_DOC = "retrain/POLICY.md"
HIGHLIGHT_DOC = "retrain/POLICY.md"

# Named conservative starting integer. Do not silently retune to force a train.
# approver may rename N in POLICY.md and this constant together.
CLOSURE_DELTA_N = 10

# Monthly cadence (1st-of-month). Not a silent N.
CALENDAR_FLOOR_DAYS = 28

TRIGGER_CLOSURE = "closure_delta"
TRIGGER_CALENDAR = "calendar_floor"

REGISTRY_STATUSES = frozenset(
    {"incumbent", "candidate", "hold", "failed", "discarded"}
)
REGISTRY_REQUIRED = (
    "version",
    "train_date",
    "eval_score",
    "closure_count_at_train",
    "status",
)

EXTERNAL_MARKERS = ("/path/to/external-data",)


class TriggerError(ValueError):
    """Counts / registry row cannot be evaluated."""


@dataclass
class TriggerDecision:
    should_retrain: bool
    reason: str
    trigger: str | None
    closure_delta: int
    days_since_train: int | None
    freeze_id: str | None
    freeze_present: bool
    can_start: bool
    closure_delta_n: int = CLOSURE_DELTA_N
    calendar_floor_days: int = CALENDAR_FLOOR_DAYS

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _has_external(text: str) -> bool:
    return any(marker in text for marker in EXTERNAL_MARKERS)


def _parse_date(value: Any, *, field: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise TriggerError(f"{field} must be YYYY-MM-DD, got {value!r}") from exc


def _as_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or value is None:
        raise TriggerError(f"{field} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise TriggerError(f"{field} must be an integer") from exc
    if number < 0:
        raise TriggerError(f"{field} must be >= 0")
    return number


def validate_registry_entry(entry: dict[str, Any]) -> None:
    missing = [name for name in REGISTRY_REQUIRED if name not in entry]
    if missing:
        raise TriggerError(f"registry row missing fields: {missing}")
    if not str(entry.get("version") or "").strip():
        raise TriggerError("registry version is required")
    _parse_date(entry.get("train_date"), field="train_date")
    status = entry.get("status")
    if status not in REGISTRY_STATUSES:
        raise TriggerError(f"unknown registry status {status!r}")
    _as_int(entry.get("closure_count_at_train"), field="closure_count_at_train")
    score = entry.get("eval_score")
    if score is not None:
        try:
            float(score)
        except (TypeError, ValueError) as exc:
            raise TriggerError("eval_score must be a number or null") from exc
    freeze = entry.get("freeze_id")
    if freeze and _has_external(str(freeze)):
        raise TriggerError("freeze_id cites external data; halt (Gate 5)")


def load_registry(path: Path | str) -> dict[str, Any]:
    """Load a registry JSON object {models: [...]}. Empty list is valid."""
    target = Path(path)
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or "models" not in payload:
        raise TriggerError(f"{target} must be an object with a models array")
    models = payload["models"]
    if not isinstance(models, list):
        raise TriggerError("registry.models must be an array")
    for entry in models:
        if not isinstance(entry, dict):
            raise TriggerError("registry.models entries must be objects")
        validate_registry_entry(entry)
    return payload


def incumbent_of(registry: dict[str, Any]) -> dict[str, Any] | None:
    incumbents = [row for row in registry.get("models", []) if row.get("status") == "incumbent"]
    if not incumbents:
        return None
    if len(incumbents) > 1:
        raise TriggerError("registry has more than one incumbent")
    return incumbents[0]


def _freeze_id(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"none", "null"}:
        return None
    if _has_external(text):
        raise TriggerError("freeze_id cites external data; halt (Gate 5)")
    return text


def decide_retrain(
    *,
    closure_count_now: int,
    closure_count_at_train: int | None = None,
    train_date: str | date | None = None,
    as_of: str | date | None = None,
    freeze_id: str | None = None,
    n: int = CLOSURE_DELTA_N,
    calendar_floor_days: int = CALENDAR_FLOOR_DAYS,
) -> TriggerDecision:
    """Return should_retrain / can_start from counts only. No I/O."""
    if n != CLOSURE_DELTA_N:
        raise TriggerError(
            f"N must be the named constant CLOSURE_DELTA_N={CLOSURE_DELTA_N} "
            f"({POLICY_DOC}); do not silently retune to force a train"
        )
    if calendar_floor_days != CALENDAR_FLOOR_DAYS:
        raise TriggerError(
            f"calendar floor must be CALENDAR_FLOOR_DAYS={CALENDAR_FLOOR_DAYS} "
            f"({POLICY_DOC})"
        )
    now_count = _as_int(closure_count_now, field="closure_count_now")
    prior = 0 if closure_count_at_train is None else _as_int(
        closure_count_at_train, field="closure_count_at_train"
    )
    delta = max(now_count - prior, 0)
    as_of_date = _parse_date(as_of, field="as_of") or date.today()
    trained = _parse_date(train_date, field="train_date")
    if trained and trained > as_of_date:
        raise TriggerError("train_date is in the future of as_of")

    days: int | None = None
    if trained is not None:
        days = (as_of_date - trained).days

    closure_hit = delta >= n
    # Missing train_date does not fire calendar — that would silently force a first train.
    calendar_hit = days is not None and days >= calendar_floor_days

    trigger: str | None = None
    if closure_hit:
        trigger = TRIGGER_CLOSURE
    elif calendar_hit:
        trigger = TRIGGER_CALENDAR

    should = bool(trigger)
    freeze = _freeze_id(freeze_id)
    freeze_present = freeze is not None
    can_start = should and freeze_present

    parts: list[str] = []
    if closure_hit:
        parts.append(
            f"+{delta} confirmed closed NPIs since last promoted train "
            f"(N={n})"
        )
    if calendar_hit:
        parts.append(
            f"calendar floor {days}d >= {calendar_floor_days}d "
            f"(monthly / LEIE cadence; not auto-promote)"
        )
    if not should:
        parts.append(
            f"no trigger: delta {delta} < N={n}"
            + (
                f"; {days}d < {calendar_floor_days}d calendar"
                if days is not None
                else "; no train_date so calendar does not fire"
            )
        )
    if should and not freeze_present:
        parts.append(
            "frozen eval set required before train; can_start=false"
        )
    if can_start:
        parts.append(f"freeze {freeze} present; Data desk may attempt (explicit approval); no apply")

    return TriggerDecision(
        should_retrain=should,
        reason="; ".join(parts),
        trigger=trigger,
        closure_delta=delta,
        days_since_train=days,
        freeze_id=freeze,
        freeze_present=freeze_present,
        can_start=can_start,
        closure_delta_n=n,
        calendar_floor_days=calendar_floor_days,
    )


def decide_from_mapping(payload: dict[str, Any]) -> TriggerDecision:
    if not isinstance(payload, dict):
        raise TriggerError("counts payload must be an object")
    if "n" in payload or "calendar_floor_days" in payload:
        raise TriggerError(
            f"counts JSON cannot retune N or calendar; see {POLICY_DOC}"
        )
    return decide_retrain(
        closure_count_now=payload.get("closure_count_now"),
        closure_count_at_train=payload.get("closure_count_at_train"),
        train_date=payload.get("train_date"),
        as_of=payload.get("as_of"),
        freeze_id=payload.get("freeze_id"),
    )


def load_counts(path: Path | str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TriggerError(f"{path} must be a counts object")
    return payload


def format_decision(decision: TriggerDecision) -> str:
    lines = [
        f"should_retrain: {decision.should_retrain}",
        f"can_start: {decision.can_start}",
        f"trigger: {decision.trigger or '(none)'}",
        f"closure_delta: {decision.closure_delta}  N={decision.closure_delta_n}",
        f"days_since_train: {decision.days_since_train}",
        f"freeze_id: {decision.freeze_id or '(missing)'}",
        f"reason: {decision.reason}",
        f"apply: false  (trigger never applies weights; see {POLICY_DOC})",
        f"highlight: {HIGHLIGHT_DOC}",
    ]
    return "\n".join(lines)


def _self_test() -> int:
    if CLOSURE_DELTA_N != 10:
        print(f"FAIL CLOSURE_DELTA_N {CLOSURE_DELTA_N} != 10", file=sys.stderr)
        return 1
    if CALENDAR_FLOOR_DAYS != 28:
        print(f"FAIL CALENDAR_FLOOR_DAYS {CALENDAR_FLOOR_DAYS} != 28", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parent
    fixtures = root / "fixtures"
    live = load_registry(root / "registry.json")
    if live["models"]:
        print("FAIL live registry.json is not empty", file=sys.stderr)
        return 1
    fixture_reg = load_registry(fixtures / "registry.json")
    inc = incumbent_of(fixture_reg)
    if inc is None or inc["version"] != "fixture-v0":
        print("FAIL fixture incumbent", file=sys.stderr)
        return 1

    cases = [
        ("counts_below_n.json", False, False, None),
        ("counts_at_n.json", True, True, TRIGGER_CLOSURE),
        ("counts_calendar.json", True, True, TRIGGER_CALENDAR),
        ("counts_no_freeze.json", True, False, TRIGGER_CLOSURE),
    ]
    for name, should, start, trigger in cases:
        decision = decide_from_mapping(load_counts(fixtures / name))
        if (
            decision.should_retrain != should
            or decision.can_start != start
            or decision.trigger != trigger
        ):
            print(
                f"FAIL {name}: {decision.to_dict()} "
                f"!= should={should} start={start} trigger={trigger}",
                file=sys.stderr,
            )
            return 1

    print(format_decision(decide_from_mapping(load_counts(fixtures / "counts_at_n.json"))))
    print("---")
    print(format_decision(decide_from_mapping(load_counts(fixtures / "counts_no_freeze.json"))))
    print(f"self-test ok (N={CLOSURE_DELTA_N}, calendar={CALENDAR_FLOOR_DAYS}d)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Decide whether a fail-closed retrain may be attempted "
        "(offline; no external data; no .db; no apply)."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="retrain/fixtures/counts_at_n.json",
        help="Counts JSON (fixture or Data desk-supplied)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Score seed fixtures and assert trigger / freeze rules",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print TriggerDecision as JSON",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    decision = decide_from_mapping(load_counts(args.path))
    if args.json:
        print(json.dumps(decision.to_dict(), indent=2))
    else:
        print(format_decision(decision))
        if decision.should_retrain and not decision.can_start:
            print(
                "\nBlocked: freeze an eval set and write the freeze id in "
                f"{HIGHLIGHT_DOC} before any train.",
                file=sys.stderr,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
