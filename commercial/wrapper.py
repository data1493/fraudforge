"""Phase 5 — commercial wrapper. Offline. No external data. No .db. No send.

Prints the buyer paragraph, what the MIT git tree licenses, what it does
not include (external data / ``.db`` / PHI), and what a named Data desk extract is.

Phase 6 first dollar and Phase 7 UI are not this module.

Usage (from repo root)::

    python -m commercial.wrapper
    python -m commercial.wrapper --self-test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SURFACE_DOC = "commercial/README.md"
LICENSE_DOC = "LICENSE"
CHANGELOG_DOC = ""

# There is no send path in this module.
AUTO_SEND = False
HAS_SEND_BUTTON = False

BLOCKED_NPIS = frozenset()

EXTERNAL_MARKERS = ("/path/to/external-data",)

# Recitable one paragraph. Exit check: detection IP + package builder + gates
# vs lawyer network / claim warehouse / user census.
BUYER_PARAGRAPH = (
    'FraudForge packages healthcare billing leads for human review. It scores a draft and stops until a person gives explicit approval. You are not buying a lawyer network, a claim warehouse, or a user census. The MIT license covers the software in this git tree. Government data files, claim databases, protected health information, and model weights are not included. Packages sold = 0. A high score is a lead for review, not a finding and not a send. This wrapper has no send button.'
)

# Honest tiles. Counts that are not in this clone stay 0 or UNKNOWN.
TILES: dict[str, int | str] = {
    "people_graph_size": "UNKNOWN",
    "escalate_markdown": 0,
    "closure_markdown": 0,
    "human_review_live": 0,
    "packages_sold": 0,
    "model_eval_trend": "UNKNOWN",
    "arr": "UNKNOWN",
    "users": "UNKNOWN",
    "valuation": "UNKNOWN",
    "counsel_sent": 0,
    "transmissions": 0,
}

LICENSE_VS_QUICKSTART = (
    "The MIT license covers the software in this git tree. "
    "Government data files and model weights are not included. "
    "Start with python -m commercial.wrapper."
)

SNAPSHOT_CAVEAT = (
    "Case-file counts are not in this clone. Do not invent them."
)

LICENSED_FROM_GIT = (
    "packages/",
    "hunger/",
    "counsel/",
    "retrain/",
    "commercial/",
    "ui/",
    "scripts/leak_check.py",
)

NOT_IN_CLONE = (
    "Tokenized claim databases (external data / *.db / PHI)",
    "Production model weights (*.pkl / GraphSAGE)",
    "A live counsel book or lawyer network",
    "A Medi-Cal or Medicare claim warehouse",
    "A people-graph census or user census",
    "Send capability (AUTO_SEND=false; no send button)",
    "A sold package, ARR, users, or a valuation",
)

GIT_VS_EXPORT = (
    ("packages/", "Yes (MIT git)", "n/a"),
    ("hunger/", "Yes (MIT git)", "n/a"),
    ("counsel/", "Yes (MIT git)", "n/a"),
    ("retrain/", "Yes (MIT git)", "n/a"),
    ("commercial/", "Yes (MIT git)", "n/a"),
    ("ui/", "Yes (MIT git)", "n/a"),
    ("scripts/leak_check.py", "Yes (MIT git)", "n/a"),
    ("Tokenized claim DB / people graph", "No — UNKNOWN", "After named approver OK"),
    ("Production model weights", "No — UNKNOWN", "After named approver OK"),
    ("PHI / external data listing", "Never", "Never"),
    ("Lawyer network / send button", "No", "No"),
)


@dataclass
class WrapperReport:
    human_date: str
    buyer_paragraph: str
    packages_sold: int
    score_is_send: bool
    has_send_button: bool
    auto_send: bool
    tiles: dict[str, int | str]
    licensed_from_git: list[str]
    not_in_clone: list[str]
    blocked_npis: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class WrapperError(ValueError):
    """Hard stop. Not a commercial claim."""


def repo_root() -> Path:
    here = Path(__file__).resolve().parent
    return here.parent


def sold_row_in_changelog(text: str) -> bool:
    """True only if approver recorded a dated sold-package row."""
    if re.search(r"sold-package row", text, re.I) and re.search(
        r"packages sold = \*\*0\*\*|packages sold remain 0|Packages sold = 0",
        text,
        re.I,
    ):
        # Mentions of the *future* row while sold is still 0 are not a sale.
        if re.search(
            r"(?im)^.*sold-package.*\n(?:.*\n){0,8}.*\b(pkg-\d{8}-\d{10}|sale recorded|first sold package recorded)\b",
            text,
        ):
            return True
        return False
    return bool(
        re.search(
            r"(?im)^#+ .*\bsold\b.*\n(?:.*\n){0,12}.*\b(pkg-\d{8}-\d{10}|packages sold = \*\*[1-9])",
            text,
        )
    )


def build_report(root: Path | None = None) -> WrapperReport:
    root = root or repo_root()
    changelog_path = root / CHANGELOG_DOC
    if changelog_path.is_file():
        changelog = changelog_path.read_text(encoding="utf-8")
        if sold_row_in_changelog(changelog):
            raise WrapperError(
                "Changelog has a sold-package row. "
                "This wrapper must not invent or land a sale."
            )
    tiles = dict(TILES)
    tiles["packages_sold"] = 0
    return WrapperReport(
        human_date="",
        buyer_paragraph=BUYER_PARAGRAPH,
        packages_sold=0,
        score_is_send=False,
        has_send_button=HAS_SEND_BUTTON,
        auto_send=AUTO_SEND,
        tiles=tiles,
        licensed_from_git=list(LICENSED_FROM_GIT),
        not_in_clone=list(NOT_IN_CLONE),
        blocked_npis=sorted(BLOCKED_NPIS),
    )


def format_report(report: WrapperReport) -> str:
    lines = [
        "FraudForge commercial wrapper",
        "",
        "BANNER",
        "------",
        LICENSE_VS_QUICKSTART,
        SNAPSHOT_CAVEAT,
        "",
        "Buyer paragraph",
        "---------------",
        report.buyer_paragraph,
        "",
        "Licensed from git (MIT)",
        "-----------------------",
    ]
    lines.extend(f"- {row}" for row in report.licensed_from_git)
    lines.extend(["", "Not in the clone", "----------------"])
    lines.extend(f"- {row}" for row in report.not_in_clone)
    lines.extend(
        [
            "",
            "Git clone vs named Data desk extract",
            "--------------------------------",
            f"{'Surface':<36} {'Git clone':<22} Named Data desk extract",
        ]
    )
    for surface, git, export_note in GIT_VS_EXPORT:
        lines.append(f"{surface:<36} {git:<22} {export_note}")
    lines.extend(
        [
            "",
            "Honest tiles",
            "------------",
            f"People graph size          {report.tiles['people_graph_size']}",
            f"Escalate markdown          {report.tiles['escalate_markdown']}",
            f"Closed markdown            {report.tiles['closure_markdown']}",
            f"Packages human_review     {report.tiles['human_review_live']} live",
            f"Packages sold              {report.tiles['packages_sold']}",
            f"Model eval trend           {report.tiles['model_eval_trend']}",
            f"ARR / users / valuation    {report.tiles['arr']} / {report.tiles['users']} / {report.tiles['valuation']}",
            f"Counsel sent / transmissions {report.tiles['counsel_sent']} / {report.tiles['transmissions']}",
            "",
            "A high score is a lead for review, not a finding and not a send.",
            "No send button. AUTO_SEND=false.",
        ]
    )
    return "\n".join(lines) + "\n"


def _self_test() -> int:
    root = repo_root()
    report = build_report(root=root)
    text = format_report(report)
    paragraph = report.buyer_paragraph.lower()
    for needle in (
        "leads for human review",
        "lawyer network",
        "claim warehouse",
        "user census",
        "packages sold = 0",
        "send button",
    ):
        if needle not in paragraph:
            print(f"FAIL buyer paragraph missing {needle!r}", file=sys.stderr)
            return 1
    if LICENSE_VS_QUICKSTART not in text:
        print("FAIL license-vs-quickstart banner missing", file=sys.stderr)
        return 1
    if SNAPSHOT_CAVEAT not in text:
        print("FAIL case-file caveat missing", file=sys.stderr)
        return 1
    if report.packages_sold != 0:
        print(f"FAIL packages_sold {report.packages_sold} != 0", file=sys.stderr)
        return 1
    if report.has_send_button or report.auto_send or report.score_is_send:
        print("FAIL send path present", file=sys.stderr)
        return 1
    if report.tiles["packages_sold"] != 0:
        print("FAIL tile packages_sold != 0", file=sys.stderr)
        return 1
    for key in ("people_graph_size", "model_eval_trend", "arr", "users", "valuation"):
        if report.tiles[key] != "UNKNOWN":
            print(f"FAIL tile {key} is not UNKNOWN", file=sys.stderr)
            return 1
    for marker in EXTERNAL_MARKERS:
        if marker in text:
            print(f"FAIL external data marker in output: {marker}", file=sys.stderr)
            return 1
    if not (root / LICENSE_DOC).is_file():
        print("FAIL LICENSE missing", file=sys.stderr)
        return 1
    live_review = [
        p
        for p in (root / "packages" / "inbox" / "human_review").glob("*.md")
        if p.name != "README.md"
    ]
    if live_review:
        print("FAIL live human_review is not empty", file=sys.stderr)
        return 1
    live_sent = [
        p
        for p in (root / "packages" / "inbox" / "sent").glob("*")
        if p.name != "README.md"
    ]
    if live_sent:
        print("FAIL packages inbox sent/ is not empty", file=sys.stderr)
        return 1
    print(text, end="")
    print("commercial wrapper self-test: ok (sold=0; no send; UNKNOWN where unknown)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Print the FraudForge commercial wrapper (offline; no external data; no .db; "
            "no send)."
        )
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Assert sold=0, no send button, buyer paragraph, honest tiles.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the wrapper report as JSON (still no send).",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        report = build_report()
    except WrapperError as exc:
        print(f"wrapper error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report.to_dict(), indent=2, sort_keys=True))
        return 0

    print(format_report(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
