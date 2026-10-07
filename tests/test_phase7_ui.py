"""Phase 7 — operator UI. No external data. No .db. No send.

Not on the stranger lean pytest list. FastAPI is an operator-face extra
(``ui/requirements.txt``). Kernel work is imported, not reimplemented.
"""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")


@pytest.fixture(autouse=True)
def _redirect_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dest = tmp_path / "workspace"
    dest.mkdir()
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(dest))

from packages.feedstock_gate import BOUNCE_B11, PATH_REFERRAL, PATH_TIP_ONLY, probe_from_record
from packages.package_builder import run_loop
from packages.strength import STRENGTH_FLOOR, load_package, score_package
from ui.kernel import (
    BOUNCE_JSON_REL,
    READY_JSON_REL,
    UVICORN_CMD,
    case_search,
    diligence,
    enforcement_timeline,
    get_started,
    how_to_run,
    list_artifacts,
    list_workspaces,
    ml_desk,
    ml_desk_score,
    package_download,
    package_preview,
    people_map,
    refuse_ml_train,
    refuse_send,
    review_latest,
    run_demo,
    run_builder,
    run_one,
    save_workspace,
    similar_npis,
    watch_list,
    watch_list_pin,
    why_this_score,
)
from ui.kernel import commercial_surface as kernel_commercial
from ui.kernel import health as kernel_health
from ui.kernel import home as kernel_home

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "ui"
SERVER = UI_DIR / "server.py"
KERNEL = UI_DIR / "kernel.py"
README = ROOT / "README.md"
UI_README = UI_DIR / "README.md"
EXTERNAL_PREFIX = "/path/to/external-data/"
FORBIDDEN_IMPORTS = {"sqlite3", "duckdb", "pandas", "numpy", "torch", "xgboost", "smtplib"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_ui_imports_real_kernel_modules_not_db_or_smtp():
    kernel_imports = _imports(KERNEL)
    assert "packages" in kernel_imports
    assert "commercial" in kernel_imports
    assert "hunger" in kernel_imports
    assert FORBIDDEN_IMPORTS.intersection(kernel_imports) == set()
    server_imports = _imports(SERVER)
    assert FORBIDDEN_IMPORTS.intersection(server_imports) == set()
    src = KERNEL.read_text(encoding="utf-8")
    assert "from packages.feedstock_gate import" in src
    assert "from packages.package_builder import" in src
    assert "from packages.strength import" in src
    assert "from commercial.wrapper import" in src
    assert "probe_from_record" in src
    assert "run_loop" in src
    assert "score_package" in src
    assert "build_report" in src


def test_demo_ready_and_bounce_are_real_feedstock_gate():
    ready = run_demo("ready")
    bounce = run_demo("bounce")
    assert ready["kernel"] == "packages.feedstock_gate.probe_from_record"
    assert bounce["kernel"] == "packages.feedstock_gate.probe_from_record"
    assert ready["source"] == READY_JSON_REL
    assert bounce["source"] == BOUNCE_JSON_REL
    assert ready["probe"]["path"] == PATH_REFERRAL
    assert ready["probe"]["bounce"] is None
    assert bounce["probe"]["path"] == PATH_TIP_ONLY
    assert bounce["probe"]["bounce"] == BOUNCE_B11
    assert ready["matched_expect"] is True
    assert bounce["matched_expect"] is True
    assert ready["db"] is False and bounce["external"] is False

    raw_ready = json.loads((ROOT / READY_JSON_REL).read_text(encoding="utf-8"))
    direct = probe_from_record(raw_ready)
    assert ready["probe"]["npi"] == direct.npi
    assert ready["probe"]["path"] == direct.path
    assert ready["probe"]["ao_name"] == "Ada Fixture"


def test_builder_ready_and_bounce_call_run_loop(tmp_path: Path):
    landed = run_builder("ready", out=tmp_path / "builder_out")
    assert landed["kernel"] == "packages.package_builder.run_loop"
    assert landed["outcome"] == "landed"
    assert landed["strength_total"] >= STRENGTH_FLOOR
    assert landed["package_id"] == "pkg-20260906-0000000881-v1"
    assert landed["sent_written"] is False
    dest = tmp_path / "builder_out" / "human_review" / "pkg-20260906-0000000881-v1.md"
    assert dest.is_file()
    scored = score_package(load_package(dest), path=str(dest))
    assert scored.eligible_for_inbox is True

    bounced = run_builder("bounce", out=tmp_path / "builder_bounce")
    assert bounced["outcome"] == "bounced"
    assert BOUNCE_B11 in bounced["bounce_ids"]
    assert bounced["sent_written"] is False

    # Same function object the package builder CLI uses — not a UI-local remake.
    assert run_loop is not None
    assert run_loop.__module__ == "packages.package_builder"


def test_review_scores_latest_builder_out_draft(tmp_path: Path):
    empty = review_latest(out=tmp_path / "empty")
    assert empty["found"] is False
    assert empty["kernel"] == "packages.strength.score_package"
    assert empty["inbox"]["live_sent"] == 0

    run_builder("ready", out=tmp_path / "builder_out")
    reviewed = review_latest(out=tmp_path / "builder_out")
    assert reviewed["found"] is True
    assert reviewed["strength"]["total"] >= STRENGTH_FLOOR
    assert reviewed["draft"]["package_id"] == "pkg-20260906-0000000881-v1"
    assert "List of Excluded Individuals/Entities (LEIE)" in reviewed["draft"]["text"]
    assert reviewed["sent_written"] is False
    assert reviewed["inbox"]["triad"] == "send | fix | decline"


def test_commercial_tiles_are_wrapper_not_invented():
    payload = kernel_commercial()
    assert payload["kernel"] == "commercial.wrapper.build_report"
    assert payload["packages_sold"] == 0
    assert payload["tiles"]["packages_sold"] == 0
    assert payload["tiles"]["people_graph_size"] == "UNKNOWN"
    assert payload["tiles"]["arr"] == "UNKNOWN"
    assert payload["tiles"]["users"] == "UNKNOWN"
    assert payload["tiles"]["valuation"] == "UNKNOWN"
    assert payload["send_disabled"] is True
    assert payload["has_send_button"] is False
    assert "lawyer network" in payload["buyer_paragraph"]


def test_ui_display_labels_stay_plain_without_renaming_kernel():
    bounce = run_demo("bounce")
    assert bounce["probe"]["bounce"] == BOUNCE_B11
    assert bounce["display"]["reason"] == "Blocked — missing affiliation"
    assert bounce["display"]["label"] == "Case data"
    info = kernel_health()
    assert info["display"]["sales"] == "No sales yet"
    assert info["display"]["watch_list"] == "Watch list — not send-ready"
    assert "KERNEL_ENTRYPOINTS" not in info["display"]["footer"]
    commercial = kernel_commercial()
    assert "Data desk" not in commercial["display"]["buyer"]
    assert "LEAD" not in commercial["display"]["buyer"]
    assert commercial["buyer_paragraph"]  # raw wrapper text stays wired
    assert "lawyer network" in commercial["buyer_paragraph"]


def test_explicit_approval_send_is_disabled_even_if_flagged():
    refused = refuse_send(explicit_approval=True)
    assert refused["ok"] is False
    assert refused["sent_written"] is False
    assert refused["explicit_approval"] is False
    assert refused["packages_sold"] == 0
    assert "Your approval to send is disabled" in refused["error"]
    assert "Watch list" in refused["error"]
    assert "No sales yet" in refused["error"]


def test_health_and_docs_keep_ui_off_stranger_allowlist():
    info = kernel_health()
    assert info["stranger_cli"] is False
    assert info["kernel_entrypoints_module"] is False
    assert info["packages_sold"] == 0
    assert info["explicit_approval_send"] is False
    assert "human_date" not in info
    assert info["sources"]["last_retrain_attempt"] is None
    assert info["calls"]["builder"] == "packages.package_builder.run_loop"
    ui_readme = UI_README.read_text(encoding="utf-8")
    assert "uvicorn ui.server:app" in ui_readme
    assert "--port 8765" in ui_readme
    assert "operator face" in ui_readme
    assert "stranger CLI" in ui_readme
    assert EXTERNAL_PREFIX not in ui_readme


def test_fastapi_routes_hit_real_modules_and_refuse_send(tmp_path: Path):
    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    health = client.get("/api/health")
    assert health.status_code == 200
    assert "human_date" not in health.json()
    assert health.json()["calls"]["demo"] == "packages.feedstock_gate.probe_from_record"

    ready = client.post("/api/demo/ready")
    assert ready.status_code == 200
    assert ready.json()["probe"]["path"] == PATH_REFERRAL

    bounce = client.post("/api/demo/bounce")
    assert bounce.status_code == 200
    assert bounce.json()["probe"]["bounce"] == BOUNCE_B11

    commercial = client.get("/api/commercial")
    assert commercial.status_code == 200
    assert commercial.json()["packages_sold"] == 0

    blocked = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert blocked.status_code == 403
    detail = blocked.json()["detail"]
    assert detail["sent_written"] is False
    assert detail["explicit_approval"] is False

    landing = client.get("/api/home")
    assert landing.status_code == 200
    home_body = landing.json()
    assert home_body["ok"] is True
    assert home_body["app_status"] == "Online"
    assert home_body["sales"] == "No sales yet"
    assert home_body["watch"] == "Watch list · not send"
    assert home_body["extra_packs"] == "Extra packs off"
    assert home_body["closed"] == "Closed · enforced"
    assert home_body["packages_sold"] == 0
    assert home_body["explicit_approval_send"]["enabled"] is False
    assert home_body["explicit_approval_send"]["locked"] is True
    assert home_body["explicit_approval_send"]["helper"] == "Lawyer send only · locked here"
    assert home_body["ready"]["drafts"]["display"] == "—"
    assert home_body["case_data_ready"] is False
    assert home_body["builder_button_label"] == "Build package"
    assert home_body["score_is_send"] is False
    assert home_body["whats_ready"]["counsel_gate"] is None
    assert home_body["display"]["headline"] == "Home"

    also_blocked = client.post("/api/send", json={"explicit_approval": True})
    assert also_blocked.status_code == 403

    page = client.get("/")
    assert page.status_code == 200
    html = page.text
    assert "Home" in html and "Demo" in html and "Build package" in html and "Review" in html and "Commercial" in html
    assert "Home" in html
    assert "Run Demo, build a package, and review — no chat needed." in html
    assert "Your approval to send" in html
    assert "Lawyer send only" in html
    assert "locked here" in html
    assert "No sales yet" in html
    assert "Watch list · not send" in html
    assert "Blocked — missing affiliation" in html
    assert "Build blocked example" in html
    assert "Build from demo tickets" in html
    assert "Build ready package" not in html  # one name for the primary build action
    assert "Extra packs off" in html
    assert "Closed · enforced" in html
    assert "Run Demo" in html
    assert ">Build package<" in html
    assert "Running" in html
    assert "Done" in html
    assert "Blocked" in html
    assert "Artifacts" in html
    assert "One-click" in html
    assert 'data-run="demo"' in html
    assert 'data-run="builder"' in html
    assert 'data-run="review"' in html
    assert 'data-run="commercial"' in html
    assert "Your approval to send · Lawyer send only · locked here" in html
    assert "Operate from here" in html
    assert "What’s ready" in html
    assert "Nothing drafted yet" in html
    assert "No packages waiting" in html
    assert "None yet" in html
    assert "Package ready" in html
    assert "Get started" in html
    assert "Follow these steps to run without chat." in html
    assert "Clone the repo" in html
    assert "Install &amp; run" in html or "Install & run" in html
    assert "Open Home" in html
    assert "ready vs blocked" in html
    assert "Preview / download pack" in html
    assert "How to run" in html
    assert "uvicorn ui.server:app --host 127.0.0.1 --port 8765" in html
    assert "python3.11 -m venv .venv" in html
    assert "Diligence" in html
    assert "Not in this clone" in html
    assert "Package preview" in html
    assert "Preview package" in html
    assert "Download pack" in html
    assert "Nothing ready yet — build a package and review first" in html
    assert "No pack to download yet" in html
    assert "Watch list · not send" in html
    assert "operator face" not in html.lower()
    assert "KERNEL_ENTRYPOINTS" not in html
    assert "explicit approval" not in html
    assert ">Package builder<" not in html
    assert "merge vehicle" not in html
    assert "bot/" not in html


def test_spa_has_no_js_strength_or_send_logic():
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "STRENGTH_FLOOR" not in js
    assert "lawyer_ready" not in js
    assert "PILLAR_MAX" not in js
    assert "DISPLAY ONLY" in js
    assert "Never JS Strength" in js
    assert "function renderPillars" in js
    assert "/api/demo/" in js
    assert "/api/build" in js
    assert "/api/home" in js
    assert "/api/run/" in js
    assert "/api/package" in js
    assert "/api/package/download" in js
    assert "Sample only" in js
    assert "/api/commercial/send" in js
    assert "setRunStatus" in js
    assert "renderArtifacts" in js
    assert "Closed / enforced" in js
    assert "Backlog closed" not in js
    ui_readme = UI_README.read_text(encoding="utf-8")
    assert "display-only" in ui_readme.lower()
    assert "never JS Strength" in ui_readme or "Never JS Strength" in ui_readme
    css = (UI_DIR / "static" / "styles.css").read_text(encoding="utf-8")
    assert "#0b0d10" in css or "--bg:" in css
    assert "#3ee0d0" in css or "--cyan:" in css
    assert "#f5b942" in css or "--amber:" in css


def test_kernel_home_fails_closed_and_uses_real_hooks(tmp_path: Path):
    empty = kernel_home(out=tmp_path / "empty_home")
    assert empty["kernel"] == "ui.kernel.home"
    assert empty["reachable"] is True
    assert empty["status"] == "online"
    assert empty["packages_sold"] == 0
    assert empty["ok"] is True
    assert empty["app_status"] == "Online"
    assert empty["sales"] == "No sales yet"
    assert empty["watch"] == "Watch list · not send"
    assert empty["explicit_approval_send"]["enabled"] is False
    assert empty["explicit_approval_send"]["locked"] is True
    assert empty["builder_button_label"] == "Build package"
    assert empty["case_data_ready"] is False
    assert empty["ready"]["drafts"]["value"] is None
    assert empty["ready"]["drafts"]["display"] == "—"
    assert empty["score_is_send"] is False
    assert empty["sent_written"] is False
    assert empty["phase6"] is False
    assert empty["db"] is False
    assert empty["whats_ready"]["counsel_gate"] is None
    assert empty["whats_ready"]["drafts"]["shown"] == "—"
    assert empty["whats_ready"]["drafts"]["helper"] == "Nothing drafted yet"
    assert empty["whats_ready"]["ready_for_review"]["shown"] == "—"
    assert empty["whats_ready"]["ready_for_review"]["helper"] == "No packages waiting"
    assert empty["whats_ready"]["case_data_ready"]["count"] is None
    assert empty["whats_ready"]["case_data_ready"]["shown"] == "—"
    assert empty["whats_ready"]["case_data_ready"]["helper"] == "No case data loaded"
    assert empty["artifacts"]["fixtures_flagged"] is True
    assert "packages/fixtures/" in empty["artifacts"]["fixture_paths"]
    assert empty["snapshot"]["schema"] == "fraudforge.ui.home_snapshot.v0"
    assert empty["last_run"]["demo"]["display"] == "None yet"
    assert empty["last_run"]["builder"]["display"] == "None yet"
    assert empty["last_run"]["review"]["display"] == "None yet"
    assert empty["display"]["headline"] == "Home"
    assert empty["display"]["sub"] == (
        "Run Demo, build a package, and review — no chat needed."
    )
    assert empty["display"]["watch_list"] == "Watch list · not send"
    assert empty["display"]["send_lock"] == (
        "Your approval to send · Lawyer send only · locked here"
    )
    assert empty["calls"]["builder"] == "packages.package_builder.run_loop"
    assert empty["calls"]["commercial"] == "python -m commercial.wrapper --json"
    assert "commercial.wrapper" in empty["sold_source"]
    assert empty["packages_sold"] == 0
    assert empty["snapshot"]["counts"] is None
    assert empty["whats_ready"]["counsel_gate"] is None

    workspace = tmp_path / "builder_out"
    landed = run_builder("ready", out=workspace)
    assert landed["outcome"] == "landed"
    reviewed = review_latest(out=workspace)
    assert reviewed["found"] is True
    populated = kernel_home(out=workspace)
    assert populated["whats_ready"]["drafts"]["count"] == 1
    assert populated["whats_ready"]["drafts"]["shown"] == 1
    assert populated["last_run"]["builder"]["at"]
    assert populated["last_run"]["builder"]["display"] != "None yet"
    assert populated["last_run"]["review"]["at"]
    assert populated["explicit_approval_send"]["locked"] is True
    assert populated["last_run"]["last_build_package"]
    assert populated["last_run"]["last_review"]

    demoed = run_demo("ready")
    after_demo = kernel_home()
    assert after_demo["last_run"]["demo"]["at"]
    assert after_demo["last_run"]["demo"]["path"] == READY_JSON_REL
    assert demoed["sent_written"] is False


def test_home_snapshot_contract_is_optional_and_clone_safe(tmp_path: Path):
    dest = UI_DIR / "home_snapshot.v0.json"
    assert dest.is_file()
    loaded = json.loads(dest.read_text(encoding="utf-8"))
    assert loaded.get("db") is False
    assert loaded.get("external") is False
    assert loaded.get("sold") == 0
    payload = kernel_home(out=tmp_path / "snap_home")
    assert payload["packages_sold"] == 0
    assert payload["whats_ready"]["counsel_gate"] is None
    assert payload["explicit_approval_send"]["enabled"] is False
    assert payload["snapshot"]["schema"] == "fraudforge.ui.home_snapshot.v0"
    assert payload["snapshot"]["path"] == "ui/home_snapshot.v0.json"
    assert payload["artifacts"]["fixtures_flagged"] is True
    for row in payload["artifacts"]["snapshot"]:
        if row.get("fixture"):
            assert row.get("kind") == "fixture"
        else:
            assert row.get("kind") in {"human_review", "hunger", None}


def test_home_snapshot_rejects_db_and_send_unlock(tmp_path: Path):
    from ui.kernel import _sold_fail_closed, home_snapshot

    src = KERNEL.read_text(encoding="utf-8")
    assert "import sqlite3" not in src
    assert "import duckdb" not in src
    home_fn = src.split("def home(", 1)[1].split("def hunger_rank", 1)[0]
    assert "open(.db" not in home_fn
    assert ".connect(" not in home_fn

    unlock = tmp_path / "unlock.json"
    unlock.write_text(
        json.dumps(
            {
                "schema": "fraudforge.ui.home_snapshot.v0",
                "db": False,
                "external": False,
                "sold": 0,
                "explicit_approval_send_enabled": True,
            }
        ),
        encoding="utf-8",
    )
    assert home_snapshot(path=unlock) is None

    gate_unlock = tmp_path / "gate_unlock.json"
    gate_unlock.write_text(
        json.dumps(
            {
                "schema": "fraudforge.ui.home_snapshot.v0",
                "db": False,
                "external": False,
                "sold": 0,
                "explicit_approval_send_enabled": False,
                "gates": {"explicit_approval_send": True},
            }
        ),
        encoding="utf-8",
    )
    assert home_snapshot(path=gate_unlock) is None

    db_ask = tmp_path / "db.json"
    db_ask.write_text(
        json.dumps(
            {
                "schema": "fraudforge.ui.home_snapshot.v0",
                "db": True,
                "sold": 0,
            }
        ),
        encoding="utf-8",
    )
    assert home_snapshot(path=db_ask) is None

    assert _sold_fail_closed(0, {"sold": 0}) == 0
    assert _sold_fail_closed(0, {"sold": 4}) is None
    assert _sold_fail_closed(None, {"sold": 4}) is None
    assert _sold_fail_closed(0, None) == 0

    from ui.kernel import _parse_wrapper_sold_text, _wrapper_sold_from_cli

    assert _parse_wrapper_sold_text("Packages sold              0\n") == 0
    assert _parse_wrapper_sold_text("sold=0\n") == 0
    assert _parse_wrapper_sold_text("no recitable sale") is None
    cli_sold, src = _wrapper_sold_from_cli(ROOT)
    assert cli_sold == 0
    assert "commercial.wrapper" in src


def test_home_never_accepts_or_opens_a_db_path():
    """Skeptic: /api/home is emitter-only. --db stays off Home."""
    sig = inspect.signature(kernel_home)
    assert "db" not in sig.parameters
    assert "db_path" not in sig.parameters
    kernel_src = KERNEL.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    assert "import sqlite3" not in kernel_src
    assert "import sqlite3" not in server_src
    assert "probe_feedstock_db" not in kernel_src
    assert "emitter-only" in kernel_src
    assert "does not accept a db path" in server_src
    assert "--db is emitter-only" in server_src

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    refused = client.get("/api/home", params={"db": "/tmp/not-a-real.db"})
    assert refused.status_code == 400
    detail = refused.json()["detail"]
    assert detail["db"] is False
    assert detail["explicit_approval_send"]["enabled"] is False
    assert detail["explicit_approval_send"]["locked"] is True
    assert detail["packages_sold"] is None
    assert "emitter-only" in detail["error"]
    landing = client.get("/api/home")
    assert landing.status_code == 200
    body = landing.json()
    assert body["db"] is False
    assert body["explicit_approval_send"]["enabled"] is False
    blocked = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert blocked.status_code == 403


def test_skeptic_uia_soft_punch_list():
    """Home stays emitter-only and the send lock stays shut."""
    kernel_src = KERNEL.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    ui_readme = UI_README.read_text(encoding="utf-8")
    assert "emitter-only" in kernel_src
    assert "does not accept a db path" in server_src
    assert "explicit_approval_send_enabled" in kernel_src
    assert "Never invent sold>0" in kernel_src
    assert "emitter-only" in ui_readme
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False


def test_skeptic_uib_soft_punch_list(tmp_path: Path):
    """9/10: Review-only Strength; Progress Strength-null; Demo vs Build distinct."""
    import re

    kernel_src = KERNEL.read_text(encoding="utf-8")
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    ui_readme = UI_README.read_text(encoding="utf-8")

    assert "Strength only after real" in kernel_src
    assert "Progress rows stay Strength-null" in kernel_src
    assert "_strength_null_progress_row" in kernel_src
    assert "Never invent Package score while running" in js
    assert "Progress rows stay Strength-null" in js
    assert "home-builder-btn" in js
    assert "Never apply builder_button_label to Demo buttons" in js
    assert "Package score only after Review" in js

    demo_btns = re.findall(r"<button[^>]*data-run=\"demo\"[^>]*>([^<]+)", html)
    builder_btns = re.findall(r"<button[^>]*data-run=\"builder\"[^>]*>([^<]+)", html)
    assert demo_btns, html
    assert builder_btns, html
    assert all("Demo" in label for label in demo_btns)
    assert all("Build" in label for label in builder_btns)
    assert not any("Build" in label for label in demo_btns)
    assert not any("Demo" in label for label in builder_btns)
    assert "Demo ready" in html
    assert "Demo blocked" in html
    assert "Run Demo" in html
    assert "Build package" in html
    assert "Build blocked example" in html
    assert "Build from demo tickets" in html
    assert "Build ready package" not in html  # one name for the primary build action
    assert "Progress" in html and "No artifacts yet" in html

    assert "score_package" in ui_readme
    assert "Progress rows stay Strength-null" in ui_readme

    landed = run_one("builder", mode="ready", out=tmp_path / "builder_out")
    assert landed["kernel"] == "packages.package_builder.run_loop"
    assert landed["artifacts"][0]["strength"] is None
    assert landed["run"]["strength"] is None
    assert all(item.get("strength") is None for item in landed["run"]["artifacts"])
    assert isinstance(landed.get("strength_total"), int)

    reviewed = run_one("review", out=tmp_path / "builder_out")
    assert reviewed["kernel"] == "packages.strength.score_package"
    assert isinstance(reviewed["strength"]["total"], int)
    assert isinstance(reviewed["artifacts"][0]["strength"], int)
    assert reviewed["run"]["strength"] is None
    assert all(item.get("strength") is None for item in reviewed["run"]["artifacts"])

    from ui.kernel import list_progress

    logged = list_progress(out=tmp_path / "builder_out")
    assert logged["rows"]
    assert all(row.get("strength") is None for row in logged["rows"])
    for row in logged["rows"]:
        for item in row.get("artifacts") or []:
            if isinstance(item, dict):
                assert item.get("strength") is None

    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    home_db = client.get("/api/home", params={"db": "/tmp/nope.db"})
    assert home_db.status_code == 400


def test_uib_one_click_progress_and_artifacts(tmp_path: Path):
    """UI-B: one-click kernel runs, honest status, listed artifacts. No send."""
    ready = run_one("demo", kind="ready")
    assert ready["run"]["status"] == "done"
    assert ready["run"]["action"] == "demo"
    assert ready["artifacts"]
    assert ready["artifacts"][0]["bin"] == "Case data"
    assert ready["artifacts"][0]["fixture"] is True
    assert ready["display"]["lawyer_ready"] is True
    assert ready["kernel"] == "packages.feedstock_gate.probe_from_record"

    bounce = run_one("demo", kind="bounce")
    assert bounce["run"]["status"] == "blocked"
    assert bounce["display"]["reason"] == "Blocked — missing affiliation"
    assert bounce["run"]["summary"] == "Blocked — missing affiliation"
    assert bounce["artifacts"][0]["fixture"] is True

    landed = run_one("builder", mode="ready", out=tmp_path / "builder_out")
    assert landed["run"]["status"] == "done"
    assert landed["kernel"] == "packages.package_builder.run_loop"
    assert landed["artifacts"]
    assert landed["artifacts"][0]["bin"] == "Drafts"
    assert landed["artifacts"][0]["fixture"] is False
    assert landed["artifacts"][0]["path"]
    assert landed["artifacts"][0]["strength"] is None
    assert landed["run"]["strength"] is None
    assert landed["sent_written"] is False

    blocked = run_one("builder", mode="bounce", out=tmp_path / "builder_bounce")
    assert blocked["run"]["status"] == "blocked"
    assert blocked["run"]["summary"] == "Blocked — missing affiliation"
    assert blocked["artifacts"]
    assert blocked["artifacts"][0]["kind"] == "hunger"

    empty = run_one("review", out=tmp_path / "empty_review")
    assert empty["found"] is False
    assert empty["run"]["status"] == "done"
    assert empty["artifacts"] == []
    assert empty["display"]["empty"] == "No draft in Drafts yet."

    reviewed = run_one("review", out=tmp_path / "builder_out")
    assert reviewed["found"] is True
    assert reviewed["run"]["status"] == "done"
    assert reviewed["artifacts"][0]["bin"] == "Drafts"
    assert isinstance(reviewed["artifacts"][0]["strength"], int)
    assert reviewed["run"]["strength"] is None
    assert all(item.get("strength") is None for item in reviewed["run"]["artifacts"])
    assert reviewed["sent_written"] is False
    assert reviewed["score_is_send"] is False

    commercial = run_one("commercial")
    assert commercial["run"]["status"] == "done"
    assert commercial["packages_sold"] == 0
    assert commercial["send_disabled"] is True
    assert commercial["artifacts"] == []

    listed = list_artifacts(out=tmp_path / "builder_out")
    assert listed["fixtures_flagged"] is True
    assert listed["title"] == "Artifacts"
    assert listed["empty"] == "No artifacts yet"
    assert listed["nothing_landed"] == "Nothing landed"
    assert listed["drafts"]
    assert listed["drafts"][0]["bin"] == "Drafts"
    assert any(row["path"] == listed["drafts"][0]["path"] for row in listed["flat"])
    assert all(not str(row.get("path") or "").endswith(".db") for row in listed["items"])

    from ui.kernel import list_progress

    empty_progress = list_progress(out=tmp_path / "no_runs")
    assert empty_progress["title"] == "Progress"
    assert empty_progress["empty"] == "No runs yet"
    assert empty_progress["rows"] == []
    logged = list_progress(out=tmp_path / "builder_out")
    assert logged["rows"]
    assert any("Build package" in row.get("display", "") for row in logged["rows"])
    assert all(row.get("strength") is None for row in logged["rows"])
    for row in logged["rows"]:
        for item in row.get("artifacts") or []:
            if isinstance(item, dict):
                assert item.get("strength") is None
    assert bounce["run"]["display"].startswith("Demo · Blocked")
    assert ready["run"]["chrome"]["status"] == "Done"
    assert empty["run"]["chrome"]["status"] == "Done"

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_run = client.post("/api/run/demo", json={"kind": "ready"})
    assert via_run.status_code == 200
    assert via_run.json()["run"]["status"] == "done"
    via_bounce = client.post("/api/run/demo", json={"kind": "bounce"})
    assert via_bounce.status_code == 200
    assert via_bounce.json()["run"]["status"] == "blocked"
    via_review = client.post("/api/run/review")
    assert via_review.status_code == 200
    via_comm = client.post("/api/run/commercial")
    assert via_comm.status_code == 200
    assert via_comm.json()["packages_sold"] == 0
    arts = client.get("/api/artifacts")
    assert arts.status_code == 200
    assert arts.json()["fixtures_flagged"] is True
    assert arts.json()["title"] == "Artifacts"
    assert arts.json()["empty"] == "No artifacts yet"
    prog = client.get("/api/progress")
    assert prog.status_code == 200
    assert prog.json()["title"] == "Progress"
    assert prog.json()["empty"] == "No runs yet"
    unknown = client.post("/api/run/send")
    assert unknown.status_code == 404
    still_blocked = client.post("/api/run/commercial/send")
    assert still_blocked.status_code == 404
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    home_db = client.get("/api/home", params={"db": "/tmp/nope.db"})
    assert home_db.status_code == 400

    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "lawyer_ready" not in js
    assert "STRENGTH_FLOOR" not in js
    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "explicit approval" not in html
    assert "LEAD" not in html
    assert "bot/" not in html
    assert "Progress" in html
    assert "No runs yet" in html
    assert "No artifacts yet" in html
    assert "Nothing landed" in html
    assert "Demo ready" in html
    assert "Demo blocked" in html
    assert "Your approval to send · Lawyer send only · locked here · 403" in html
    assert "Never invent Package score while running" in js
    assert "Running…" in js


def test_uic_package_preview_and_download(tmp_path: Path):
    """UI-C: preview + download stay kernel-scored and fail-closed. No send."""
    empty = package_preview(out=tmp_path / "empty_pack")
    assert empty["kernel"] == "packages.strength.score_package"
    assert empty["found"] is False
    assert empty["eligible"] is False
    assert empty["download_enabled"] is False
    assert empty["package_score"] is None
    assert empty["strength"] is None
    assert empty["display"]["title"] == "Package preview"
    assert empty["display"]["empty"] == "—"
    assert empty["display"]["helper"] == (
        "Nothing ready yet — build a package and review first"
    )
    assert empty["display"]["download"] == "Download pack"
    assert empty["display"]["download_helper"] == "No pack to download yet"
    assert empty["display"]["sample"] == "Sample only"
    assert empty["sent_written"] is False
    assert empty["explicit_approval_send"] is False
    assert package_download(out=tmp_path / "empty_pack") is None

    stolen = package_preview(
        out=tmp_path / "empty_pack",
        rel_path="../../etc/passwd",
    )
    assert stolen["found"] is False
    assert package_download(
        out=tmp_path / "empty_pack", rel_path="../../etc/passwd"
    ) is None
    assert package_download(
        out=tmp_path / "empty_pack", rel_path="/tmp/secret.db"
    ) is None

    workspace = tmp_path / "builder_out"
    landed = run_builder("ready", out=workspace)
    assert landed["outcome"] == "landed"
    preview = package_preview(out=workspace)
    assert preview["found"] is True
    assert preview["kernel"] == "packages.strength.score_package"
    dest = workspace / "human_review" / "pkg-20260906-0000000881-v1.md"
    direct = score_package(load_package(dest), path=str(dest))
    assert preview["package_score"] == direct.total
    assert preview["strength"]["total"] == direct.total
    assert preview["eligible"] is True
    assert preview["download_enabled"] is True
    assert preview["draft"]["package_id"] == "pkg-20260906-0000000881-v1"
    assert preview["draft"]["basename"] == "pkg-20260906-0000000881-v1.md"
    assert "Package score" in preview["display"]["line"]
    assert "pkg-20260906-0000000881-v1" in preview["display"]["line"]
    assert preview["sample_only"] is False
    assert preview["sent_written"] is False
    packed = package_download(out=workspace)
    assert packed is not None
    assert packed["filename"] == "pkg-20260906-0000000881-v1.md"
    assert packed["path"].is_file()
    assert packed["sent_written"] is False

    weak_dir = tmp_path / "weak" / "human_review"
    weak_dir.mkdir(parents=True)
    weak = weak_dir / "pkg-20260907-0000000000-v1.md"
    weak.write_text("# not a counsel-ready pack\n", encoding="utf-8")
    weak_preview = package_preview(out=tmp_path / "weak")
    assert weak_preview["found"] is True
    assert weak_preview["eligible"] is False
    assert weak_preview["download_enabled"] is False
    assert isinstance(weak_preview["package_score"], int)
    assert weak_preview["display"]["download_helper"] == "No pack to download yet"
    assert package_download(out=tmp_path / "weak") is None

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_preview = client.get("/api/package")
    assert via_preview.status_code == 200
    assert via_preview.json()["display"]["title"] == "Package preview"
    alias = client.get("/api/preview")
    assert alias.status_code == 200
    via_dl = client.get("/api/package/download")
    if via_preview.json()["download_enabled"]:
        assert via_dl.status_code == 200
        assert "pkg-" in (via_dl.headers.get("content-disposition") or "")
    else:
        assert via_dl.status_code == 404
        assert via_dl.json()["detail"]["helper"] == "No pack to download yet"
    traversal = client.get("/api/package/download", params={"path": "../README.md"})
    assert traversal.status_code == 404
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    also = client.post("/api/send", json={"explicit_approval": True})
    assert also.status_code == 403

    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "Package preview" in html
    assert "Preview package" in html
    assert "Download pack" in html
    assert "Nothing ready yet — build a package and review first" in html
    assert "No pack to download yet" in html
    assert "Your approval to send · Lawyer send only · locked here · 403" in html
    assert "Sample only" in js
    assert "STRENGTH_FLOOR" not in js
    assert "LEAD" not in html
    assert "explicit approval" not in html
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False


def test_uid_buyer_plug_and_play():
    """UI-D: Get started, Diligence ghosts, How to run. No send. No invented sold."""
    guide = get_started()
    assert guide["title"] == "Get started"
    assert guide["lede"] == "Follow these steps to run without chat."
    assert guide["display"]["empty"] == "Follow these steps to run without chat."
    assert guide["send_step"] is False
    assert guide["explicit_approval_send"] is False
    assert guide["sent_written"] is False
    assert guide["packages_sold"] == 0
    assert len(guide["steps"]) == 6
    titles = [step["title"] for step in guide["steps"]]
    assert titles == [
        "Clone the repo",
        "Install & run",
        "Open Home",
        "Run Demo",
        "Build package",
        "Preview / download pack",
    ]
    assert guide["steps"][1]["helper"] == UVICORN_CMD
    assert UVICORN_CMD == "uvicorn ui.server:app --host 127.0.0.1 --port 8765"
    assert guide["steps"][3]["helper"] == "ready vs blocked"
    assert guide["steps"][4]["helper"] == "then Review"
    assert guide["steps"][5]["helper"] == "Package ready"
    assert all(step.get("send") is False for step in guide["steps"])
    assert guide["ctas"] == ["Open Demo", "Build package", "Package ready"]
    assert "send" not in [cta.lower() for cta in guide["ctas"]]

    facts = diligence()
    assert facts["kernel"] == "commercial.wrapper.build_report"
    assert facts["title"] == "Diligence"
    assert facts["packages_sold"] == 0
    assert facts["tiles"]["packages_sold"] == 0
    assert facts["tiles"]["arr"] == "UNKNOWN"
    assert facts["tiles"]["users"] == "UNKNOWN"
    assert facts["tiles"]["valuation"] == "UNKNOWN"
    assert facts["unknown_stays_unknown"] is True
    assert facts["invented"] is False
    assert facts["send"] is False
    assert facts["chips"] == ["No sales yet", "Watch list · not send", "UNKNOWN"]
    assert facts["display"]["ghost"] == "Not in this clone"
    ghosts = facts["ghosts"]
    assert ghosts
    assert all(row["ghost"] == "Not in this clone" for row in ghosts)
    assert any(row["key"] == "arr" for row in ghosts)
    assert any(row["key"] == "users" for row in ghosts)
    assert any(row["key"] == "private_db" for row in ghosts)
    sold_item = next(row for row in facts["items"] if row["key"] == "packages_sold")
    assert sold_item["shown"] == "No sales yet"
    assert sold_item["ghost"] == ""

    howto = how_to_run()
    assert howto["title"] == "How to run"
    assert howto["clone"] == "git clone https://github.com/data1493/fraudforge.git\ncd fraudforge"
    assert "python3.11 -m venv .venv" in howto["venv"]
    assert howto["uvicorn"] == UVICORN_CMD
    assert howto["send"] is False
    ui_readme = UI_README.read_text(encoding="utf-8")
    assert UVICORN_CMD in ui_readme
    assert "git clone https://github.com/data1493/fraudforge.git" in ui_readme
    assert "cd fraudforge" in ui_readme

    landing = kernel_home()
    assert landing["guide"]["title"] == "Get started"
    assert landing["diligence"]["packages_sold"] == 0
    assert landing["how_to_run"]["uvicorn"] == UVICORN_CMD
    assert landing["explicit_approval_send"]["locked"] is True

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_guide = client.get("/api/guide")
    assert via_guide.status_code == 200
    assert via_guide.json()["send_step"] is False
    via_dil = client.get("/api/diligence")
    assert via_dil.status_code == 200
    assert via_dil.json()["tiles"]["arr"] == "UNKNOWN"
    assert via_dil.json()["packages_sold"] == 0
    via_how = client.get("/api/how-to-run")
    assert via_how.status_code == 200
    assert via_how.json()["uvicorn"] == UVICORN_CMD
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    also = client.post("/api/send", json={"explicit_approval": True})
    assert also.status_code == 403
    home_db = client.get("/api/home", params={"db": "/tmp/nope.db"})
    assert home_db.status_code == 400

    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    started = html.split('id="get-started"', 1)[1].split('id="how-to-run"', 1)[0]
    assert "Get started" in started
    assert "Follow these steps to run without chat." in started
    assert "Clone the repo" in started
    assert 'data-action="send"' not in started
    assert "Preview / download pack" in started
    assert "Open Demo" in started
    assert "Build package" in started
    assert "Package ready" in started
    assert "How to run" in html
    assert "Diligence" in html
    assert "Not in this clone" in html
    assert "No sales yet" in html
    assert "Watch list · not send" in html
    assert "UNKNOWN" in html
    assert "/api/guide" in js
    assert "/api/diligence" in js
    assert "/api/how-to-run" in js
    assert "Not in this clone" in js
    dil_src = KERNEL.read_text(encoding="utf-8").split("def diligence", 1)[1].split(
        "def ", 1
    )[0]
    assert "build_report" in dil_src
    assert '"commercial.wrapper.build_report"' in dil_src
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False


def test_uie_people_map_and_ml_desk(tmp_path: Path):
    """UI-E: People map snapshot bind + ML desk shell. No invented counts/scores."""
    empty = people_map()
    assert empty["kernel"] == "ui.kernel.people_map"
    assert empty["found"] is True
    assert empty["invented"] is False
    assert empty["db"] is False
    assert empty["external"] is False
    assert empty["explicit_approval_send"] is False
    assert empty["people_graph_size"] == "UNKNOWN"
    assert empty["graph_size_display"] == "—"
    assert empty["display"]["empty"] == "Not in this clone"
    assert empty["display"]["need_snapshot"] == ""
    assert empty["snapshot"]["schema"] == "fraudforge.ui.people_map.v0"
    assert empty["snapshot"]["path"] == "ui/people_map.v0.json"
    assert empty["snapshot"]["emitter"] == "ui/people_map.v0.json"
    assert empty["snapshot"]["doc"] == "ui/people_map.v0.schema.json"
    dest = UI_DIR / "people_map.v0.json"
    assert dest.is_file()
    snap = json.loads(dest.read_text(encoding="utf-8"))
    assert snap["schema"] == "fraudforge.ui.people_map.v0"
    assert snap["db"] is False
    assert snap["external"] is False
    assert 8 <= len(snap["nodes"]) <= 15
    assert snap["edges"]
    assert empty["snapshot"]["present"] is True
    on_call = (snap.get("scope") or {}).get("on_call") or []
    seed_ids = {row["id"] for row in empty["seeds"]}
    assert set(on_call) <= seed_ids
    assert "0000000201" in seed_ids

    seeded = people_map(seed="0000000881")
    assert seeded["invented"] is False
    assert seeded["found"] is False
    assert seeded["edges"] == []
    assert all(not str(edge.get("cite") or "").startswith("packages/demo/") for edge in seeded["edges"])
    missing = people_map(seed="0000000108")
    assert missing["found"] is False
    assert missing["edges"] == []
    assert missing["display"]["empty"] == "Not in this clone"

    desk = ml_desk()
    assert desk["title"] == "ML desk"
    assert desk["banner"] == "Model not updated — kept current"
    assert desk["not_a_promote"] is True
    assert desk["promote"] is False
    assert desk["package_score"] is None
    assert desk["scores"] == []
    assert desk["train_enabled"] is False
    locked = refuse_ml_train()
    assert locked["ok"] is False
    assert locked["promote"] is False
    assert "stays locked" in locked["error"]

    src = KERNEL.read_text(encoding="utf-8")
    assert "import sqlite3" not in src
    assert "ui/people_map.v0.json" in src
    assert "fraudforge.ui.people_map.v0" in src
    assert "ui/people_map.v0.json" in src
    assert "_feedstock_graph" not in src
    server_src = SERVER.read_text(encoding="utf-8")
    assert "import sqlite3" not in server_src

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_map = client.get("/api/people-map")
    assert via_map.status_code == 200
    assert via_map.json()["people_graph_size"] == "UNKNOWN"
    assert via_map.json()["edges"]
    via_seed = client.get("/api/people-map", params={"seed": "0000000881"})
    assert via_seed.status_code == 200
    via_db = client.get("/api/people-map", params={"seed": "nope.db"})
    assert via_db.status_code == 400
    via_db_q = client.get("/api/people-map", params={"db": "/tmp/nope.db"})
    assert via_db_q.status_code == 400
    db_detail = via_db_q.json()["detail"]
    assert db_detail["db"] is False
    assert db_detail["explicit_approval_send"] is False
    assert "does not accept a db path" in db_detail["error"]
    assert "emitter-only" in db_detail["error"]
    via_db_flag = client.get("/api/people-map", params={"--db": "/tmp/nope.db"})
    assert via_db_flag.status_code == 400
    via_desk = client.get("/api/ml-desk")
    assert via_desk.status_code == 200
    assert via_desk.json()["scores"] == []
    assert via_desk.json()["package_score"] is None
    via_train = client.post("/api/ml-desk/train")
    assert via_train.status_code == 403
    via_promote = client.post("/api/ml-desk/promote")
    assert via_promote.status_code == 403
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    also = client.post("/api/send", json={"explicit_approval": True})
    assert also.status_code == 403

    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "People map" in html
    assert "ML desk" in html
    assert "Model not updated — kept current" in html
    assert "Need data snapshot" in html
    assert "Seeds appear here from the snapshot / on-call list." in html
    assert "hunger or closed files" not in html
    assert "explicit approval" not in html
    assert "bot/" not in html
    assert "merge vehicle" not in html
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "/api/people-map" in js
    assert "/api/ml-desk" in js
    assert "lawyer_ready" not in js
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False


def test_uif_ml_desk_live_score(tmp_path: Path):
    """UI-F: Score now / batch use real score_package. Never invent. Promote 403."""
    rebuild = ROOT / "packages" / "demo" / "pkg-20260906-0000000881-v1.md"
    direct = score_package(load_package(rebuild), path=str(rebuild))

    desk = ml_desk()
    assert desk["kernel"] == "ui.kernel.ml_desk"
    assert desk["banner"] == "Model not updated — kept current"
    assert desk["not_a_promote"] is True
    assert desk["promote"] is False
    assert desk["train_enabled"] is False
    assert desk["score_callable"] is True
    assert desk["package_score"] is None
    assert desk["scores"] == []
    assert desk["display"]["empty"] == "—"
    assert desk["display"]["helper"] == "Nothing scored yet"
    assert desk["display"]["score"] == "Score now"
    assert desk["display"]["search"] == "Search cases"
    assert desk["display"]["batch"] == "Score batch"
    assert desk["display"]["cases_empty"] == (
        "No cases — run Demo or Build package first"
    )
    assert desk["display"]["sample"] == "Sample only"
    assert desk["display"]["promote"] == "Promote"
    assert desk["display"]["promote_helper"] == (
        "Promotion gated — Your approval to send stays locked"
    )
    assert any(row.get("npi") == "0000000881" for row in desk["cases"])
    assert all(row.get("package_score") is None for row in desk["cases"])
    assert any(row.get("sample_only") for row in desk["cases"])

    scored = ml_desk_score(query="0000000881")
    assert scored["kernel"] == "packages.strength.score_package"
    assert scored["ok"] is True
    assert scored["scored"] is True
    assert scored["package_score"] == direct.total
    assert scored["strength"]["total"] == direct.total
    assert scored["status"] == "done"
    assert scored["banner"] == "Model not updated — kept current"
    assert scored["promote"] is False
    assert scored["db"] is False
    assert scored["explicit_approval_send"] is False

    missing = ml_desk_score(query="0000000201")
    assert missing["ok"] is False
    assert missing["scored"] is False
    assert missing["package_score"] is None
    assert missing["strength"] is None
    assert missing["status"] == "blocked"
    assert "run Demo or Build package first" in missing["error"]

    empty_q = ml_desk_score(query="")
    assert empty_q["ok"] is False
    assert empty_q["package_score"] is None
    assert empty_q["status"] == "blocked"

    no_batch = ml_desk_score(action="batch", selected=[])
    assert no_batch["ok"] is False
    assert no_batch["scored"] is False
    assert no_batch["package_score"] is None
    assert no_batch["error"] == "Score batch needs a case first"

    batch = ml_desk_score(action="batch", selected=["0000000881"])
    assert batch["scored"] is True
    assert batch["package_score"] == direct.total

    pasted = ml_desk_score(query=load_package(rebuild))
    assert pasted["scored"] is True
    assert pasted["package_score"] == direct.total

    stolen = ml_desk_score(query="/tmp/secret.db")
    assert stolen["ok"] is False
    assert stolen["package_score"] is None
    assert stolen["strength"] is None

    workspace = tmp_path / "builder_out"
    landed = run_builder("ready", out=workspace)
    assert landed["outcome"] == "landed"
    live = ml_desk_score(query="0000000881", out=workspace)
    dest = workspace / "human_review" / "pkg-20260906-0000000881-v1.md"
    live_direct = score_package(load_package(dest), path=str(dest))
    assert live["package_score"] == live_direct.total
    assert live["path"].endswith("human_review/pkg-20260906-0000000881-v1.md")

    locked = refuse_ml_train()
    assert locked["ok"] is False
    assert locked["promote"] is False
    assert locked["error"] == "Promotion gated — Your approval to send stays locked"

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_desk = client.get("/api/ml-desk")
    assert via_desk.status_code == 200
    assert via_desk.json()["package_score"] is None
    via_score = client.post("/api/ml-desk/score", json={"query": "0000000881"})
    assert via_score.status_code == 200
    assert via_score.json()["scored"] is True
    assert via_score.json()["package_score"] == direct.total
    via_batch = client.post(
        "/api/ml-desk/score", json={"action": "batch", "selected": []}
    )
    assert via_batch.status_code == 200
    assert via_batch.json()["scored"] is False
    assert via_batch.json()["package_score"] is None
    via_train = client.post("/api/ml-desk/train")
    assert via_train.status_code == 403
    via_promote = client.post("/api/ml-desk/promote")
    assert via_promote.status_code == 403
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    also = client.post("/api/send", json={"explicit_approval": True})
    assert also.status_code == 403

    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "Score now" in html
    assert "NPI / case / paste" in html
    assert "Nothing scored yet" in html
    assert "Search cases" in html
    assert "Score batch" in html
    assert "No cases — run Demo or Build package first" in html
    assert "Sample only" in html
    assert "Promote" in html
    assert "Promotion gated — Your approval to send stays locked" in html
    assert "Model not updated — kept current" in html
    assert "People map" in html
    assert "ML desk" in html
    assert "explicit approval" not in html
    assert "bot/" not in html
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "/api/ml-desk/score" in js
    assert "STRENGTH_FLOOR" not in js
    assert "Never invent a score" in js
    assert "Running…" in js
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False


def test_uig_buyer_rooms_fail_closed_and_happy_path(tmp_path: Path):
    """UI-G: buyer rooms stay fail-closed. Never invent hits / scores / events."""
    rebuild = ROOT / "packages" / "demo" / "pkg-20260906-0000000881-v1.md"
    direct = score_package(load_package(rebuild), path=str(rebuild))

    empty_search = case_search(query="0000000108")
    assert empty_search["kernel"] == "ui.kernel.case_search"
    assert empty_search["found"] is False
    assert empty_search["cases"] == []
    assert empty_search["invented"] is False
    assert empty_search["package_score"] is None
    assert empty_search["display"]["cases_empty"] == (
        "No cases — run Demo or Build package first"
    )
    assert empty_search["explicit_approval_send"] is False
    assert empty_search["db"] is False

    listed = case_search(query="")
    assert any(row.get("npi") == "0000000881" for row in listed["cases"])
    assert all(row.get("package_score") is None for row in listed["cases"])
    hit = case_search(query="0000000881")
    assert hit["found"] is True
    assert all(row.get("npi") == "0000000881" for row in hit["cases"])
    stolen_search = case_search(query="/tmp/secret.db")
    assert stolen_search["found"] is False
    assert stolen_search["cases"] == []

    board = watch_list()
    assert board["kernel"] == "ui.kernel.watch_list"
    assert board["send"] is False
    assert board["score_is_send"] is False
    assert board["display"]["watch"] == "Watch list · not send"
    assert board["display"]["local"] == (
        "Watch is local interest only — not a send"
    )
    on_call_ids = {row["id"] for row in board["on_call"]}
    assert "0000000201" in on_call_ids
    assert all(row.get("send") is False for row in board["items"])
    watch_ids = {row["id"] for row in board["watch_only"]}
    assert "SYN-0112" not in watch_ids
    workspace = tmp_path / "builder_out"
    pinned = watch_list_pin(npi="0000000881", action="pin", out=workspace)
    assert pinned["ok"] is True
    assert any(row.get("id") == "0000000881" for row in pinned["pins"])
    assert pinned["send"] is False
    assert pinned["explicit_approval"] is False
    assert pinned["explicit_approval_honored"] is False
    assert pinned["ignored_flag"] is False
    named_pin = watch_list_pin(
        npi="0000000881",
        action="pin",
        explicit_approval=True,
        extra={"explicit_approval_send_enabled": True},
        out=workspace,
    )
    assert named_pin["ok"] is True
    assert named_pin["send"] is False
    assert named_pin["explicit_approval"] is False
    assert named_pin["explicit_approval_honored"] is False
    assert named_pin["ignored_flag"] is True
    assert named_pin["sent_written"] is False
    bad_pin = watch_list_pin(npi="/tmp/secret.db", action="pin", out=workspace)
    assert bad_pin["ok"] is False
    assert all(row.get("id") != "/tmp/secret.db" for row in bad_pin["pins"])
    assert bad_pin["ignored_flag"] is False

    ghost = why_this_score(query="")
    assert ghost["scored"] is False
    assert ghost["package_score"] is None
    assert ghost["factors"] == []
    assert ghost["display"]["ghost"] == "No explanation yet — score a case first"
    explained = why_this_score(query="0000000881")
    assert explained["kernel"] == "packages.strength.score_package"
    assert explained["scored"] is True
    assert explained["package_score"] == direct.total
    assert explained["strength"]["total"] == direct.total
    assert explained["invented"] is False
    keys = {row["key"] for row in explained["factors"] if row.get("kind") == "pillar"}
    assert {"evidence", "dates", "graph", "no_scaffold", "provenance", "asks"} <= keys
    missing_why = why_this_score(query="0000000201")
    assert missing_why["scored"] is False
    assert missing_why["package_score"] is None
    assert missing_why["factors"] == []
    stolen_why = why_this_score(query="/tmp/secret.db")
    assert stolen_why["scored"] is False
    assert stolen_why["package_score"] is None

    timeline = enforcement_timeline()
    assert timeline["kernel"] == "ui.kernel.enforcement_timeline"
    assert timeline["invented"] is False
    assert len(timeline["events"]) == 1
    assert timeline["events"][0]["npi"] == "0000000204"
    assert timeline["events"][0]["link_type"] == "review"
    assert timeline["display"]["empty"] == "—"
    assert timeline["display"]["helper"] == ""
    missing_tl = enforcement_timeline(seed="0000000108")
    assert missing_tl["found"] is False
    assert missing_tl["events"] == []
    stolen_tl = enforcement_timeline(seed="nope.db")
    assert stolen_tl["events"] == []

    views = list_workspaces(out=workspace)
    assert views["kernel"] == "ui.kernel.list_workspaces"
    assert views["found"] is False
    assert views["views"] == []
    assert views["cloud"] is False
    assert views["display"]["helper"] == "No saved views yet"
    saved = save_workspace(
        name="Diligence A",
        room="search",
        filters={"q": "0000000881"},
        selected_case="0000000881",
        out=workspace,
    )
    assert saved["ok"] is True
    assert any(row.get("name") == "Diligence A" for row in saved["views"])
    assert saved["explicit_approval"] is False
    assert saved["explicit_approval_honored"] is False
    assert saved["ignored_flag"] is False
    named_ws = save_workspace(
        name="Diligence B",
        room="watch",
        explicit_approval=True,
        extra={"unlock_send": True},
        out=workspace,
    )
    assert named_ws["ok"] is True
    assert named_ws["explicit_approval"] is False
    assert named_ws["explicit_approval_honored"] is False
    assert named_ws["ignored_flag"] is True
    assert named_ws["sent_written"] is False
    assert any(row.get("name") == "Diligence B" for row in named_ws["views"])
    refused_ws = save_workspace(name="/tmp/secret.db", out=workspace)
    assert refused_ws["ok"] is False
    assert all(row.get("name") != "/tmp/secret.db" for row in refused_ws["views"])
    assert refused_ws["ignored_flag"] is False

    peers = similar_npis(npi="0000000881")
    assert peers["kernel"] == "ui.kernel.similar_npis"
    assert peers["wired"] is False
    assert peers["neighbors"] == []
    assert peers["invented"] is False
    assert peers["display"]["helper"] == "not wired yet"
    assert peers["display"]["shell"] == "shell"

    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    via_search = client.get("/api/case-search", params={"q": "0000000881"})
    assert via_search.status_code == 200
    assert via_search.json()["found"] is True
    via_search_db = client.get("/api/case-search", params={"db": "/tmp/nope.db"})
    assert via_search_db.status_code == 400
    via_watch = client.get("/api/watch-list")
    assert via_watch.status_code == 200
    assert via_watch.json()["send"] is False
    via_watch_db = client.get("/api/watch-list", params={"db": "/tmp/nope.db"})
    assert via_watch_db.status_code == 400
    via_why = client.get("/api/why-this-score")
    assert via_why.status_code == 200
    assert via_why.json()["scored"] is False
    assert via_why.json()["package_score"] is None
    via_why_hit = client.get("/api/why-this-score", params={"q": "0000000881"})
    assert via_why_hit.status_code == 200
    assert via_why_hit.json()["package_score"] == direct.total
    via_why_db = client.get("/api/why-this-score", params={"db": "/tmp/nope.db"})
    assert via_why_db.status_code == 400
    via_tl = client.get("/api/enforcement-timeline")
    assert via_tl.status_code == 200
    assert len(via_tl.json()["events"]) == 1
    assert via_tl.json()["events"][0]["npi"] == "0000000204"
    via_tl_db = client.get("/api/enforcement-timeline", params={"db": "/tmp/nope.db"})
    assert via_tl_db.status_code == 400
    via_ws = client.get("/api/workspaces")
    assert via_ws.status_code == 200
    via_ws_db = client.get("/api/workspaces", params={"db": "/tmp/nope.db"})
    assert via_ws_db.status_code == 400
    via_similar = client.get("/api/similar-npis", params={"npi": "0000000881"})
    assert via_similar.status_code == 200
    assert via_similar.json()["wired"] is False
    assert via_similar.json()["neighbors"] == []
    via_similar_db = client.get("/api/similar-npis", params={"db": "/tmp/nope.db"})
    assert via_similar_db.status_code == 400
    via_watch_pin = client.post(
        "/api/watch-list",
        json={"npi": "0000000881", "action": "pin", "explicit_approval": True},
    )
    assert via_watch_pin.status_code == 200
    watch_pin = via_watch_pin.json()
    assert watch_pin["ok"] is True
    assert watch_pin["send"] is False
    assert watch_pin["explicit_approval"] is False
    assert watch_pin["explicit_approval_honored"] is False
    assert watch_pin["ignored_flag"] is True
    assert watch_pin["sent_written"] is False
    via_ws_create = client.post(
        "/api/workspaces",
        json={"name": "Diligence C", "room": "search", "explicit_approval": True},
    )
    assert via_ws_create.status_code == 200
    ws_create = via_ws_create.json()
    assert ws_create["ok"] is True
    assert ws_create["explicit_approval"] is False
    assert ws_create["explicit_approval_honored"] is False
    assert ws_create["ignored_flag"] is True
    assert ws_create["sent_written"] is False
    via_train = client.post("/api/ml-desk/train")
    assert via_train.status_code == 403
    via_promote = client.post("/api/ml-desk/promote")
    assert via_promote.status_code == 403
    named = client.post("/api/commercial/send", json={"explicit_approval": True})
    assert named.status_code == 403
    also = client.post("/api/send", json={"explicit_approval": True})
    assert also.status_code == 403

    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "Case search" in html
    assert "Watch list" in html
    assert "Why this score" in html
    assert "Enforcement timeline" in html
    assert "Saved workspaces" in html
    assert "Similar NPIs" in html
    assert "No cases — run Demo or Build package first" in html
    assert "No explanation yet — score a case first" in html
    assert "Watch is local interest only — not a send" in html
    assert "not wired yet" in html
    assert 'data-room="case-search"' in html
    assert 'data-forge="buyer-room"' in html
    assert "explicit approval" not in html
    assert "LEAD" not in html
    assert "bot/" not in html
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    assert "/api/case-search" in js
    assert "/api/watch-list" in js
    assert "/api/why-this-score" in js
    assert "/api/enforcement-timeline" in js
    assert "/api/workspaces" in js
    assert "/api/similar-npis" in js
    assert "STRENGTH_FLOOR" not in js
    assert "Never invent a score" in js
    assert js.count("const strengthEl =") == 1
    send = refuse_send(explicit_approval=True)
    assert send["ok"] is False
    assert send["sent_written"] is False
