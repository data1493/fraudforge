"""Strength v1 scorer + bounce / state machine. Offline. No external data. No .db.

Checklist only — integer pillar points from PACKAGE_SPEC.md. No extra credit.
No invented fraud %, dollars, users, or live-engine scores.

Usage (from repo root):

    python -m packages.strength packages/fixtures/pkg-20260904-0000000991-v1.md
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from packages.feedstock_gate import BOUNCE_B11, PATH_TIP_ONLY, gate_from_package_text

SPEC_DOC = "packages/TEMPLATE.md"
HYGIENE_DOC = "hunger/SCHEMA.md"
DATA_MAP_DOC = "packages/TEMPLATE.md"

STRENGTH_FLOOR = 70

PILLAR_MAX: dict[str, int] = {
    "evidence": 25,
    "dates": 15,
    "graph": 15,
    "no_scaffold": 20,
    "provenance": 15,
    "asks": 10,
}

STATES = (
    "collecting",
    "draft_package",
    "human_review",
    "approved_hold",
    "sent",
)

# The clerk (actor="clerk", via the package builder) may walk
# collecting → draft_package → human_review.
# approved_hold and sent are approver-only (Gate 2 / Gate 7).
BUILDER_ADVANCE = {
    "collecting": frozenset({"draft_package"}),
    "draft_package": frozenset({"human_review"}),
    "human_review": frozenset({"draft_package"}),  # approver `fix` re-enters package builder
    "approved_hold": frozenset(),
    "sent": frozenset(),
}
APPROVER_ONLY_TARGETS = frozenset({"approved_hold", "sent"})

REQUIRED_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cover", ("cover",)),
    ("theory", ("one-paragraph theory", "one paragraph theory")),
    ("roster", ("subject roster",)),
    ("exhibit", ("dated billing exhibit", "billing exhibit")),
    ("graph", ("graph / control", "graph/control")),
    ("enforcement", ("public-record / enforcement", "enforcement audit")),
    ("provenance", ("provenance banner",)),
    ("asks", ("asks",)),
    ("not_claiming", ("what we are not claiming",)),
    ("appendix", ("appendix",)),
)

SCAFFOLD_PATTERNS = (
    re.compile(r"\bTODO\b", re.IGNORECASE),
    re.compile(r"\bTBD\b", re.IGNORECASE),
    re.compile(r"XX\.X%"),
    re.compile(r"\[amount\]", re.IGNORECASE),
    re.compile(r"\blorem\b", re.IGNORECASE),
    re.compile(r"Pending drill-down", re.IGNORECASE),
    re.compile(r"\{\{"),
    re.compile(r"\}\}"),
)

YEAR_MONTH_RE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])\b")
ISO_DATE_RE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")
PKG_ID_RE = re.compile(r"pkg-\d{8}-[A-Za-z0-9_-]+-v\d+")
TRIAD_RE = re.compile(r"send\s*\|\s*fix\s*\|\s*decline", re.IGNORECASE)
DOLLAR_RE = re.compile(r"\$\s*[\d,]+")
RANK_RE = re.compile(r"\b(percentile|rank\s*#?\s*\d+)\b", re.IGNORECASE)
PROGRAM_TAG_RE = re.compile(
    r"\b(Medi-Cal|Medicare|CMS quality|Medicaid)\b"
)
CITE_PATH_RE = re.compile(
    r"(packages/fixtures/|packages/demo/)"
)
CODE_RE = re.compile(r"\b(0650|0659|T1019|HCPCS|revenue code)\b", re.IGNORECASE)
COUNT_RE = re.compile(
    r"\b\d+\s+(claim|claims|month|months|row|rows)\b", re.IGNORECASE
)
EXTERNAL_MARKERS = ("/path/to/external-data",)
SEND_CLAIM_RE = re.compile(
    r"\b(ready to (send|file)|already sent|sent to counsel|courtesy copy)\b",
    re.IGNORECASE,
)
CONTACT_RE = re.compile(
    r"\b(call the defendant|email counsel|please call|wire the|"
    r"contact the (lawyer|attorney|defendant)|send this to|"
    r"file (this|it) with)\b",
    re.IGNORECASE,
)
COMMERCIAL_RE = re.compile(
    r"\b(our users|\bARR\b|we sold a package|sold this package|"
    r"our valuation|claimed first sale)\b",
    re.IGNORECASE,
)
VAGUE_TIME_RE = re.compile(r"\b(recently|ongoing)\b", re.IGNORECASE)
LAST_SEEN_RE = re.compile(
    r"\b(last[- ]?(paid|seen)(?:\s+month)?|through 20\d{2}-\d{2})\b",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$", re.MULTILINE)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
NUMBERED_ASK_RE = re.compile(r"^\s*1[\.\)]\s+\S", re.MULTILINE)
SHAP_ATTACHED_RE = re.compile(
    r"\bshap_\w+|unstripped SHAP|SHAP dump|SHAP values\b", re.IGNORECASE
)
SHAP_NOT_ATTACHED_RE = re.compile(
    r"SHAP.{0,60}not attached", re.IGNORECASE
)
EXTERNAL_NOT_ATTACHED_RE = re.compile(
    r"(external(?: data)? is not attached|no external(?: data)? extract is attached)",
    re.IGNORECASE,
)
ONE_LINER_RE = re.compile(r"Fixture data only")
PHI_RE = re.compile(
    r"\b(SSN|social security|beneficiary name|patient name|DOB:)\b",
    re.IGNORECASE,
)
CLOSURE_CLAIM_RE = re.compile(
    r"\b(charged with|indicted|convicted|this file is closed)\b", re.IGNORECASE
)
INSTRUMENT_RE = re.compile(
    r"\b(DOJ|OIG|LEIE|MFCU|state AG|revocation|settlement|CIA)\b"
)
CONNECTED_SOMEHOW_RE = re.compile(
    r"(?<!not )connected somehow|(?<!not )(?<!no )unnamed .{0,30}network",
    re.IGNORECASE,
)
PROVEN_RE = re.compile(r"\bproven\b", re.IGNORECASE)
INFERRED_RE = re.compile(r"\binferred\b", re.IGNORECASE)
NEGATIVE_GRAPH_RE = re.compile(
    r"does\s+(?:\*\*)?not(?:\*\*)?\s+prove|do not prove|not prove intent|"
    r"does not show intent",
    re.IGNORECASE,
)
GRAPH_LINK_RE = re.compile(
    r"\b(singleton|search log|SOS|authorized official|incorporator|"
    r"PECOS|person_id|suite|agent)\b",
    re.IGNORECASE,
)
HOSPICE_RE = re.compile(r"\b(hospice|GIP|0659|0650)\b", re.IGNORECASE)
ML_SIGNAL_RE = re.compile(
    r"\b(sML|ML probability|pipeline \(rule|v28-hospice)\b", re.IGNORECASE
)
# Non-ML dual-signal family. Live-discharge
# rebuilds cite GIP % / pure-GIP / CMS late / HCI, often without
# the literal string "GIP tier". Code 0659 or the word GIP alone
# is the hospice marker, not this family.
GIP_QUALITY_RE = re.compile(
    r"(?:"
    r"GIP(?:-WL)?\s*Tier|"
    r"watchlist\s+tier|"
    r"GIP\s+tier|"
    r"GIP\s*%|"
    r"GIP\s+ratio|"
    r"GIP\s+share|"
    r"GIP\s+percent|"
    r"\d+(?:\.\d+)?%\s+GIP|"
    r"GIP\s+\d+(?:\.\d+)?%|"
    r"pure[- ]GIP|"
    r"(?:late\s+)?live\s+discharge|"
    r"CMS\s+late|"
    r"\bHCI\b"
    r")",
    re.IGNORECASE,
)
GIP_TIER_RE = GIP_QUALITY_RE  # back-compat alias; prefer GIP_QUALITY_RE
PLEASE_ADVISE_RE = re.compile(r"please advise", re.IGNORECASE)
DATABASE_SAYS_RE = re.compile(r"the database says", re.IGNORECASE)
DRAFT_BANNER_RE = re.compile(r"DRAFT\s+[—-]+\s+APPROVER REVIEW")
STRENGTH_TABLE_RE = re.compile(
    r"\|\s*Evidence\s*\|.+\|\s*Dates\s*\|",
    re.IGNORECASE | re.DOTALL,
)


class PackageError(ValueError):
    """Package text fails a package builder rule before scoring can finish."""


@dataclass
class StrengthResult:
    total: int
    pillars: dict[str, int]
    bounces: list[str]
    eligible_for_inbox: bool
    package_id: str | None
    clerk_triad_present: bool
    recommended_action: str
    notes: list[str] = field(default_factory=list)
    missing_sections: list[str] = field(default_factory=list)
    scaffold_hits: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def display_path(path: str | Path) -> str:
    """Path safe to print or serve: repo-relative, else just the file name.

    Never returns an absolute filesystem path (no box / home / temp dirs).
    """
    raw = Path(str(path))
    if not raw.is_absolute():
        return raw.as_posix()
    root = Path(__file__).resolve().parents[1]
    try:
        return raw.resolve().relative_to(root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return raw.name


def _strip_comments(text: str) -> str:
    return HTML_COMMENT_RE.sub("", text)


def _norm_heading(title: str) -> str:
    cleaned = re.sub(r"^\d+\.?\s*", "", title.strip().lower())
    cleaned = cleaned.replace("**", "").strip(" :")
    return cleaned


def split_sections(text: str) -> dict[str, str]:
    """Map required-section keys to heading bodies (first match wins)."""
    found: dict[str, str] = {}
    matches = list(HEADING_RE.finditer(text))
    for index, match in enumerate(matches):
        title = _norm_heading(match.group(2))
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        for key, aliases in REQUIRED_SECTIONS:
            if key in found:
                continue
            if any(title == alias or title.startswith(alias) for alias in aliases):
                found[key] = body
                break
    return found


def _section_empty(body: str) -> bool:
    cleaned = _strip_comments(body).strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    instruction_only = (
        "clerk fills" in lowered
        or "clerk writes" in lowered
        or "package builder template" in lowered
    )
    return instruction_only and len(cleaned) < 240


def find_scaffold(text: str) -> list[str]:
    hits: list[str] = []
    for pattern in SCAFFOLD_PATTERNS:
        match = pattern.search(text)
        if match:
            hits.append(match.group(0))
    return hits


def _score_no_scaffold(text: str, sections: dict[str, str]) -> tuple[int, list[str]]:
    hits = find_scaffold(text)
    if hits:
        return 0, hits
    for key, _aliases in REQUIRED_SECTIONS:
        body = sections.get(key, "")
        if key not in sections or _section_empty(body):
            hits.append(f"empty:{key}")
    if hits:
        return 0, hits
    return 20, []


def _score_evidence(text: str, sections: dict[str, str]) -> int:
    exhibit = sections.get("exhibit", "")
    points = 0
    if exhibit and not _section_empty(exhibit):
        points += 6
    window = YEAR_MONTH_RE.findall(exhibit or text)
    if len({f"{y}-{m}" for y, m in window}) >= 2:
        points += 5
    if CODE_RE.search(exhibit or text):
        points += 4
    if DOLLAR_RE.search(exhibit or text) and COUNT_RE.search(exhibit or text):
        points += 5
    if CITE_PATH_RE.search(exhibit or text):
        points += 5
    if points > 25:
        points = 25
    theory_only = points <= 6 and not DOLLAR_RE.search(exhibit or "")
    one_ml = bool(re.search(r"\bML\b", text)) and not GIP_QUALITY_RE.search(text)
    if theory_only or (one_ml and not DOLLAR_RE.search(exhibit or "")):
        points = min(points, 10)
    return points


def _score_dates(text: str, sections: dict[str, str]) -> int:
    exhibit = sections.get("exhibit", "")
    cover = sections.get("cover", "")
    if VAGUE_TIME_RE.search(text) and not LAST_SEEN_RE.search(text):
        if len(YEAR_MONTH_RE.findall(exhibit)) < 2:
            return 0
    points = 0
    if ISO_DATE_RE.search(cover or text):
        points += 3
    months = {f"{y}-{m}" for y, m in YEAR_MONTH_RE.findall(exhibit or text)}
    if len(months) >= 2:
        points += 8
    extra = LAST_SEEN_RE.search(text) or re.search(
        r"\b(enroll(?:ed|ment)|SOS|LEIE|DOJ).{0,40}20\d{2}-\d{2}",
        text,
        re.IGNORECASE,
    )
    if extra:
        points += 4
    return min(points, 15)


def _score_graph(text: str, sections: dict[str, str]) -> int:
    graph = sections.get("graph", "") or ""
    blob = graph or text
    if CONNECTED_SOMEHOW_RE.search(blob):
        return 0
    points = 0
    if PROVEN_RE.search(blob) and INFERRED_RE.search(blob):
        points += 5
    if NEGATIVE_GRAPH_RE.search(blob):
        points += 5
    if GRAPH_LINK_RE.search(blob):
        points += 5
    return min(points, 15)


def _score_provenance(text: str) -> tuple[int, bool]:
    """Return (points, untagged_dollar_or_rank)."""
    has_money = bool(DOLLAR_RE.search(text) or RANK_RE.search(text))
    has_tag = bool(PROGRAM_TAG_RE.search(text))
    if has_money and not has_tag:
        return 0, True
    if DATABASE_SAYS_RE.search(text):
        return 0, False
    points = 0
    if ONE_LINER_RE.search(text):
        points += 5
    if EXTERNAL_NOT_ATTACHED_RE.search(text) and SHAP_NOT_ATTACHED_RE.search(text):
        points += 5
    if has_tag:
        points += 5
    return min(points, 15), False


def _score_asks(text: str, sections: dict[str, str]) -> tuple[int, bool]:
    """Return (points, triad_present)."""
    asks = sections.get("asks", "") or ""
    triad = bool(TRIAD_RE.search(text))
    numbered = bool(NUMBERED_ASK_RE.search(asks or text))
    if CONTACT_RE.search(asks or text):
        return 0, triad
    if PLEASE_ADVISE_RE.search(asks) and not numbered:
        return 0, triad
    if not numbered and not triad:
        return 0, False
    points = 0
    if triad:
        points += 4
    if numbered:
        points += 6
    return min(points, 10), triad


def _not_claiming_body(sections: dict[str, str]) -> str:
    return sections.get("not_claiming", "")


def _collect_bounces(
    *,
    total: int,
    pillars: dict[str, int],
    text: str,
    sections: dict[str, str],
    missing: list[str],
    scaffold_hits: list[str],
    untagged: bool,
) -> list[str]:
    bounces: list[str] = []
    if total < STRENGTH_FLOOR:
        bounces.append("B1")
    if missing:
        bounces.append("B2")
    if scaffold_hits:
        bounces.append("B3")
    if untagged:
        bounces.append("B4")
    hospice = bool(HOSPICE_RE.search(text))
    has_ml = bool(ML_SIGNAL_RE.search(text))
    has_gip_quality = bool(GIP_QUALITY_RE.search(text))
    if hospice and (has_ml ^ has_gip_quality):
        bounces.append("B5")
    if any(marker in text for marker in EXTERNAL_MARKERS) or PHI_RE.search(text):
        bounces.append("B6")
    if SHAP_ATTACHED_RE.search(text) and not SHAP_NOT_ATTACHED_RE.search(text):
        bounces.append("B6")
    if CONTACT_RE.search(sections.get("asks", "") or text):
        bounces.append("B7")
    if CLOSURE_CLAIM_RE.search(text) and not INSTRUMENT_RE.search(text):
        bounces.append("B8")
    if SEND_CLAIM_RE.search(text):
        bounces.append("B9")
    commercial_blob = text
    not_claiming = _not_claiming_body(sections)
    if not_claiming:
        commercial_blob = text.replace(not_claiming, "")
    if COMMERCIAL_RE.search(commercial_blob):
        bounces.append("B10")
    # B11: offline Cover must cite lawyer_ready=1 or approver override.
    # Live --db probe is packages.feedstock_gate (no external data default).
    feedstock = gate_from_package_text(text)
    if feedstock.path == PATH_TIP_ONLY:
        bounces.append(BOUNCE_B11)
    # Dedup, keep PACKAGE_SPEC order.
    order = [f"B{n}" for n in range(1, 12)]
    return [code for code in order if code in set(bounces)]


def _recommended_action(bounces: list[str], total: int) -> str:
    if any(code in bounces for code in ("B6", "B8", "B10")):
        return "decline"
    if bounces or total < STRENGTH_FLOOR:
        return "fix"
    return "hold"  # inbox-eligible; approver chooses send | fix | decline. Never implicit send.


def score_package(text: str, *, path: str | None = None) -> StrengthResult:
    """Score one package markdown body. Does not read .db or external data."""
    if "PACKAGE TEMPLATE" in text:
        return StrengthResult(
            total=0,
            pillars={name: 0 for name in PILLAR_MAX},
            bounces=["B2", "B3"],
            eligible_for_inbox=False,
            package_id=None,
            clerk_triad_present=bool(TRIAD_RE.search(text)),
            recommended_action="fix",
            notes=["PACKAGE TEMPLATE is not a package; do not copy into human_review."],
            missing_sections=[key for key, _ in REQUIRED_SECTIONS],
            scaffold_hits=["PACKAGE TEMPLATE"],
        )

    sections = split_sections(text)
    missing = [
        key for key, _aliases in REQUIRED_SECTIONS if key not in sections or _section_empty(sections.get(key, ""))
    ]
    # Cover completeness is B2 (package builder review 042e9aea) — not a note-only miss.
    if not DRAFT_BANNER_RE.search(text):
        missing.append("cover_draft_banner")
    if not STRENGTH_TABLE_RE.search(text):
        missing.append("cover_strength_table")
    no_scaffold, scaffold_hits = _score_no_scaffold(text, sections)
    evidence = _score_evidence(text, sections)
    dates = _score_dates(text, sections)
    graph = _score_graph(text, sections)
    provenance, untagged = _score_provenance(text)
    asks, triad = _score_asks(text, sections)

    pillars = {
        "evidence": evidence,
        "dates": dates,
        "graph": graph,
        "no_scaffold": no_scaffold,
        "provenance": provenance,
        "asks": asks,
    }
    total = sum(pillars.values())
    bounces = _collect_bounces(
        total=total,
        pillars=pillars,
        text=text,
        sections=sections,
        missing=missing,
        scaffold_hits=scaffold_hits,
        untagged=untagged,
    )
    package_id = None
    match = PKG_ID_RE.search(text)
    if match:
        package_id = match.group(0)

    notes: list[str] = []
    if path:
        notes.append(f"scored_path={display_path(path)}")
    if "cover_draft_banner" in missing:
        notes.append("Cover missing DRAFT — APPROVER REVIEW")
    if not triad:
        notes.append("Cover triad send | fix | decline missing")
    if "cover_strength_table" in missing:
        notes.append("Cover Strength table missing (Evidence/Dates columns)")
    if BOUNCE_B11 in bounces:
        notes.append(
            "B11 feedstock gate: Cover must cite lawyer_ready=1 or approver override"
        )

    # Any bounce (including B1 floor miss / B3 scaffold) keeps the draft out of inbox.
    eligible = total >= STRENGTH_FLOOR and not bounces and no_scaffold == 20

    return StrengthResult(
        total=total,
        pillars=pillars,
        bounces=bounces,
        eligible_for_inbox=eligible,
        package_id=package_id,
        clerk_triad_present=triad,
        recommended_action=_recommended_action(bounces, total),
        notes=notes,
        missing_sections=missing,
        scaffold_hits=scaffold_hits,
    )


def load_package(path: Path | str) -> str:
    return Path(path).read_text(encoding="utf-8")


def bounce_to_hunger(
    result: StrengthResult,
    *,
    ticket_id: str,
    subject: dict[str, str],
    package_path: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Build a package_bounce hunger ticket. Does not write the live queue."""
    from hunger.ranker import validate_ticket

    stamp = created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    bounce = ", ".join(result.bounces) if result.bounces else "B1"
    deficits = ", ".join(
        f"{name} {value}/{PILLAR_MAX[name]}"
        for name, value in result.pillars.items()
        if value < PILLAR_MAX[name]
    )
    pkg = result.package_id or "pkg-unknown"
    reason = (
        f"{bounce} — strength {result.total} below floor {STRENGTH_FLOOR} "
        f"or bounce rule. Pillar deficits: {deficits or 'none (decline/rule)'}. "
        f"Package {pkg}. LEAD is not send."
    )
    if result.scaffold_hits:
        reason += f" Scaffold: {result.scaffold_hits[0]!r}."
    ticket = {
        "id": ticket_id,
        "gap_type": "package_bounce",
        "subject": subject,
        "pointers": [package_path, SPEC_DOC],
        "pull_bound": f"{SPEC_DOC} bounce {bounce}; {package_path}",
        "priority_score": None,
        "rank": None,
        "reason": reason,
        "status": "open",
        "owner": None,
        "created_at": stamp,
        "updated_at": stamp,
        "last_attempt": None,
        "evidence_hint": f"{HYGIENE_DOC} package_bounce; {SPEC_DOC} {bounce}",
    }
    validate_ticket(ticket)
    return ticket


def can_advance(
    current: str,
    target: str,
    result: StrengthResult,
    *,
    actor: str,
) -> tuple[bool, str]:
    """Return (ok, reason). Package builder never writes `sent`. Approver is the valve."""
    if current not in STATES or target not in STATES:
        return False, f"unknown state {current!r} → {target!r}"
    if current == target:
        return True, "already there"
    actor_l = actor.strip().lower()
    if target in APPROVER_ONLY_TARGETS and actor_l != "approver":
        return False, "approved_hold and sent are approver only (Gate 2 / Gate 7)"
    if target == "sent" and actor_l != "approver":
        return False, "sent is approver only"
    if actor_l != "approver" and target not in BUILDER_ADVANCE.get(current, ()):
        return False, f"package builder cannot {current} → {target}"
    if target == "human_review":
        if not result.eligible_for_inbox:
            return False, "bounce_to_hunger: score < 70 or bounce rule (not inbox)"
        if result.total < STRENGTH_FLOOR:
            return False, "strength floor 70"
        if result.pillars["no_scaffold"] != 20:
            return False, "scaffold leakage"
    return True, "ok"


def advance(
    current: str,
    target: str,
    result: StrengthResult,
    *,
    actor: str,
) -> str:
    ok, reason = can_advance(current, target, result, actor=actor)
    if not ok:
        raise PackageError(reason)
    return target


def format_score(result: StrengthResult) -> str:
    lines = [
        f"package_id: {result.package_id or '(none)'}",
        f"total: {result.total} / 100  floor: {STRENGTH_FLOOR}",
        f"eligible_for_inbox: {result.eligible_for_inbox}",
        f"bounces: {', '.join(result.bounces) or '(none)'}",
        f"recommended_action: {result.recommended_action}  "
        "(approver triad remains send | fix | decline; never implicit send)",
        "",
        f"{'pillar':<14} {'pts':>4} {'max':>4}",
    ]
    for name, value in result.pillars.items():
        lines.append(f"{name:<14} {value:>4} {PILLAR_MAX[name]:>4}")
    if result.missing_sections:
        lines.append(f"missing_sections: {', '.join(result.missing_sections)}")
    if result.scaffold_hits:
        lines.append(f"scaffold_hits: {result.scaffold_hits}")
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines)


def _self_test() -> int:
    if STRENGTH_FLOOR != 70:
        print(f"FAIL STRENGTH_FLOOR {STRENGTH_FLOOR} != 70", file=sys.stderr)
        return 1
    if sum(PILLAR_MAX.values()) != 100:
        print("FAIL pillar max != 100", file=sys.stderr)
        return 1

    root = Path(__file__).resolve().parent
    pass_path = root / "fixtures" / "pkg-20260904-0000000991-v1.md"
    fail_path = root / "fixtures" / "pkg-20260904-0000000992-v1.md"
    rebuild_path = root / "demo" / "pkg-20260906-0000000881-v1.md"
    passed = score_package(load_package(pass_path), path=str(pass_path))
    failed = score_package(load_package(fail_path), path=str(fail_path))
    rebuild = score_package(load_package(rebuild_path), path=str(rebuild_path))

    if rebuild.total < STRENGTH_FLOOR or not rebuild.eligible_for_inbox:
        print(
            f"FAIL review-class rebuild {rebuild.total} "
            f"eligible={rebuild.eligible_for_inbox}",
            file=sys.stderr,
        )
        print(format_score(rebuild), file=sys.stderr)
        return 1
    if rebuild.bounces:
        print(f"FAIL rebuild bounces {rebuild.bounces}", file=sys.stderr)
        return 1

    if passed.total < STRENGTH_FLOOR or not passed.eligible_for_inbox:
        print(f"FAIL pass fixture {passed.total} eligible={passed.eligible_for_inbox}", file=sys.stderr)
        print(format_score(passed), file=sys.stderr)
        return 1
    if failed.total >= STRENGTH_FLOOR or failed.eligible_for_inbox:
        print(f"FAIL fail fixture scored {failed.total} eligible={failed.eligible_for_inbox}", file=sys.stderr)
        return 1
    if "B3" not in failed.bounces or failed.pillars["no_scaffold"] != 0:
        print(f"FAIL fail fixture missing B3 / scaffold 0: {failed.bounces}", file=sys.stderr)
        return 1

    ticket = bounce_to_hunger(
        failed,
        ticket_id="SYN-0092",
        subject={"kind": "npi", "id": "0000000992"},
        package_path="packages/fixtures/pkg-20260904-0000000992-v1.md",
        created_at="2026-09-04T00:00:00Z",
    )
    if ticket["gap_type"] != "package_bounce":
        print("FAIL bounce ticket type", file=sys.stderr)
        return 1

    try:
        advance("draft_package", "human_review", failed, actor="clerk")
        print("FAIL scaffold package entered human_review", file=sys.stderr)
        return 1
    except PackageError:
        pass

    try:
        advance("human_review", "sent", passed, actor="clerk")
        print("FAIL package builder wrote sent", file=sys.stderr)
        return 1
    except PackageError:
        pass

    print(format_score(passed))
    print("---")
    print(format_score(failed))
    print("---")
    print(format_score(rebuild))
    print(f"self-test ok (strength floor {STRENGTH_FLOOR})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Score a counsel package (offline; no external data; no .db)."
    )
    parser.add_argument(
        "path",
        nargs="?",
        default="packages/fixtures/pkg-20260904-0000000991-v1.md",
        help="Package markdown path",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Score pass/fail fixtures and assert floor + bounce rules",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print StrengthResult as JSON",
    )
    parser.add_argument(
        "--bounce-ticket",
        metavar="SYN-NNNN",
        help="Print a package_bounce hunger ticket JSON for this score",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    path = Path(args.path)
    result = score_package(load_package(path), path=str(path))
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(format_score(result))
        if not result.eligible_for_inbox:
            print(
                "\nbounce_to_hunger: do not copy this file into "
                "packages/inbox/human_review/. the package builder or Scout opens a "
                "package_bounce ticket (B-id + pillar deficits).",
                file=sys.stderr,
            )
    if args.bounce_ticket:
        subject_id = "0000000000"
        if result.package_id:
            parts = result.package_id.split("-")
            if len(parts) >= 3:
                subject_id = parts[2]
        ticket = bounce_to_hunger(
            result,
            ticket_id=args.bounce_ticket,
            subject={"kind": "npi", "id": subject_id},
            package_path=str(path),
        )
        print(json.dumps(ticket, indent=2))
    return 0 if result.eligible_for_inbox or args.bounce_ticket else 1


if __name__ == "__main__":
    raise SystemExit(main())
