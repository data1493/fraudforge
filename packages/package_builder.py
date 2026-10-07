"""One-command package builder loop (Phase 3). Offline. No external data. No .db.

Pull a ranked hunger ticket or demo JSON → feedstock probe → Strength score
→ bounce-to-hunger **or** land in human_review.


Does not shell out to landfill scanners. Calls allow-listed libraries only
(packages.feedstock_gate, packages.strength, hunger.ranker).

Usage (from repo root)::

    python -m packages.package_builder
    python -m packages.package_builder --from-json packages/demo/feedstock/demo-0000000882-bounce.json
    python -m packages.package_builder --ticket packages/demo/tickets/SYN-0881.json
    python -m packages.package_builder --pull packages/demo/tickets
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from hunger.ranker import load_tickets, rank_tickets, validate_ticket
from packages.feedstock_gate import (
    BOUNCE_B11,
    PATH_TIP_ONLY,
    FeedstockProbe,
    probe_from_record,
)
from packages.strength import (
    STRENGTH_FLOOR,
    PackageError,
    StrengthResult,
    advance,
    bounce_to_hunger,
    load_package,
    score_package,
)


BLOCKED_NPIS = frozenset()

# Clone-path package builder feedstock only.
BUILDABLE_PREFIXES = (
    "packages/demo/",
    "packages/fixtures/",
    "packages/inbox/draft_package/",
    "packages/builder_out/",
)

DEFAULT_READY_JSON = Path("packages/demo/feedstock/demo-0000000881-ready.json")
DEFAULT_BOUNCE_JSON = Path("packages/demo/feedstock/demo-0000000882-bounce.json")
DEFAULT_DRAFT = Path("packages/demo/pkg-20260906-0000000881-v1.md")
DEFAULT_TICKET_DIR = Path("packages/demo/tickets")
DEFAULT_OUT = Path("packages/builder_out")
LIVE_INBOX = Path("packages/inbox")
LIVE_SENT = LIVE_INBOX / "sent"
LIVE_HUNGER = Path("hunger/tickets")

NPI_RE = re.compile(r"\b(\d{10})\b")
PKG_STEM_RE = re.compile(r"pkg-\d{8}-(\d{10})-v\d+")

Outcome = Literal["landed", "bounced", "error"]


class BuilderError(ValueError):
    """Hard stop. Not a Strength bounce."""


@dataclass
class BuilderResult:
    outcome: Outcome
    bounce_ids: list[str] = field(default_factory=list)
    package_id: str | None = None
    source_package: str | None = None
    landed_path: str | None = None
    bounce_ticket_path: str | None = None
    bounce_ticket_id: str | None = None
    strength_total: int | None = None
    eligible_for_inbox: bool = False
    feedstock_path: str | None = None
    ticket_id: str | None = None
    npi: str | None = None
    notes: list[str] = field(default_factory=list)
    sent_written: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _rel(path: Path, root: Path | None = None) -> str:
    base = root or repo_root()
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _shown(path: Path | str | None, root: Path | None = None) -> str:
    """Printable path: repo-relative when possible, never an absolute box path.

    Outside the repo (``--out /tmp/x`` or ``FRAUDFORGE_WORKSPACE``) this keeps
    only the last three parts, e.g. ``…/builder_out/human_review/pkg-….md``.
    """
    if path is None or str(path) == "":
        return "(none)"
    raw = Path(str(path))
    if not raw.is_absolute():
        return raw.as_posix()
    base = (root or repo_root()).resolve()
    try:
        return raw.resolve().relative_to(base).as_posix()
    except (ValueError, OSError, RuntimeError):
        pass
    try:
        return raw.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (ValueError, OSError, RuntimeError):
        pass
    return "…/" + "/".join(raw.parts[-3:])


def is_blocked_npi(npi: str | None) -> bool:
    return bool(npi) and str(npi).strip() in BLOCKED_NPIS


def extract_npi(*blobs: Any) -> str | None:
    for blob in blobs:
        if blob is None:
            continue
        text = blob if isinstance(blob, str) else json.dumps(blob, default=str)
        match = NPI_RE.search(text)
        if match:
            return match.group(1)
    return None


def is_buildable_path(path: Path | str, *, root: Path | None = None) -> bool:
    rel = _rel(Path(path), root)
    if rel.startswith("packages/inbox/sent/"):
        return False
    return any(rel.startswith(prefix) for prefix in BUILDABLE_PREFIXES)


def find_draft_for_npi(npi: str, *, root: Path | None = None) -> Path | None:
    base = root or repo_root()
    demo = base / "packages" / "demo"
    if not demo.is_dir():
        return None
    matches = sorted(demo.glob(f"pkg-*-{npi}-v*.md"))
    return matches[0] if matches else None


def next_bounce_id(npi: str | None, ticket_id: str | None = None) -> str:
    if ticket_id and ticket_id.startswith("SYN-") and ticket_id != "SYN-0881":
        digits = "".join(ch for ch in ticket_id if ch.isdigit())
        if digits:
            return f"SYN-3{digits[-3:].zfill(3)}"
    if npi and npi.isdigit():
        return f"SYN-3{npi[-3:]}"
    return "SYN-3999"


def _out_dirs(out: Path) -> tuple[Path, Path]:
    review = out / "human_review"
    hunger = out / "hunger"
    review.mkdir(parents=True, exist_ok=True)
    hunger.mkdir(parents=True, exist_ok=True)
    return review, hunger


REFUSED_OUT_ROOTS = ("packages/inbox", "counsel/inbox")


def refuse_sent_target(out: Path, *, root: Path | None = None) -> None:
    """``--out`` must be a scratch workspace, never a live inbox or a sent dir.

    Refuses anything under ``packages/inbox/`` or ``counsel/inbox/`` (live review,
    send, sent, fix, decline, draft) and any path with a ``sent`` component.
    Symlinks are resolved first, so a link into an inbox is refused too.
    """
    base = (root or repo_root()).resolve()
    try:
        resolved = Path(out).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise BuilderError("package builder --out is not a usable path") from exc
    # Compare case-insensitively (casefold) so packages/INBOX or Counsel/Inbox on
    # a case-insensitive disk is refused the same as the lower-case spelling.
    res_parts, base_parts = resolved.parts, base.parts
    if len(res_parts) >= len(base_parts) and all(
        a.casefold() == b.casefold() for a, b in zip(res_parts, base_parts)
    ):
        rel_parts = res_parts[len(base_parts) :]
    else:
        rel_parts = res_parts
    rel = "/".join(part.casefold() for part in rel_parts)
    if any(part.casefold() == "sent" for part in rel_parts):
        raise BuilderError(
            "package builder never writes a sent/ directory (sent is approver only)"
        )
    for refused in REFUSED_OUT_ROOTS:
        if rel == refused or rel.startswith(refused + "/"):
            raise BuilderError(
                f"package builder never writes under {refused}/ (approver only); "
                "use a scratch --out such as packages/builder_out"
            )


def collect_buildable_pointers(
    ticket: dict[str, Any],
    *,
    root: Path | None = None,
) -> list[Path]:
    base = root or repo_root()
    found: list[Path] = []
    for raw in ticket.get("pointers") or []:
        path = Path(str(raw))
        if not path.is_absolute():
            path = base / path
        if not path.is_file():
            continue
        if is_buildable_path(path, root=base):
            found.append(path)
    return found


def pull_ranked_ticket(
    ticket_dir: Path,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Rank pullable tickets; prefer one with buildable clone-path pointers."""
    tickets = load_tickets(ticket_dir)
    ranked = rank_tickets(tickets, pullable_only=True)
    if not ranked:
        raise BuilderError(
            f"no pullable tickets in {ticket_dir}. Approver writes the next ticket. "
            "Do not browse .db or external data."
        )
    for ticket in ranked:
        if collect_buildable_pointers(ticket, root=root):
            return ticket
    raise BuilderError(
        f"ranked tickets in {ticket_dir} have no buildable clone-path pointers "
        "(packages/demo, packages/fixtures, draft_package). "
        "Not an external data fallback. Not a LEAD vacuum."
    )


def probe_json_file(
    path: Path,
    *,
    explicit_override: bool = False,
    named_by: str | None = None,
) -> FeedstockProbe:
    if not path.is_file():
        raise BuilderError(f"feedstock JSON not found: {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise BuilderError(f"{path} is not a citeable probe object")
    return probe_from_record(
        record,
        explicit_override=explicit_override,
        named_by=named_by,
    )


def resolve_package(
    *,
    explicit: Path | None,
    probe: FeedstockProbe | None,
    pointers: list[Path],
    root: Path | None = None,
) -> Path | None:
    if explicit is not None:
        return explicit
    for path in pointers:
        if path.suffix.lower() == ".md":
            return path
    npi = probe.npi if probe else None
    if npi:
        found = find_draft_for_npi(npi, root=root)
        if found:
            return found
    return None


def _write_bounce_ticket(
    result: StrengthResult,
    *,
    out_hunger: Path,
    ticket_id: str,
    npi: str | None,
    package_path: str,
) -> tuple[dict[str, Any], Path]:
    ticket = bounce_to_hunger(
        result,
        ticket_id=ticket_id,
        subject={"kind": "npi", "id": npi or "0000000000"},
        package_path=package_path,
        created_at="2026-09-06T20:00:00Z",
    )
    dest = out_hunger / f"{ticket_id}.json"
    dest.write_text(json.dumps(ticket, indent=2) + "\n", encoding="utf-8")
    return ticket, dest


def _synthetic_b11_result(npi: str | None, package_id: str | None) -> StrengthResult:
    return StrengthResult(
        total=0,
        pillars={
            "evidence": 0,
            "dates": 0,
            "graph": 0,
            "no_scaffold": 0,
            "provenance": 0,
            "asks": 0,
        },
        bounces=[BOUNCE_B11],
        eligible_for_inbox=False,
        package_id=package_id,
        clerk_triad_present=False,
        recommended_action="fix",
        notes=["B11 feedstock gate: tip-only; no referral package"],
        missing_sections=[],
        scaffold_hits=[],
    )


def run_loop(
    *,
    from_json: Path | None = None,
    ticket_path: Path | None = None,
    pull_dir: Path | None = None,
    package: Path | None = None,
    out: Path | None = None,
    root: Path | None = None,
    explicit_override: bool = False,
    named_by: str | None = None,
) -> BuilderResult:
    """Run one package builder cycle. Writes under ``out`` only. Never writes sent/."""
    base = root or repo_root()
    workspace = out or (base / DEFAULT_OUT)
    refuse_sent_target(workspace, root=base)
    review_dir, hunger_dir = _out_dirs(workspace)
    notes: list[str] = [
        "no send",
        "no external data",
        "no .db",
        f"floor {STRENGTH_FLOOR}",
    ]

    ticket: dict[str, Any] | None = None
    pointers: list[Path] = []
    json_path = from_json

    if ticket_path is not None:
        if not ticket_path.is_file():
            raise BuilderError(f"ticket not found: {ticket_path}")
        payload = json.loads(ticket_path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            raise BuilderError("ticket file must be one ticket object, not a list")
        if not isinstance(payload, dict):
            raise BuilderError(f"{ticket_path} is not a ticket or probe object")
        if "gap_type" in payload:
            validate_ticket(payload)
            ticket = payload
            pointers = collect_buildable_pointers(ticket, root=base)
            notes.append(f"ticket {ticket['id']}")
            if json_path is None:
                for path in pointers:
                    if path.suffix.lower() == ".json":
                        json_path = path
                        break
        elif "lawyer_ready" in payload or "npi" in payload:
            json_path = ticket_path
            notes.append("ticket file treated as citeable probe JSON")
        else:
            raise BuilderError(f"{ticket_path} is not a hunger ticket or feedstock JSON")

    if pull_dir is not None and ticket is None and json_path is None and package is None:
        ticket = pull_ranked_ticket(pull_dir, root=base)
        pointers = collect_buildable_pointers(ticket, root=base)
        notes.append(f"pulled {ticket['id']}")
        for path in pointers:
            if path.suffix.lower() == ".json" and json_path is None:
                json_path = path

    if json_path is None and package is None and ticket is None:
        json_path = base / DEFAULT_READY_JSON
        notes.append("default demo ready JSON")

    probe: FeedstockProbe | None = None
    if json_path is not None:
        probe = probe_json_file(
            json_path,
            explicit_override=explicit_override,
            named_by=named_by,
        )
        notes.append(f"probed {_shown(Path(json_path), base)} path={probe.path}")

    npi = None
    if probe and probe.npi:
        npi = probe.npi
    elif ticket:
        npi = str((ticket.get("subject") or {}).get("id") or "") or None
        if npi and not npi.isdigit():
            npi = extract_npi(ticket)
    if npi is None and package is not None:
        npi = extract_npi(package.name)
    if npi is None:
        npi = extract_npi(json_path.name if json_path else "", *[p.name for p in pointers])

    if is_blocked_npi(npi):
        raise BuilderError(f"NPI {npi} is blocked. Do not rebuild.")

    if probe is not None and probe.path == PATH_TIP_ONLY:
        strength = _synthetic_b11_result(npi, None)
        bounce_id = next_bounce_id(npi, ticket["id"] if ticket else None)
        _ticket, dest = _write_bounce_ticket(
            strength,
            out_hunger=hunger_dir,
            ticket_id=bounce_id,
            npi=npi,
            package_path=_rel(Path(json_path), base) if json_path else "feedstock-probe",
        )
        notes.append("B11 tip-only — no referral package")
        return BuilderResult(
            outcome="bounced",
            bounce_ids=[BOUNCE_B11],
            source_package=None,
            bounce_ticket_path=_rel(dest, base),
            bounce_ticket_id=bounce_id,
            strength_total=0,
            eligible_for_inbox=False,
            feedstock_path=_rel(Path(json_path), base) if json_path else None,
            ticket_id=ticket["id"] if ticket else None,
            npi=npi,
            notes=notes,
            sent_written=False,
        )

    pkg_path = resolve_package(
        explicit=package,
        probe=probe,
        pointers=pointers,
        root=base,
    )
    if pkg_path is None:
        raise BuilderError(
            "referral path is open but no package markdown is bound "
            "(pass --package or point a buildable pkg-*.md). "
            "Package builder does not invent a rebuild and does not open external data."
        )
    if not pkg_path.is_file():
        raise BuilderError(f"package not found: {pkg_path}")
    if not is_buildable_path(pkg_path, root=base):
        raise BuilderError(
            f"{_shown(pkg_path, base)} is not buildable clone-path feedstock. "
            "Live case files stay out of this loop. Not a send."
        )

    scored = score_package(load_package(pkg_path), path=str(pkg_path))
    notes.append(
        f"scored {_shown(pkg_path, base)} total={scored.total} "
        f"eligible={scored.eligible_for_inbox}"
    )

    if scored.eligible_for_inbox and scored.total >= STRENGTH_FLOOR:
        try:
            advance("draft_package", "human_review", scored, actor="clerk")
        except PackageError as exc:
            raise BuilderError(str(exc)) from exc
        dest_name = f"{scored.package_id or pkg_path.stem}.md"
        dest = review_dir / dest_name
        shutil.copy2(pkg_path, dest)
        notes.append(f"landed {_shown(dest, base)}")
        notes.append("still not a send")
        return BuilderResult(
            outcome="landed",
            bounce_ids=[],
            package_id=scored.package_id,
            source_package=_rel(pkg_path, base),
            landed_path=_rel(dest, base),
            strength_total=scored.total,
            eligible_for_inbox=True,
            feedstock_path=_rel(Path(json_path), base) if json_path else None,
            ticket_id=ticket["id"] if ticket else None,
            npi=npi,
            notes=notes,
            sent_written=False,
        )

    bounce_id = next_bounce_id(npi, ticket["id"] if ticket else None)
    _ticket, dest = _write_bounce_ticket(
        scored,
        out_hunger=hunger_dir,
        ticket_id=bounce_id,
        npi=npi or extract_npi(scored.package_id),
        package_path=_rel(pkg_path, base),
    )
    notes.append(f"bounce {', '.join(scored.bounces) or 'B1'} → {_shown(dest, base)}")
    return BuilderResult(
        outcome="bounced",
        bounce_ids=list(scored.bounces),
        package_id=scored.package_id,
        source_package=_rel(pkg_path, base),
        bounce_ticket_path=_rel(dest, base),
        bounce_ticket_id=bounce_id,
        strength_total=scored.total,
        eligible_for_inbox=False,
        feedstock_path=_rel(Path(json_path), base) if json_path else None,
        ticket_id=ticket["id"] if ticket else None,
        npi=npi,
        notes=notes,
        sent_written=False,
    )


def format_result(result: BuilderResult) -> str:
    lines = [
        "package builder loop",
        f"outcome: {result.outcome}",
        f"npi: {result.npi or '(none)'}",
        f"package_id: {result.package_id or '(none)'}",
        f"strength: {result.strength_total if result.strength_total is not None else '(n/a)'} "
        f"/ 100  floor: {STRENGTH_FLOOR}",
        f"eligible_for_inbox: {result.eligible_for_inbox}",
        f"bounces: {', '.join(result.bounce_ids) or '(none)'}",
        f"landed: {_shown(result.landed_path)}",
        f"bounce_ticket: {_shown(result.bounce_ticket_path)}",
        f"sent_written: {result.sent_written}",
        "approver triad remains send | fix | decline. Never implicit send.",
    ]
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines)


def _self_test() -> int:
    import tempfile

    root = repo_root()
    ready = root / DEFAULT_READY_JSON
    bounce = root / DEFAULT_BOUNCE_JSON
    rebuild = root / DEFAULT_DRAFT
    fail_fix = root / "packages" / "fixtures" / "pkg-20260904-0000000992-v1.md"
    live_review = root / "packages" / "inbox" / "human_review"
    live_sent = root / "packages" / "inbox" / "sent"

    if STRENGTH_FLOOR != 70:
        print(f"FAIL STRENGTH_FLOOR {STRENGTH_FLOOR} != 70", file=sys.stderr)
        return 1
    if not ready.is_file() or not bounce.is_file() or not rebuild.is_file():
        print("FAIL Phase 2 demo files missing", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="ff-builder-") as tmp:
        out = Path(tmp) / "builder_out"
        landed = run_loop(from_json=ready, out=out, root=root)
        if landed.outcome != "landed" or not landed.eligible_for_inbox:
            print(f"FAIL ready JSON did not land: {landed}", file=sys.stderr)
            return 1
        if landed.strength_total is None or landed.strength_total < STRENGTH_FLOOR:
            print(f"FAIL landed below floor: {landed.strength_total}", file=sys.stderr)
            return 1
        dest = out / "human_review" / f"{landed.package_id}.md"
        if not dest.is_file():
            print(f"FAIL landed file missing: {dest}", file=sys.stderr)
            return 1
        body = dest.read_text(encoding="utf-8")
        if "List of Excluded Individuals/Entities (LEIE)" not in body:
            print("FAIL landed copy lost LEIE spell-out", file=sys.stderr)
            return 1
        if "RICO" in body:
            print("FAIL landed copy has RICO hedge", file=sys.stderr)
            return 1
        if landed.sent_written:
            print("FAIL package builder wrote sent", file=sys.stderr)
            return 1

        bounced = run_loop(from_json=bounce, out=out, root=root)
        if bounced.outcome != "bounced" or BOUNCE_B11 not in bounced.bounce_ids:
            print(f"FAIL bounce JSON: {bounced}", file=sys.stderr)
            return 1
        if not bounced.bounce_ticket_path:
            print("FAIL bounce ticket path missing", file=sys.stderr)
            return 1
        ticket_file = out / "hunger" / f"{bounced.bounce_ticket_id}.json"
        if not ticket_file.is_file():
            print(f"FAIL bounce ticket not written: {ticket_file}", file=sys.stderr)
            return 1
        ticket = json.loads(ticket_file.read_text(encoding="utf-8"))
        validate_ticket(ticket)
        if ticket["gap_type"] != "package_bounce" or "B11" not in ticket["reason"]:
            print(f"FAIL bounce ticket shape: {ticket}", file=sys.stderr)
            return 1

        failed = run_loop(package=fail_fix, out=out, root=root)
        if failed.outcome != "bounced" or "B3" not in failed.bounce_ids:
            print(f"FAIL fail fixture: {failed}", file=sys.stderr)
            return 1
        if (out / "sent").exists() and any((out / "sent").iterdir()):
            print("FAIL builder_out/sent is not empty", file=sys.stderr)
            return 1

        try:
            run_loop(from_json=ready, out=live_sent, root=root)
            print("FAIL package builder accepted sent/ as --out", file=sys.stderr)
            return 1
        except BuilderError:
            pass

    extras = [p for p in live_review.glob("*.md") if p.name != "README.md"]
    if extras:
        print(f"FAIL live human_review polluted: {extras}", file=sys.stderr)
        return 1
    sent_extras = [p for p in live_sent.glob("*") if p.name != "README.md"]
    if sent_extras:
        print(f"FAIL live sent/ polluted: {sent_extras}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="ff-builder-pull-") as pull_tmp:
        pulled = run_loop(
            pull_dir=root / DEFAULT_TICKET_DIR,
            out=Path(pull_tmp) / "builder_out",
            root=root,
        )
        if pulled.outcome != "landed":
            print(f"FAIL --pull demo tickets did not land: {pulled}", file=sys.stderr)
            return 1

    print(format_result(landed))
    print("---")
    print(format_result(bounced))
    print(f"self-test ok (package builder loop; floor {STRENGTH_FLOOR}; sent_written=false)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "One-command package builder loop: ticket or demo JSON → feedstock probe → "
            "Strength → human_review or bounce ticket. No send. No external data. No .db."
        )
    )
    parser.add_argument(
        "--from-json",
        dest="from_json",
        help="Citeable feedstock JSON (Phase 2 demo or package builder probe record)",
    )
    parser.add_argument(
        "--ticket",
        help="One hunger ticket JSON (buildable pointers only)",
    )
    parser.add_argument(
        "--pull",
        nargs="?",
        const=str(DEFAULT_TICKET_DIR),
        help=(
            "Rank and pull a buildable ticket. Default: packages/demo/tickets. "
            "Does not read a private case inventory."
        ),
    )
    parser.add_argument(
        "--package",
        help="Package markdown to score (must be buildable clone-path feedstock)",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help="Workspace for human_review / hunger outputs (default: packages/builder_out)",
    )
    parser.add_argument(
        "--approver-override",
        dest="explicit_override",
        action="store_true",
        help="Explicit approver override; still requires --named-by approver",
    )
    parser.add_argument("--named-by", default=None, help="Override name (approver)")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print BuilderResult as JSON",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Package builder ready JSON (land) and bounce JSON (B11 ticket). No live inbox write.",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        result = run_loop(
            from_json=Path(args.from_json) if args.from_json else None,
            ticket_path=Path(args.ticket) if args.ticket else None,
            pull_dir=Path(args.pull) if args.pull else None,
            package=Path(args.package) if args.package else None,
            out=Path(args.out),
            explicit_override=args.explicit_override,
            named_by=args.named_by,
        )
    except BuilderError as exc:
        print(f"package builder error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(format_result(result))

    if result.sent_written:
        print("FAIL: package builder wrote sent/", file=sys.stderr)
        return 1
    if result.outcome == "landed":
        return 0
    if result.outcome == "bounced":
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
