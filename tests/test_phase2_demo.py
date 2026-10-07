"""Phase 2 — clone-runnable demo. No external data. No .db. No torch. No send."""

from __future__ import annotations

import json
from pathlib import Path

from packages.feedstock_gate import PATH_REFERRAL, PATH_TIP_ONLY, main, probe_from_record
from packages.strength import STRENGTH_FLOOR, load_package, score_package

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "packages" / "demo"
READY_JSON = DEMO / "feedstock" / "demo-0000000881-ready.json"
BOUNCE_JSON = DEMO / "feedstock" / "demo-0000000882-bounce.json"
REBUILD = DEMO / "pkg-20260906-0000000881-v1.md"
INBOX = ROOT / "packages" / "inbox"
EXTERNAL_PREFIX = "/path/to/external-data/"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_demo_json_files_exist_and_are_citeable():
    assert READY_JSON.is_file()
    assert BOUNCE_JSON.is_file()
    ready = json.loads(_read(READY_JSON))
    bounce = json.loads(_read(BOUNCE_JSON))
    assert ready["npi"] == "0000000881"
    assert int(ready["lawyer_ready"]) == 1
    assert int(ready["month_count"]) == 14
    assert int(ready["medicaid_claims"]) == 48
    assert int(ready["medicaid_benes"]) == 12
    assert ready["ao_name"] == "Ada Fixture"
    assert ready["ao_source"] == "person_entity_links"
    assert bounce["npi"] == "0000000882"
    assert int(bounce["lawyer_ready"]) == 0
    assert not bounce.get("ao_name")
    assert float(bounce["medicaid_paid"]) == 0.0
    assert int(bounce["medicaid_claims"]) > 0


def test_from_json_ready_is_referral_and_bounce_is_b11():
    ready = probe_from_record(json.loads(_read(READY_JSON)))
    assert ready.path == PATH_REFERRAL
    assert ready.bounce is None
    assert main(["--from-json", str(READY_JSON), "--require-referral"]) == 0

    tip = probe_from_record(json.loads(_read(BOUNCE_JSON)))
    assert tip.path == PATH_TIP_ONLY
    assert tip.bounce == "B11"
    assert main(["--from-json", str(BOUNCE_JSON), "--require-referral"]) == 2
    assert main(["--from-json", str(BOUNCE_JSON)]) == 0


def test_benchmark_class_rebuild_clears_floor_and_style_bar():
    text = _read(REBUILD)
    result = score_package(text, path=str(REBUILD))
    assert result.package_id == "pkg-20260906-0000000881-v1"
    assert result.total >= STRENGTH_FLOOR
    assert result.eligible_for_inbox is True
    assert result.bounces == []
    assert "person_entity_links" in text
    assert "authorized_official" in text
    assert "48 claims" in text
    assert "12 beneficiaries" in text
    assert "Sunday, September 6, 2026" in text
    assert "List of Excluded Individuals/Entities (LEIE)" in text
    assert text.lower().count("list of excluded individuals/entities") == 1
    assert "RICO" not in text
    assert "FIXTURE SYNTHETIC" in text
    assert "Medi-Cal" in text
    assert EXTERNAL_PREFIX not in text
    assert "Demo Personal Care One" in text
    # Counsel-facing body is not a house memo.
    body = text.split("## 2. One-paragraph theory", 1)[1]
    body = body.split("## 7. Provenance banner", 1)[0]
    for banned in ("LEAD", "Gate 7", "Gate 2", "the package builder"):
        assert banned not in body, banned


def test_rebuild_is_not_in_live_inbox():
    assert REBUILD.parent == DEMO
    for state in (
        "collecting",
        "draft_package",
        "human_review",
        "approved_hold",
        "sent",
    ):
        extras = [
            p
            for p in (INBOX / state).glob("*.md")
            if p.name != "README.md"
        ]
        assert extras == [], extras


def test_load_package_helper_reads_rebuild():
    assert "pkg-20260906-0000000881-v1" in load_package(REBUILD)
