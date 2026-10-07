"""Phase 5 — commercial wrapper. No external data. No .db. No send."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from commercial.wrapper import (
    BLOCKED_NPIS,
    AUTO_SEND,
    BUYER_PARAGRAPH,
    HAS_SEND_BUTTON,
    LICENSE_VS_QUICKSTART,
    SNAPSHOT_CAVEAT,
    TILES,
    build_report,
    format_report,
    main,
    sold_row_in_changelog,
)

ROOT = Path(__file__).resolve().parents[1]
WRAPPER_SRC = ROOT / "commercial" / "wrapper.py"
SURFACE = ROOT / "commercial" / "README.md"
LICENSE = ROOT / "LICENSE"
LIVE_REVIEW = ROOT / "packages" / "inbox" / "human_review"
LIVE_SENT = ROOT / "packages" / "inbox" / "sent"
EXTERNAL_PREFIX = "/path/to/external-data/"

BUYER_NEEDLES = (
    "leads for human review",
    "lawyer network",
    "claim warehouse",
    "user census",
)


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


def test_buyer_paragraph_names_buy_and_not_buy():
    paragraph = BUYER_PARAGRAPH
    for needle in BUYER_NEEDLES:
        assert needle.lower() in paragraph.lower(), needle
    assert "packages sold = 0" in paragraph.lower()
    assert "send button" in paragraph.lower()
    surface = SURFACE.read_text(encoding="utf-8")
    assert paragraph in surface
    report = build_report(root=ROOT)
    assert report.buyer_paragraph == paragraph
    rendered = format_report(report)
    assert paragraph in rendered


def test_sold_stays_zero_and_changelog_has_no_sale_row():
    report = build_report(root=ROOT)
    assert report.packages_sold == 0
    assert report.tiles["packages_sold"] == 0
    assert TILES["packages_sold"] == 0
    rendered = format_report(report)
    assert sold_row_in_changelog(rendered) is False
    assert "Packages sold = 0" in BUYER_PARAGRAPH or "packages sold" in rendered.lower()
    assert "first sold package recorded" not in rendered.lower()


def test_no_send_button_or_auto_send():
    assert HAS_SEND_BUTTON is False
    assert AUTO_SEND is False
    report = build_report(root=ROOT)
    assert report.has_send_button is False
    assert report.auto_send is False
    assert report.score_is_send is False
    src = WRAPPER_SRC.read_text(encoding="utf-8")
    assert 'add_argument("--send"' not in src
    assert 'add_argument(\n        "--send"' not in src
    assert "smtplib" not in src
    surface = SURFACE.read_text(encoding="utf-8")
    assert "<form" not in surface.lower()
    assert 'type="submit"' not in surface.lower()


def test_tiles_do_not_contradict_metrics():
    report = build_report(root=ROOT)
    assert report.tiles["people_graph_size"] == "UNKNOWN"
    assert report.tiles["model_eval_trend"] == "UNKNOWN"
    assert report.tiles["arr"] == "UNKNOWN"
    assert report.tiles["users"] == "UNKNOWN"
    assert report.tiles["valuation"] == "UNKNOWN"
    assert report.tiles["human_review_live"] == 0
    assert report.tiles["counsel_sent"] == 0
    assert report.tiles["transmissions"] == 0
    assert report.tiles["escalate_markdown"] == 0
    assert report.tiles["closure_markdown"] == 0
    surface = SURFACE.read_text(encoding="utf-8")
    assert "UNKNOWN" in surface or "UNKNOWN" in format_report(report)
    assert "0" in format_report(report)


def test_licensed_vs_not_and_git_vs_export():
    surface = SURFACE.read_text(encoding="utf-8")
    report = build_report(root=ROOT)
    for blob in (surface, format_report(report)):
        assert "MIT" in blob
        assert "external data" in blob
        assert "PHI" in blob or "protected health information" in blob.lower()
        assert "named Data desk extract" in blob
        assert "claim warehouse" in blob.lower()
        assert "lawyer network" in blob.lower()
        assert "user census" in blob.lower()
        assert "send button" in blob.lower()
    assert LICENSE.is_file()
    assert "MIT License" in LICENSE.read_text(encoding="utf-8")




def test_source_has_no_db_torch_or_smtp():
    assert _forbidden_imports(WRAPPER_SRC) == set()
    text = WRAPPER_SRC.read_text(encoding="utf-8")
    assert EXTERNAL_PREFIX not in text
    assert "sqlite3" not in text
    assert "September 6, 2026" not in text
    assert "Branch:" not in text
    assert "bot/" not in text


def test_cli_prints_paragraph_and_self_test(capsys):
    assert main([]) == 0
    out = capsys.readouterr().out
    assert BUYER_PARAGRAPH in out
    assert "Packages sold              0" in out
    assert "UNKNOWN" in out
    assert EXTERNAL_PREFIX not in out
    assert main(["--self-test"]) == 0
    self_out = capsys.readouterr().out
    assert "self-test: ok" in self_out
    assert main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["packages_sold"] == 0
    assert payload["has_send_button"] is False


def test_live_queues_untouched():
    extras = [p for p in LIVE_REVIEW.glob("*.md") if p.name != "README.md"]
    assert extras == []
    sent = [p for p in LIVE_SENT.glob("*") if p.name != "README.md"]
    assert sent == []
    counsel_sent = [
        p
        for p in (ROOT / "counsel" / "inbox" / "sent").glob("*")
        if p.name != "README.md"
    ]
    assert counsel_sent == []


def test_phase2_phase3_phase4_still_present():
    assert (ROOT / "packages/demo/feedstock/demo-0000000881-ready.json").is_file()
    assert (ROOT / "packages/demo/feedstock/demo-0000000882-bounce.json").is_file()
    assert (ROOT / "packages/demo/pkg-20260906-0000000881-v1.md").is_file()
    assert (ROOT / "packages/package_builder.py").is_file()
    assert (ROOT / "retrain/attempt.py").is_file()
    registry = json.loads((ROOT / "retrain" / "registry.json").read_text(encoding="utf-8"))
    assert registry.get("models") == []
