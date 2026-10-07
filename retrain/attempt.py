"""Phase 4 — bot fail-closed demo attempt. Not a promote.

Offline. No external data. No .db. No torch. No apply.

Harvest builder land/bounce labels from the Phase 3 loop, freeze eval before
those rows enter train, fit a stdlib candidate, score the freeze, then
run the existing eval gate. Live ``retrain/registry.json`` stays empty:
there is no promoted incumbent, so the gate miss-closes and keeps the
empty pointer. This is a bot-documented fail-closed demo attempt, not a
approver-named live train. ``apply`` is never a bot default.

Usage (from repo root)::

    python -m retrain.attempt
    python -m retrain.attempt --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from hunger.ranker import validate_ticket
from packages.package_builder import (
    BLOCKED_NPIS,
    DEFAULT_BOUNCE_JSON,
    DEFAULT_READY_JSON,
    DEFAULT_DRAFT,
    BuilderError,
    is_blocked_npi,
    run_loop,
)
from retrain.eval_gate import (
    APPLY_ALLOWED,
    DECISION_FAIL,
    EVAL_FLOOR,
    EvalDecision,
    decide_eval,
    fail_to_hunger,
)
from retrain.trigger import (
    CLOSURE_DELTA_N,
    CALENDAR_FLOOR_DAYS,
    TriggerDecision,
    decide_retrain,
    incumbent_of,
    load_registry,
)

POLICY_DOC = "retrain/POLICY.md"
HIGHLIGHT_DOC = "retrain/POLICY.md"
BLOCKLIST_DOC = ""

AS_OF = "2026-09-06"
ATTEMPT_ID = "attempt-2026-09-06-phase4"
FREEZE_ID = "freeze-2026-09-06-phase4"
CANDIDATE_VERSION = "phase4-builder-label-v0"
HUNGER_TICKET_ID = "SYN-0400"

# There is no apply path in this module.
ATTEMPT_APPLY_ALLOWED = False

# Government instruments that make a closed/ file count (POLICY.md).
INSTRUMENT_RE = re.compile(
    r"\b(?:DOJ|HHS-OIG|HHS\s+OIG|MFCU|Attorney General|CA AG|state AG)\b",
    re.IGNORECASE,
)
NPI_FILE_RE = re.compile(r"^(\d{10})_")
EXTERNAL_MARKERS = ("/path/to/external-data",)

# Deterministic freeze membership: one landed + one bounced, written
# before those NPIs enter the training fold.
FREEZE_NPIS = ("0000000882", "0000000991")

PASS_FIX = Path("packages/fixtures/pkg-20260904-0000000991-v1.md")
FAIL_FIX = Path("packages/fixtures/pkg-20260904-0000000992-v1.md")


class AttemptError(ValueError):
    """Live attempt cannot start or cannot stay fail-closed."""


@dataclass
class BuilderLabel:
    npi: str
    outcome: str
    y: int
    lawyer_ready: int
    has_ao: int
    eligible_for_inbox: int
    strength: float
    source: str
    bounce_ids: list[str] = field(default_factory=list)

    def features(self) -> list[float]:
        return [
            float(self.lawyer_ready),
            float(self.has_ao),
            float(self.eligible_for_inbox),
            self.strength,
        ]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Candidate:
    version: str
    weights: list[float]
    bias: float
    train_npis: list[str]
    freeze_id: str
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AttemptResult:
    attempt_id: str
    human_date: str
    freeze_id: str
    trigger: dict[str, Any]
    eval: dict[str, Any]
    closure_count_now: int
    closure_npis: list[str]
    labels: list[dict[str, Any]]
    freeze_npis: list[str]
    train_npis: list[str]
    candidate: dict[str, Any]
    new_score: float | None
    old_score: float | None
    decision: str
    keep_incumbent: bool
    apply: bool
    incumbent_version: str | None
    hunger_ticket: dict[str, Any] | None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _has_external(text: str) -> bool:
    return any(marker in text for marker in EXTERNAL_MARKERS)


def count_confirmed_closures(closure_dir: Path | None = None) -> tuple[int, list[str]]:
    """Unique NPIs under retrain/fixtures/closures that cite a government instrument.

    Git markdown only. Does not open SQLite/DuckDB/external data. Does not count
    news-only notes or a score that only looks closed.
    """
    base = closure_dir or (repo_root() / "retrain" / "fixtures" / "closures")
    if not base.is_dir():
        return 0, []
    seen: dict[str, Path] = {}
    for path in sorted(base.glob("*.md")):
        if path.name == "README.md":
            continue
        match = NPI_FILE_RE.match(path.name)
        if not match:
            continue
        npi = match.group(1)
        if npi in BLOCKED_NPIS:
            continue
        if npi in seen:
            continue
        text = path.read_text(encoding="utf-8")
        if _has_external(text):
            raise AttemptError(f"{path} cites external data; halt (Gate 5)")
        if not INSTRUMENT_RE.search(text):
            continue
        seen[npi] = path
    npis = sorted(seen)
    return len(npis), npis


def _label_from_builder(
    result: Any,
    *,
    source: str,
    lawyer_ready: int,
    has_ao: int,
) -> BuilderLabel:
    npi = str(result.npi or "")
    if not npi or not npi.isdigit() or len(npi) != 10:
        raise AttemptError(f"package builder label missing NPI from {source}")
    if is_blocked_npi(npi):
        raise AttemptError(f"NPI {npi} is blocked")
    if result.outcome not in {"landed", "bounced"}:
        raise AttemptError(f"package builder outcome {result.outcome!r} is not a label")
    strength = 0.0
    if result.strength_total is not None:
        strength = max(0.0, min(float(result.strength_total) / 100.0, 1.0))
    return BuilderLabel(
        npi=npi,
        outcome=result.outcome,
        y=1 if result.outcome == "landed" else 0,
        lawyer_ready=1 if lawyer_ready else 0,
        has_ao=1 if has_ao else 0,
        eligible_for_inbox=1 if result.eligible_for_inbox else 0,
        strength=strength,
        source=source,
        bounce_ids=list(result.bounce_ids or []),
    )


def harvest_builder_labels(*, root: Path | None = None, out: Path | None = None) -> list[BuilderLabel]:
    """Run the Phase 3 package builder on clone-path feedstock. Labels, not a send."""
    base = root or repo_root()
    workspace = out
    tmp_ctx = None
    if workspace is None:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="ff-phase4-builder-")
        workspace = Path(tmp_ctx.name) / "builder_out"
    try:
        jobs = (
            {
                "from_json": base / DEFAULT_READY_JSON,
                "package": None,
                "lawyer_ready": 1,
                "has_ao": 1,
                "source": str(DEFAULT_READY_JSON),
            },
            {
                "from_json": base / DEFAULT_BOUNCE_JSON,
                "package": None,
                "lawyer_ready": 0,
                "has_ao": 0,
                "source": str(DEFAULT_BOUNCE_JSON),
            },
            {
                "from_json": None,
                "package": base / DEFAULT_DRAFT,
                "lawyer_ready": 1,
                "has_ao": 1,
                "source": str(DEFAULT_DRAFT),
            },
            {
                "from_json": None,
                "package": base / PASS_FIX,
                "lawyer_ready": 1,
                "has_ao": 1,
                "source": str(PASS_FIX),
            },
            {
                "from_json": None,
                "package": base / FAIL_FIX,
                "lawyer_ready": 0,
                "has_ao": 0,
                "source": str(FAIL_FIX),
            },
        )
        labels: list[BuilderLabel] = []
        seen: set[str] = set()
        for job in jobs:
            try:
                result = run_loop(
                    from_json=job["from_json"],
                    package=job["package"],
                    out=workspace,
                    root=base,
                )
            except BuilderError as exc:
                raise AttemptError(str(exc)) from exc
            if result.sent_written:
                raise AttemptError("package builder wrote sent/; halt")
            label = _label_from_builder(
                result,
                source=job["source"],
                lawyer_ready=int(job["lawyer_ready"]),
                has_ao=int(job["has_ao"]),
            )
            if label.npi in seen:
                continue
            seen.add(label.npi)
            labels.append(label)
        if len(labels) < 4:
            raise AttemptError(f"need >= 4 unique package builder labels, got {len(labels)}")
        ys = {row.y for row in labels}
        if ys != {0, 1}:
            raise AttemptError("package builder labels must include both landed and bounced")
        return labels
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def freeze_split(labels: list[BuilderLabel], freeze_npis: tuple[str, ...] = FREEZE_NPIS) -> tuple[list[BuilderLabel], list[BuilderLabel]]:
    """Hold the named freeze NPIs out. Freeze is written before train."""
    freeze_set = set(freeze_npis)
    frozen = [row for row in labels if row.npi in freeze_set]
    train = [row for row in labels if row.npi not in freeze_set]
    if not frozen:
        raise AttemptError("freeze membership is empty; can_start would lie")
    if not train:
        raise AttemptError("train fold empty after freeze")
    if {row.y for row in frozen} != {0, 1}:
        raise AttemptError("frozen eval must hold one landed and one bounced")
    if {row.y for row in train} != {0, 1}:
        raise AttemptError("train fold must hold one landed and one bounced")
    return frozen, train


def train_candidate(train: list[BuilderLabel], *, freeze_id: str) -> Candidate:
    """Closed-form mean-difference ranker. Stdlib only. Not XGBoost."""
    if ATTEMPT_APPLY_ALLOWED or APPLY_ALLOWED:
        raise AttemptError("APPLY_ALLOWED must stay false (no auto-apply)")
    pos = [row.features() for row in train if row.y == 1]
    neg = [row.features() for row in train if row.y == 0]
    if not pos or not neg:
        raise AttemptError("train fold missing a class")
    dim = len(pos[0])
    weights: list[float] = []
    for i in range(dim):
        mean_pos = sum(row[i] for row in pos) / len(pos)
        mean_neg = sum(row[i] for row in neg) / len(neg)
        weights.append(mean_pos - mean_neg)
    return Candidate(
        version=CANDIDATE_VERSION,
        weights=weights,
        bias=0.0,
        train_npis=[row.npi for row in train],
        freeze_id=freeze_id,
        notes=[
            "stdlib mean-difference ranker on builder land/bounce labels",
            "not XGBoost / GraphSAGE / Isolation Forest",
            "not a promote",
        ],
    )


def _dot_score(candidate: Candidate, row: BuilderLabel) -> float:
    feats = row.features()
    return candidate.bias + sum(w * x for w, x in zip(candidate.weights, feats))


def score_auc(candidate: Candidate, rows: list[BuilderLabel]) -> float:
    """Mann-Whitney AUC on the frozen fold. Not training-set AUC."""
    pos = [_dot_score(candidate, row) for row in rows if row.y == 1]
    neg = [_dot_score(candidate, row) for row in rows if row.y == 0]
    if not pos or not neg:
        raise AttemptError("frozen eval missing a class")
    wins = 0.0
    pairs = 0
    for p in pos:
        for n in neg:
            pairs += 1
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / pairs


def run_attempt(*, root: Path | None = None) -> AttemptResult:
    """First live attempt. Keep incumbent (empty live registry). Never apply."""
    if ATTEMPT_APPLY_ALLOWED or APPLY_ALLOWED:
        raise AttemptError("APPLY_ALLOWED must stay false (no auto-apply)")
    if CLOSURE_DELTA_N != 10 or EVAL_FLOOR != 0.80 or CALENDAR_FLOOR_DAYS != 28:
        raise AttemptError("named constants were retuned; halt")
    if _has_external(FREEZE_ID):
        raise AttemptError("freeze_id cites external data; halt (Gate 5)")

    base = root or repo_root()
    live = load_registry(base / "retrain" / "registry.json")
    if live.get("models"):
        raise AttemptError(
            "live retrain/registry.json is not empty; a promote was claimed. "
            "Phase 4 keeps the empty incumbent."
        )
    incumbent = incumbent_of(live)
    if incumbent is not None:
        raise AttemptError("live registry has an incumbent; Phase 4 must not invent one")

    closure_now, closure_npis = count_confirmed_closures(
        base / "retrain" / "fixtures" / "closures"
    )
    trigger = decide_retrain(
        closure_count_now=closure_now,
        closure_count_at_train=0,
        train_date=None,
        as_of=AS_OF,
        freeze_id=FREEZE_ID,
    )
    if not trigger.should_retrain:
        raise AttemptError(f"trigger did not fire: {trigger.reason}")
    if not trigger.can_start:
        raise AttemptError(f"freeze missing; did not start: {trigger.reason}")

    labels = harvest_builder_labels(root=base)
    frozen, train = freeze_split(labels)
    candidate = train_candidate(train, freeze_id=FREEZE_ID)
    new_score = score_auc(candidate, frozen)

    # No promoted live model. Missing old_score is a fail-closed miss.
    # Do not compare builder-label AUC to fixture-v0 0.81 (different metric).
    ev = decide_eval(
        old_score=None,
        new_score=new_score,
        freeze_id=FREEZE_ID,
        old_version=None,
        new_version=candidate.version,
    )
    if ev.apply:
        raise AttemptError("eval_gate returned apply=true; halt")
    if not ev.keep_incumbent:
        raise AttemptError("eval_gate dropped the incumbent; halt")

    hunger: dict[str, Any] | None = None
    if ev.decision == DECISION_FAIL:
        hunger = fail_to_hunger(
            ev,
            ticket_id=HUNGER_TICKET_ID,
            created_at=f"{AS_OF}T20:00:00Z",
        )
        hunger["subject"] = {"kind": "npi", "id": "0000000404"}
        hunger["reason"] = (
            f"Bot Phase 4 attempt {ATTEMPT_ID} stale_score — fail-closed miss. "
            f"{ev.reason} Freeze {FREEZE_ID}. Highlight {HIGHLIGHT_DOC}. "
            "Live registry stays empty. Not a promote. Not a send."
        )
        hunger["pull_bound"] = (
            f"{POLICY_DOC} bot Phase 4 attempt miss; keep empty incumbent; no external data"
        )
        hunger["pointers"] = [
            POLICY_DOC,
            HIGHLIGHT_DOC,
            f"retrain/attempts/{ATTEMPT_ID}.json",
        ]
        validate_ticket(hunger)

    notes = [
        f"attempt date {AS_OF}",
        "bot Phase 4 fail-closed demo attempt; not a promote",
        "not an approver-named live train",
        "labels from Phase 3 builder land/bounce work",
        "no .db",
        "no external data",
        "no send",
        "no auto-apply",
        "keep_incumbent; live registry left empty",
        f"candidate {candidate.version} freeze score recorded on attempt JSON only; not a product tile",
        "missing old_score because no promoted train exists",
        ev.reason,
    ]
    return AttemptResult(
        attempt_id=ATTEMPT_ID,
        human_date=AS_OF,
        freeze_id=FREEZE_ID,
        trigger=trigger.to_dict(),
        eval=ev.to_dict(),
        closure_count_now=closure_now,
        closure_npis=closure_npis,
        labels=[row.to_dict() for row in labels],
        freeze_npis=[row.npi for row in frozen],
        train_npis=[row.npi for row in train],
        candidate=candidate.to_dict(),
        new_score=new_score,
        old_score=None,
        decision=ev.decision,
        keep_incumbent=ev.keep_incumbent,
        apply=False,
        incumbent_version=None,
        hunger_ticket=hunger,
        notes=notes,
    )


def format_result(result: AttemptResult) -> str:
    lines = [
        f"bot Phase 4 attempt  {result.human_date}  (not a promote)",
        f"attempt: {result.attempt_id}",
        f"freeze_id: {result.freeze_id}",
        f"closure_count_now: {result.closure_count_now}  N={CLOSURE_DELTA_N}",
        f"trigger: {result.trigger.get('trigger')}  can_start={result.trigger.get('can_start')}",
        f"new_score: {result.new_score}  old_score: {result.old_score}",
        f"decision: {result.decision}",
        f"keep_incumbent: {result.keep_incumbent}",
        f"apply: {result.apply}  (APPLY_ALLOWED={APPLY_ALLOWED})",
        f"incumbent: {result.incumbent_version or '(empty live registry)'}",
        f"hunger_ticket: {HUNGER_TICKET_ID if result.hunger_ticket else '(none)'}",
        f"highlight: {HIGHLIGHT_DOC}",
        "approver names promote or discard. This module never applies.",
    ]
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines)


def write_artifacts(result: AttemptResult, *, root: Path | None = None) -> list[Path]:
    """Persist the documented live attempt. Does not touch registry.json."""
    base = root or repo_root()
    attempts = base / "retrain" / "attempts"
    freezes = base / "retrain" / "freezes" / result.freeze_id
    labels_dir = base / "retrain" / "labels"
    attempts.mkdir(parents=True, exist_ok=True)
    freezes.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []

    def _dump(path: Path, payload: Any) -> None:
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(path)

    _dump(attempts / f"{result.attempt_id}.json", result.to_dict())
    _dump(
        attempts / f"counts-{AS_OF}-phase4.json",
        {
            "closure_count_now": result.closure_count_now,
            "closure_count_at_train": 0,
            "train_date": None,
            "as_of": AS_OF,
            "freeze_id": result.freeze_id,
            "closure_npis": result.closure_npis,
            "notes": (
                "LIVE attempt counts. Unique fixture closure NPIs that cite "
                "DOJ / HHS-OIG / state AG / MFCU. Not a promote. Not a .db write."
            ),
        },
    )
    if result.hunger_ticket:
        _dump(attempts / f"{HUNGER_TICKET_ID}.json", result.hunger_ticket)
    _dump(
        labels_dir / f"builder_labels-{AS_OF}-phase4.json",
        {
            "date": AS_OF,
            "source": "Phase 3 builder land/bounce work",
            "freeze_id": result.freeze_id,
            "labels": result.labels,
            "notes": "Harvested by python -m retrain.attempt. Not external data. Not .db.",
        },
    )
    _dump(
        freezes / "membership.json",
        {
            "freeze_id": result.freeze_id,
            "date": AS_OF,
            "npis": result.freeze_npis,
            "held_out_before_train": True,
            "external": False,
            "notes": "Frozen eval membership written before train fold fit.",
        },
    )
    _dump(
        attempts / f"eval-{AS_OF}-phase4.json",
        {
            "old_score": result.old_score,
            "new_score": result.new_score,
            "old_version": None,
            "new_version": CANDIDATE_VERSION,
            "freeze_id": result.freeze_id,
            "notes": (
                "LIVE eval payload. No promoted incumbent, so old_score is "
                "null and the gate miss-closes. apply is false."
            ),
        },
    )
    _dump(attempts / f"candidate-{CANDIDATE_VERSION}.json", result.candidate)

    live = load_registry(base / "retrain" / "registry.json")
    if live.get("models"):
        raise AttemptError("write_artifacts must not leave a live incumbent")
    return written


def committed_attempt_path(root: Path | None = None) -> Path:
    base = root or repo_root()
    return base / "retrain" / "attempts" / f"{ATTEMPT_ID}.json"


def load_committed_attempt(root: Path | None = None) -> dict[str, Any]:
    path = committed_attempt_path(root)
    if not path.is_file():
        rel = path.name
        try:
            rel = path.resolve().relative_to((root or repo_root()).resolve()).as_posix()
        except ValueError:
            pass
        raise AttemptError(f"documented live attempt missing: {rel}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AttemptError("attempt record must be an object")
    return payload


def _self_test() -> int:
    if CLOSURE_DELTA_N != 10:
        print(f"FAIL CLOSURE_DELTA_N {CLOSURE_DELTA_N} != 10", file=sys.stderr)
        return 1
    if EVAL_FLOOR != 0.80:
        print(f"FAIL EVAL_FLOOR {EVAL_FLOOR} != 0.80", file=sys.stderr)
        return 1
    if ATTEMPT_APPLY_ALLOWED or APPLY_ALLOWED:
        print("FAIL apply allowed", file=sys.stderr)
        return 1

    root = repo_root()
    live = load_registry(root / "retrain" / "registry.json")
    if live["models"]:
        print("FAIL live registry.json is not empty", file=sys.stderr)
        return 1

    result = run_attempt(root=root)
    if result.decision != DECISION_FAIL:
        print(f"FAIL expected miss, got {result.decision}", file=sys.stderr)
        return 1
    if not result.keep_incumbent or result.apply:
        print(f"FAIL keep/apply {result.to_dict()}", file=sys.stderr)
        return 1
    if result.old_score is not None:
        print("FAIL invented an incumbent score", file=sys.stderr)
        return 1
    if result.freeze_id != FREEZE_ID:
        print("FAIL freeze id", file=sys.stderr)
        return 1
    if result.closure_count_now < CLOSURE_DELTA_N:
        print(f"FAIL closed count {result.closure_count_now}", file=sys.stderr)
        return 1
    if "" in result.closure_npis or any(
        row["npi"] == "" for row in result.labels
    ):
        print("FAIL empty NPI entered the attempt", file=sys.stderr)
        return 1

    # The committed attempt record is not shipped in the public clone
    # (see retrain/README.md). Check it when present; skip cleanly when absent.
    committed_note = "committed attempt: not in this clone (skipped)"
    if committed_attempt_path(root).is_file():
        try:
            committed = load_committed_attempt(root)
        except (AttemptError, json.JSONDecodeError, UnicodeError) as exc:
            print(f"FAIL committed attempt unreadable: {exc}", file=sys.stderr)
            return 1
        if committed.get("decision") != DECISION_FAIL:
            print("FAIL committed attempt is not a miss", file=sys.stderr)
            return 1
        if committed.get("apply") is not False:
            print("FAIL committed apply", file=sys.stderr)
            return 1
        if committed.get("keep_incumbent") is not True:
            print("FAIL committed keep_incumbent", file=sys.stderr)
            return 1
        if committed.get("freeze_id") != FREEZE_ID:
            print("FAIL committed freeze", file=sys.stderr)
            return 1
        committed_note = "committed attempt: checked"

    live_hunger = root / "hunger" / "tickets" / f"{HUNGER_TICKET_ID}.json"
    if live_hunger.is_file():
        print("FAIL wrote live hunger/tickets/", file=sys.stderr)
        return 1
    live_review = [
        p
        for p in (root / "packages" / "inbox" / "human_review").glob("*.md")
        if p.name != "README.md"
    ]
    if live_review:
        names = ", ".join(sorted(p.name for p in live_review))
        print(f"FAIL live human_review polluted: {names}", file=sys.stderr)
        return 1

    print(format_result(result))
    print(committed_note)
    print(
        f"self-test ok (live miss; N={CLOSURE_DELTA_N}; "
        f"floor={EVAL_FLOOR}; apply=false)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Bot Phase 4 fail-closed demo attempt (offline; no external data; "
            "no .db; no apply; not a promote)."
        )
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Recompute the live attempt and assert miss / keep-old / no-apply",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print AttemptResult as JSON",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help=(
            "Rewrite committed attempt artifacts. Data desk only. Never writes "
            "retrain/registry.json. There is no --apply."
        ),
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    result = run_attempt()
    if args.write:
        written = write_artifacts(result)
        for path in written:
            print(f"wrote {path.relative_to(repo_root())}", file=sys.stderr)

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(format_result(result))
        if result.decision == DECISION_FAIL:
            print(
                "\nKeep incumbent (empty live registry). Highlight the miss "
                f"in {HIGHLIGHT_DOC}. No auto-apply.",
                file=sys.stderr,
            )
        else:
            print(
                "\nHold. Data desk stops. Approver names promote or discard. "
                "No auto-apply.",
                file=sys.stderr,
            )
    if result.apply:
        print("FAIL: attempt set apply=true", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
