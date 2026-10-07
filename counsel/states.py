"""explicit approval-style counsel draft approval. Offline. No SMTP. No external data. No .db.

States:

    draft → human_review → {send | fix | decline}
    send  → sent     ONLY when explicit_approval is True on this call

`send` is an approver triad label. It is not a transmission.
`sent` is a transmission record. Crew never writes it.

Hard rule (explicit approval): `transition(..., explicit_approval=True)` is the only
key that unlocks `sent`. Actor name "approver" is not a substitute.

Usage (from repo root):

    python -m counsel.states --self-test
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from counsel.crm import CounselError, firm_by_id, load_firms, validate_firm
from counsel.labels import record_label

SCHEMA_DOC = "counsel/SCHEMA.md"
GATES_DOC = "counsel/SCHEMA.md"

STATES = (
    "draft",
    "human_review",
    "send",
    "fix",
    "decline",
    "sent",
)
TRIAD = frozenset({"send", "fix", "decline"})

# There is no auto-send path in this module.
AUTO_SEND = False

# explicit approval flag name. Must be passed True to reach `sent`.
FORCECOMMAND_FLAG = "explicit_approval"

CLERK_ADVANCE = {
    "draft": frozenset({"human_review"}),
    "human_review": frozenset(),
    "send": frozenset(),
    "fix": frozenset({"draft"}),
    "decline": frozenset(),
    "sent": frozenset(),
}

EXTERNAL_MARKERS = ("/path/to/external-data",)
TRIAD_TEXT = "send | fix | decline"


@dataclass
class Draft:
    draft_id: str
    package_id: str
    package_path: str
    firm_id: str
    state: str
    triad: str
    do_not_contact: bool
    classification: str
    kind: str = "referral"
    subject: str | None = None
    body_path: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_draft(path: Path | str) -> Draft:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise CounselError(f"{path} must be a draft object")
    required = (
        "draft_id",
        "package_id",
        "package_path",
        "firm_id",
        "state",
        "triad",
        "do_not_contact",
        "classification",
    )
    missing = [name for name in required if name not in payload]
    if missing:
        raise CounselError(f"draft missing {missing}")
    return Draft(
        draft_id=str(payload["draft_id"]),
        package_id=str(payload["package_id"]),
        package_path=str(payload["package_path"]),
        firm_id=str(payload["firm_id"]),
        state=str(payload["state"]),
        triad=str(payload["triad"]),
        do_not_contact=bool(payload["do_not_contact"]),
        classification=str(payload["classification"]),
        kind=str(payload.get("kind") or "referral"),
        subject=payload.get("subject"),
        body_path=payload.get("body_path"),
        created_at=payload.get("created_at"),
        updated_at=payload.get("updated_at"),
    )


def _package_eligible(package_path: str) -> bool:
    from packages.strength import load_package, score_package

    result = score_package(load_package(package_path), path=package_path)
    return bool(result.eligible_for_inbox and result.total >= 70)


def _validate_draft_for_inbox(
    draft: Draft,
    *,
    firm: dict[str, Any] | None,
    package_eligible: bool | None,
) -> None:
    if any(marker in json.dumps(draft.to_dict()) for marker in EXTERNAL_MARKERS):
        raise CounselError("draft cites external data; halt (Gate 5)")
    if draft.do_not_contact is not True:
        raise CounselError("draft do_not_contact must be true")
    if "DRAFT" not in draft.classification.upper() or "APPROVER" not in draft.classification.upper():
        raise CounselError("classification must stay DRAFT — APPROVER REVIEW")
    triad_norm = " ".join(draft.triad.lower().split())
    if triad_norm != "send | fix | decline":
        raise CounselError(f"draft triad must be {TRIAD_TEXT!r}")
    if not draft.package_id.startswith("pkg-"):
        raise CounselError("draft must bind a package_id")
    if firm is not None:
        validate_firm(firm)
        if firm["firm_id"] != draft.firm_id:
            raise CounselError("draft.firm_id does not match firm row")
        if firm["do_not_contact"] is not True:
            raise CounselError("firm do_not_contact must be true")
    eligible = package_eligible
    if eligible is None:
        eligible = _package_eligible(draft.package_path)
    if not eligible:
        raise CounselError(
            "human_review requires a Strength ≥ 70 package (Phase 2 floor)"
        )


def can_transition(
    current: str,
    target: str,
    *,
    explicit_approval: bool = False,
    actor: str,
    draft: Draft | None = None,
    firm: dict[str, Any] | None = None,
    package_eligible: bool | None = None,
) -> tuple[bool, str]:
    """Return (ok, reason). explicit approval: sent needs explicit_approval=true."""
    if AUTO_SEND:
        return False, "AUTO_SEND must stay false (no auto-email)"
    if current not in STATES or target not in STATES:
        return False, f"unknown state {current!r} → {target!r}"
    if current == target:
        return True, "already there"

    actor_l = str(actor).strip().lower()

    # explicit approval — checked first so no path skips the flag.
    if target == "sent":
        if explicit_approval is not True:
            return False, (
                "explicit approval: sent requires explicit_approval=true "
                f"(actor={actor_l!r} is not a substitute; {GATES_DOC} §2)"
            )
        if actor_l != "approver":
            return False, "sent is approver only"
        if current != "send":
            return False, "cannot jump to sent; approver must label send first"
        return True, "ok (approver explicit approval)"

    if target in TRIAD:
        if actor_l != "approver":
            return False, "send | fix | decline are approver only"
        if current != "human_review":
            return False, "triad only from human_review"
        return True, "ok (approver triad)"

    if actor_l != "approver" and target not in CLERK_ADVANCE.get(current, ()):
        return False, f"clerk cannot {current} → {target}"

    if target == "human_review":
        if current != "draft":
            return False, "human_review only from draft"
        if actor_l not in {"clerk", "approver"}:
            return False, "only the clerk or the approver may place a draft in human_review"
        if draft is None:
            return False, "draft record required"
        try:
            _validate_draft_for_inbox(
                draft, firm=firm, package_eligible=package_eligible
            )
        except CounselError as exc:
            return False, str(exc)
        return True, "ok"

    if target == "draft" and current == "fix":
        if actor_l not in {"clerk", "approver"}:
            return False, "only the clerk or the approver may re-enter draft after fix"
        return True, "ok"

    return False, f"illegal {current} → {target}"


def transition(
    current: str,
    target: str,
    *,
    explicit_approval: bool = False,
    actor: str,
    draft: Draft | None = None,
    firm: dict[str, Any] | None = None,
    package_eligible: bool | None = None,
) -> str:
    """explicit approval-style transition. sent requires explicit_approval=true."""
    if AUTO_SEND:
        raise CounselError("AUTO_SEND must stay false (no auto-email)")
    ok, reason = can_transition(
        current,
        target,
        explicit_approval=explicit_approval,
        actor=actor,
        draft=draft,
        firm=firm,
        package_eligible=package_eligible,
    )
    if not ok:
        raise CounselError(reason)
    return target


def format_draft(draft: Draft) -> str:
    lines = [
        f"draft_id: {draft.draft_id}",
        f"package_id: {draft.package_id}",
        f"state: {draft.state}",
        f"triad: {draft.triad}",
        f"do_not_contact: {draft.do_not_contact}",
        f"classification: {draft.classification}",
        f"AUTO_SEND: {AUTO_SEND}",
        f"explicit approval: {FORCECOMMAND_FLAG}=true required for sent",
    ]
    return "\n".join(lines)


def _self_test() -> int:
    if AUTO_SEND:
        print("FAIL AUTO_SEND is true", file=sys.stderr)
        return 1
    if FORCECOMMAND_FLAG != "explicit_approval":
        print("FAIL explicit approval flag renamed", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parents[1]
    firms = load_firms(root / "counsel" / "fixtures" / "firms.json")
    if len(firms) < 2:
        print("FAIL need ≥ 2 fixture firms", file=sys.stderr)
        return 1
    for row in firms:
        if row["do_not_contact"] is not True or row["last_contact"] not in (None, ""):
            print(f"FAIL firm {row['firm_id']} contact-shaped", file=sys.stderr)
            return 1

    live = load_firms(root / "counsel" / "firms.json")
    if live:
        print("FAIL live firms.json must stay empty on this landing", file=sys.stderr)
        return 1

    inbox = root / "counsel" / "inbox" / "human_review"
    draft_json = inbox / "draft-20260904-0000000991-v1.json"
    draft = load_draft(draft_json)
    firm = firm_by_id(firms, draft.firm_id)
    if draft.state != "human_review":
        print(f"FAIL example draft state {draft.state}", file=sys.stderr)
        return 1
    if not _package_eligible(str(root / draft.package_path)):
        print("FAIL example draft package is below floor 70", file=sys.stderr)
        return 1

    try:
        transition(
            "human_review",
            "sent",
            explicit_approval=False,
            actor="approver",
            draft=draft,
            firm=firm,
        )
        print("FAIL jumped to sent without explicit_approval", file=sys.stderr)
        return 1
    except CounselError as exc:
        if "explicit_approval" not in str(exc):
            print(f"FAIL sent-block reason: {exc}", file=sys.stderr)
            return 1

    try:
        transition(
            "draft",
            "sent",
            explicit_approval=True,
            actor="approver",
            draft=draft,
            firm=firm,
            package_eligible=True,
        )
        print("FAIL jumped draft → sent even with flag", file=sys.stderr)
        return 1
    except CounselError:
        pass

    try:
        transition(
            "send",
            "sent",
            explicit_approval=True,
            actor="clerk",
            draft=draft,
            firm=firm,
        )
        print("FAIL clerk wrote sent", file=sys.stderr)
        return 1
    except CounselError:
        pass

    labeled = transition(
        "human_review",
        "send",
        explicit_approval=False,
        actor="approver",
        draft=draft,
        firm=firm,
    )
    if labeled != "send":
        print("FAIL approver send label", file=sys.stderr)
        return 1

    transmitted = transition(
        "send",
        "sent",
        explicit_approval=True,
        actor="approver",
        draft=draft,
        firm=firm,
    )
    if transmitted != "sent":
        print("FAIL explicit approval send → sent", file=sys.stderr)
        return 1

    signal = record_label(
        "send",
        draft_id=draft.draft_id,
        package_id=draft.package_id,
        firm_id=draft.firm_id,
        at="2026-09-04T00:00:00Z",
    )
    if signal["outbound"] is not False or signal["label"] != "send":
        print("FAIL training signal", file=sys.stderr)
        return 1

    sent_dir = root / "counsel" / "inbox" / "sent"
    extras = [p for p in sent_dir.glob("*") if p.name != "README.md"]
    if extras:
        print(f"FAIL live sent inbox not empty: {extras}", file=sys.stderr)
        return 1

    print(format_draft(draft))
    print("---")
    print(f"self-test ok (AUTO_SEND={AUTO_SEND}, explicit approval={FORCECOMMAND_FLAG})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Counsel draft state machine (offline; no SMTP; no external data; no .db). "
            "sent requires explicit_approval=true."
        )
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Validate fixtures + explicit approval sent gate",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the example human_review draft as JSON",
    )
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()

    root = Path(__file__).resolve().parents[1]
    draft = load_draft(
        root
        / "counsel"
        / "inbox"
        / "human_review"
        / "draft-20260904-0000000991-v1.json"
    )
    if args.json:
        print(json.dumps(draft.to_dict(), indent=2))
    else:
        print(format_draft(draft))
        print(
            "\nDraft only. No auto-email. explicit approval: "
            "sent requires explicit_approval=true.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
