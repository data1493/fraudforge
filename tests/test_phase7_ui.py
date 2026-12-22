"""Phase 7 — detection UI. No external data. No .db. No send or outreach routes.

Not on the stranger lean pytest list. FastAPI is an operator-face extra
(``ui/requirements.txt``). Kernel work is imported, not reimplemented.
These checks follow the post-merge detection-only UI.
"""

from __future__ import annotations

import ast
import csv
import inspect
import io
import json
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")


@pytest.fixture(autouse=True)
def _redirect_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dest = tmp_path / "workspace"
    dest.mkdir()
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(dest))


from ui.kernel import (
    UVICORN_CMD,
    detection_export,
    detection_score,
    detection_status,
    get_started,
    how_to_run,
    refuse_ml_train,
)
from ui.kernel import health as kernel_health
from ui.kernel import home as kernel_home

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "ui"
SERVER = UI_DIR / "server.py"
KERNEL = UI_DIR / "kernel.py"
UI_README = UI_DIR / "README.md"
EXTERNAL_PREFIX = "/path/to/external-data/"
FORBIDDEN_IMPORTS = {
    "sqlite3",
    "duckdb",
    "pandas",
    "numpy",
    "torch",
    "xgboost",
    "smtplib",
    "commercial",
    "counsel",
    "packages",
    "hunger",
}
ABSENT_PATHS = (
    "/api/send",
    "/api/commercial",
    "/api/commercial/send",
    "/api/outreach",
    "/api/run/commercial",
    "/api/run/send",
    "/api/demo/ready",
    "/api/build",
    "/api/review",
    "/api/package",
    "/api/package/download",
    "/api/diligence",
)
BASE = "http://127.0.0.1:8765"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def _client():
    from fastapi.testclient import TestClient

    from ui.server import app

    return TestClient(app, base_url=BASE)


def _assert_absent(client) -> None:
    for path in ABSENT_PATHS:
        res = client.post(path, json={"explicit_approval": True})
        assert res.status_code == 404, path


def test_ui_imports_detection_kernel_not_db_smtp_or_outreach():
    kernel_imports = _imports(KERNEL)
    server_imports = _imports(SERVER)
    assert FORBIDDEN_IMPORTS.intersection(kernel_imports) == set()
    assert FORBIDDEN_IMPORTS.intersection(server_imports) == set()
    src = KERNEL.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    assert "detection_export" in src
    assert "detection_score" in src
    assert "from commercial" not in src
    assert "from counsel" not in src
    assert "from packages" not in src
    assert "/api/send" not in server_src
    assert "/api/commercial" not in server_src
    assert "/api/detection/export" in server_src


def test_health_home_and_docs_stay_on_detection_export():
    info = kernel_health()
    assert info["stranger_cli"] is False
    assert info["kernel_entrypoints_module"] is False
    assert "commercial" not in info["calls"]
    assert info["calls"]["export"] == "ui.kernel.detection_export"
    assert info["calls"]["score"] == "ui.kernel.detection_score"
    landing = kernel_home()
    assert landing["kernel"] == "ui.kernel.home"
    assert landing["ok"] is True
    assert landing["db"] is False
    assert landing["display"]["export_csv"] == "Export CSV"
    assert landing["display"]["export_json"] == "Export JSON"
    ui_readme = UI_README.read_text(encoding="utf-8")
    assert "uvicorn ui.server:app" in ui_readme
    assert "--port 8765" in ui_readme
    assert "CSV or JSON" in ui_readme
    assert EXTERNAL_PREFIX not in ui_readme
    assert "/api/send" not in ui_readme
    assert "/api/commercial" not in ui_readme


def test_home_never_accepts_or_opens_a_db_path():
    sig = inspect.signature(kernel_home)
    assert "db" not in sig.parameters
    assert "db_path" not in sig.parameters
    kernel_src = KERNEL.read_text(encoding="utf-8")
    server_src = SERVER.read_text(encoding="utf-8")
    assert "import sqlite3" not in kernel_src
    assert "import sqlite3" not in server_src
    assert "no ``--db``" in kernel_src or "Emitter-only" in kernel_src
    assert "does not accept a db path" in server_src
    assert "emitter-only" in server_src

    client = _client()
    refused = client.get("/api/home", params={"db": "/tmp/not-a-real.db"})
    assert refused.status_code == 400
    detail = refused.json()["detail"]
    assert detail["db"] is False
    assert "emitter-only" in detail["error"]
    landing = client.get("/api/home")
    assert landing.status_code == 200
    assert landing.json()["db"] is False
    _assert_absent(client)


def test_get_started_and_how_to_run_cover_csv_json_export():
    guide = get_started()
    assert guide["title"] == "Get started"
    assert guide["lede"] == "Follow these steps to score and export leads."
    titles = [step["title"] for step in guide["steps"]]
    assert titles == [
        "Clone the repo",
        "Install & run",
        "Open Home",
        "Score billing leads",
        "Review ranked leads",
        "Export CSV or JSON",
    ]
    assert guide["ctas"] == ["Open Detection", "Score billing leads", "Export CSV"]
    howto = how_to_run()
    assert howto["uvicorn"] == UVICORN_CMD
    assert UVICORN_CMD == "uvicorn ui.server:app --host 127.0.0.1 --port 8765"

    client = _client()
    assert client.get("/api/guide").status_code == 200
    assert client.get("/api/get-started").json()["title"] == "Get started"
    assert client.get("/api/how-to-run").json()["uvicorn"] == UVICORN_CMD
    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "Export CSV or JSON" in html
    assert "Export CSV" in html
    assert "Export JSON" in html
    assert 'data-tab="home"' in html
    assert 'data-tab="detect"' in html
    assert "Commercial" not in html
    assert "Your approval to send" not in html
    _assert_absent(client)


def test_detection_score_and_csv_json_export(tmp_path: Path):
    status = detection_status()
    assert status["train_enabled"] is False
    assert status["promote"] is False
    scored = detection_score(profile="hospice", kind="hospice", synthetic=True, out=tmp_path)
    client = _client()
    via_status = client.get("/api/detection")
    assert via_status.status_code == 200
    via_score = client.post(
        "/api/detection/score",
        json={"profile": "hospice", "kind": "hospice", "synthetic": True},
    )
    assert via_score.status_code == 200
    locked = refuse_ml_train()
    assert locked["ok"] is False
    assert locked["promote"] is False
    assert client.post("/api/ml-desk/train").status_code == 403
    assert client.post("/api/ml-desk/promote").status_code == 403
    _assert_absent(client)

    if not scored.get("ok"):
        helper = (scored.get("error") or "") + " " + (scored.get("display") or {}).get("helper", "")
        assert "requirements-ml.txt" in helper or "not available" in helper
        blocked = detection_export(fmt="csv", out=tmp_path)
        assert blocked["ok"] is False
        return

    assert scored["scored"] is True
    assert scored["leads"]
    csv_payload = detection_export(fmt="csv", out=tmp_path)
    json_payload = detection_export(fmt="json", out=tmp_path)
    assert csv_payload["ok"] is True and csv_payload["format"] == "csv"
    assert json_payload["ok"] is True and json_payload["format"] == "json"
    rows = list(csv.DictReader(io.StringIO(csv_payload["body"])))
    assert list(rows[0].keys()) == ["rank", "npi", "score", "profile", "kind", "label"]
    parsed = json.loads(json_payload["body"])
    assert parsed["schema"] == "fraudforge.detection.leads.v0"
    refused = detection_export(fmt="xlsx", out=tmp_path)
    assert refused["ok"] is False

    via_csv = client.post("/api/detection/export", json={"format": "csv"})
    via_json = client.post("/api/detection/export", json={"format": "json"})
    assert via_csv.status_code == 200 and via_csv.json()["ok"] is True
    assert via_json.status_code == 200 and via_json.json()["format"] == "json"


def test_spa_scores_and_exports_without_send_logic():
    js = (UI_DIR / "static" / "app.js").read_text(encoding="utf-8")
    html = (UI_DIR / "static" / "index.html").read_text(encoding="utf-8")
    assert "/api/detection" in js
    assert "/api/detection/score" in js
    assert "/api/detection/export" in js
    assert "/api/send" not in js
    assert "/api/commercial" not in js
    assert "Export CSV" in html
    assert "Export JSON" in html
    css = (UI_DIR / "static" / "styles.css").read_text(encoding="utf-8")
    assert "#0b0d10" in css or "--bg:" in css
    assert "#3ee0d0" in css or "--cyan:" in css
