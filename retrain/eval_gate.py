"""Fail-closed eval gate. Offline. No external data. No .db.

Compare new_score vs old_score. New must strictly beat old and clear
EVAL_FLOOR or KEEP OLD. Never applies weights.

Usage (from repo root):

    python -m retrain.eval_gate retrain/fixtures/eval_miss.json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

POLICY_DOC = "retrain/POLICY.md"
HIGHLIGHT_DOC = "retrain/POLICY.md"
HYGIENE_DOC = "hunger/SCHEMA.md"

# Cross-validation minimum. Does not replace explicit approval.
EVAL_FLOOR = 0.80

# There is no apply path in this module.
APPLY_ALLOWED = False

DECISION_FAIL = "fail"
DECISION_HOLD = "hold"

EXTERNAL_MARKERS = ("/path/to/external-data",)


class EvalGateError(ValueError):
    """Eval payload cannot be gated."""


@dataclass
class EvalDecision:
    decision: str
    keep_incumbent: bool
    apply: bool
    reason: str
    old_score: float | None
    new_score: float | None
    beat_incumbent: bool
    above_floor: bool
    freeze_id: str | None
    old_version: str | None = None
    new_version: str | None = None
    eval_floor: float = EVAL_FLOOR
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _has_external(text: str) -> bool:
    return any(marker in text for marker in EXTERNAL_MARKERS)


def _as_score(value: Any, *, field: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        score = float(value)
    except (TypeError, ValueError) as exc:
        raise EvalGateError(f"{field} must be a number") from exc
    if score != score:  # NaN
        return None
    return score


def _freeze_id(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"none", "null"}:
        return None
    if _has_external(text):
        raise EvalGateError("freeze_id cites external data; halt (Gate 5)")
    return text


def decide_eval(
    *,
    old_score: float | None,
    new_score: float | None,
    freeze_id: str | None = None,
    old_version: str | None = None,
    new_version: str | None = None,
    eval_floor: float = EVAL_FLOOR,
) -> EvalDecision:
    """Fail-closed compare. apply is always False. keep_incumbent is always True."""
    if eval_floor != EVAL_FLOOR:
        raise EvalGateError(
            f"eval floor must be EVAL_FLOOR={EVAL_FLOOR} ({POLICY_DOC})"
        )
    old = _as_score(old_score, field="old_score")
    new = _as_score(new_score, field="new_score")
    freeze = _freeze_id(freeze_id)
    beat = old is not None and new is not None and new > old
    above = new is not None and new >= eval_floor
    notes: list[str] = []

    if APPLY_ALLOWED:
        # Belt: the constant must stay false. A true value is a gate break.
        raise EvalGateError("APPLY_ALLOWED must stay false (no auto-apply)")

    if freeze is None:
        reason = (
            "fail: frozen eval set required; missing freeze_id. "
            f"Keep {old_version or 'incumbent'}."
        )
        return EvalDecision(
            decision=DECISION_FAIL,
            keep_incumbent=True,
            apply=False,
            reason=reason,
            old_score=old,
            new_score=new,
            beat_incumbent=False,
            above_floor=above,
            freeze_id=None,
            old_version=old_version,
            new_version=new_version,
            eval_floor=eval_floor,
            notes=["no freeze"],
        )

    if old is None or new is None:
        reason = (
            "fail: missing old_score or new_score (fail-closed). "
            f"Keep {old_version or 'incumbent'}."
        )
        return EvalDecision(
            decision=DECISION_FAIL,
            keep_incumbent=True,
            apply=False,
            reason=reason,
            old_score=old,
            new_score=new,
            beat_incumbent=False,
            above_floor=above,
            freeze_id=freeze,
            old_version=old_version,
            new_version=new_version,
            eval_floor=eval_floor,
            notes=["missing score"],
        )

    if not beat:
        reason = (
            f"fail: new_score {new} does not beat old_score {old} "
            f"(beat is strict). Keep {old_version or 'incumbent'}."
        )
        notes.append("tie_or_worse")
        return EvalDecision(
            decision=DECISION_FAIL,
            keep_incumbent=True,
            apply=False,
            reason=reason,
            old_score=old,
            new_score=new,
            beat_incumbent=False,
            above_floor=above,
            freeze_id=freeze,
            old_version=old_version,
            new_version=new_version,
            eval_floor=eval_floor,
            notes=notes,
        )

    if not above:
        reason = (
            f"fail: new_score {new} beats {old} but is below EVAL_FLOOR "
            f"{eval_floor}. Keep {old_version or 'incumbent'}."
        )
        return EvalDecision(
            decision=DECISION_FAIL,
            keep_incumbent=True,
            apply=False,
            reason=reason,
            old_score=old,
            new_score=new,
            beat_incumbent=True,
            above_floor=False,
            freeze_id=freeze,
            old_version=old_version,
            new_version=new_version,
            eval_floor=eval_floor,
            notes=["below_floor"],
        )

    reason = (
        f"hold: new_score {new} beats old_score {old} and clears "
        f"EVAL_FLOOR {eval_floor}. Data desk stops. Approver names promote or "
        f"discard. Incumbent {old_version or 'pointer'} stays until apply OK. "
        "No auto-apply."
    )
    return EvalDecision(
        decision=DECISION_HOLD,
        keep_incumbent=True,
        apply=False,
        reason=reason,
        old_score=old,
        new_score=new,
        beat_incumbent=True,
        above_floor=True,
        freeze_id=freeze,
        old_version=old_version,
        new_version=new_version,
        eval_floor=eval_floor,
        notes=notes,
    )


def decide_from_mapping(payload: dict[str, Any]) -> EvalDecision:
    if not isinstance(payload, dict):
        raise EvalGateError("eval payload must be an object")
    if "eval_floor" in payload:
        raise EvalGateError(f"eval JSON cannot retune EVAL_FLOOR; see {POLICY_DOC}")
    return decide_eval(
        old_score=payload.get("old_score"),
        new_score=payload.get("new_score"),
        freeze_id=payload.get("freeze_id"),
        old_version=payload.get("old_version"),
        new_version=payload.get("new_version"),
    )


def load_eval(path: Path | str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise EvalGateError(f"{path} must be an eval object")
    return payload


def fail_to_hunger(
    decision: EvalDecision,
    *,
    ticket_id: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Build a stale_score hunger ticket. Does not write the live queue."""
    from hunger.ranker import validate_ticket

    stamp = created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    version = decision.old_version or "incumbent"
    reason = (
        f"FIXTURE/attempt stale_score — fail-closed retrain miss. "
        f"{decision.reason} Highlight {HIGHLIGHT_DOC}. LEAD is not send."
    )
    ticket = {
        "id": ticket_id,
        "gap_type": "stale_score",
        "subject": {"kind": "npi", "id": "0000000993"},
        "pointers": [POLICY_DOC, HIGHLIGHT_DOC],
        "pull_bound": f"{POLICY_DOC} eval_gate fail; keep {version}",
        "priority_score": None,
        "rank": None,
        "reason": reason,
        "status": "open",
        "owner": None,
        "created_at": stamp,
        "updated_at": stamp,
        "last_attempt": None,
        "evidence_hint": f"{HYGIENE_DOC} stale_score; freeze {decision.freeze_id}",
    }
    validate_ticket(ticket)
    return ticket


def format_decision(decision: EvalDecision) -> str:
    lines = [
        f"decision: {decision.decision}",
        f"keep_incumbent: {decision.keep_incumbent}",
        f"apply: {decision.apply}  (APPLY_ALLOWED={APPLY_ALLOWED})",
        f"old_score: {decision.old_score}  ({decision.old_version or 'incumbent'})",
        f"new_score: {decision.new_score}  ({decision.new_version or 'candidate'})",
        f"beat_incumbent: {decision.beat_incumbent}",
        f"above_floor: {decision.above_floor}  floor={decision.eval_floor}",
        f"freeze_id: {decision.freeze_id or '(missing)'}",
        f"reason: {decision.reason}",
        f"highlight: {HIGHLIGHT_DOC}",
    ]
    return "\n".join(lines)


def _self_test() -> int:
    if EVAL_FLOOR != 0.80:
        print(f"FAIL EVAL_FLOOR {EVAL_FLOOR} != 0.80", file=sys.stderr)
        return 1
    if APPLY_ALLOWED:
        print("FAIL APPLY_ALLOWED is true", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parent
    fixtures = root / "fixtures"
    miss = decide_from_mapping(load_eval(fixtures / "eval_miss.json"))
    beat = decide_from_mapping(load_eval(fixtures / "eval_beat.json"))
    tie = decide_from_mapping(load_eval(fixtures / "eval_tie.json"))
    floor = decide_from_mapping(load_eval(fixtures / "eval_below_floor.json"))

    if miss.decision != DECISION_FAIL or not miss.keep_incumbent or miss.apply:
        print(f"FAIL miss {miss.to_dict()}", file=sys.stderr)
        return 1
    if beat.decision != DECISION_HOLD or not beat.keep_incumbent or beat.apply:
        print(f"FAIL beat {beat.to_dict()}", file=sys.stderr)
        return 1
    if tie.decision != DECISION_FAIL or tie.beat_incumbent:
        print(f"FAIL tie {tie.to_dict()}", file=sys.stderr)
        return 1
    if floor.decision != DECISION_FAIL or not floor.beat_incumbent or floor.above_floor:
        print(f"FAIL floor {floor.to_dict()}", file=sys.stderr)
        return 1

    ticket = fail_to_hunger(
        miss, ticket_id="SYN-0093", created_at="2026-09-04T00:00:00Z"
    )
    if ticket["gap_type"] != "stale_score":
        print("FAIL hunger ticket type", file=sys.stderr)
        return 1

    print(format_decision(miss))
    print("---")
    print(format_decision(beat))
    print(f"self-test ok (EVAL_FLOOR={EVAL_FLOOR}, apply={APPLY_ALLOWED})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed eval gate (offline; no external data; no .db; no apply)."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="retrain/fixtures/eval_miss.json",
        help="Eval JSON (old_score, new_score, freeze_id)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Score seed fixtures and assert keep-old / no-apply",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print EvalDecision as JSON",
    )
    parser.add_argument(
        "--hunger-ticket",
        metavar="SYN-NNNN",
        help="Print a stale_score hunger ticket JSON for a fail decision",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    decision = decide_from_mapping(load_eval(args.path))
    if args.json:
        print(json.dumps(decision.to_dict(), indent=2))
    else:
        print(format_decision(decision))
        if decision.decision == DECISION_FAIL:
            print(
                "\nKeep incumbent. Highlight the miss in "
                f"{HIGHLIGHT_DOC}. Open a stale_score hunger ticket.",
                file=sys.stderr,
            )
        else:
            print(
                "\nHold. Data desk stops. Approver names promote or discard. "
                "No auto-apply.",
                file=sys.stderr,
            )
    if args.hunger_ticket:
        if decision.decision != DECISION_FAIL:
            print(
                "hunger ticket is for fail only (hold waits on approver)",
                file=sys.stderr,
            )
            return 1
        ticket = fail_to_hunger(decision, ticket_id=args.hunger_ticket)
        print(json.dumps(ticket, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
