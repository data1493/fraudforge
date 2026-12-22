"""Detection-only contract for the post-merge tree.

These checks assume counsel/, commercial/, and the dedicated counsel/commercial
tests are gone, the UI has no send or outreach routes, and lead export is CSV
or JSON. They can fail in a worktree that has not merged the other cleanup
lanes yet.
"""

from __future__ import annotations

import ast
import csv
import io
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DELETE_LANE_TESTS = frozenset(
    {
        "tests/test_counsel_crm.py",
        "tests/test_phase5_commercial.py",
    }
)
SKIP_PARTS = {
    ".git",
    ".venv",
    ".venv-gnn",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
}


def _git_ignored_prefixes(root: Path) -> tuple[str, ...]:
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--others",
                "--ignored",
                "--exclude-standard",
                "--directory",
            ],
            capture_output=True,
            check=False,
        )
    except OSError:
        return ()
    if proc.returncode != 0:
        return ()
    prefixes: list[str] = []
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="surrogateescape").replace("\\", "/").rstrip("/")
        if rel:
            prefixes.append(rel)
    return tuple(prefixes)


def _is_git_ignored(rel: str, prefixes: tuple[str, ...]) -> bool:
    return any(rel == prefix or rel.startswith(prefix + "/") for prefix in prefixes)
FORBIDDEN_IMPORT_ROOTS = frozenset({"counsel", "commercial"})
SEND_OUTREACH_PATHS = (
    "/api/send",
    "/api/send/",
    "/API/SEND",
    "/api/commercial",
    "/api/commercial/send",
    "/api/Commercial/Send/",
    "/api/%73end",
    "/api/%2573end",
    "/api//send",
    "/api/./send",
    "/api/outreach",
    "/api/outreach/send",
    "/api/run/commercial",
    "/api/run/send",
    "/api/run/outreach",
)
LEAD_FIELDS = ["rank", "npi", "score", "profile", "kind", "label"]
BASE = "http://127.0.0.1:8765"


def _python_files() -> list[Path]:
    files: list[Path] = []
    ignored = _git_ignored_prefixes(ROOT)
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        if _is_git_ignored(rel, ignored):
            continue
        if rel in DELETE_LANE_TESTS:
            continue
        files.append(path)
    return files


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_remaining_python_has_no_counsel_or_commercial_imports() -> None:
    hits: list[str] = []
    for path in _python_files():
        bad = sorted(_imported_roots(path) & FORBIDDEN_IMPORT_ROOTS)
        if bad:
            hits.append(f"{path.relative_to(ROOT).as_posix()}: {', '.join(bad)}")
    assert hits == []


def test_counsel_and_commercial_packages_are_absent() -> None:
    assert not (ROOT / "counsel").exists()
    assert not (ROOT / "commercial").exists()


def test_ui_sources_have_no_send_or_outreach_routes() -> None:
    server = (ROOT / "ui" / "server.py").read_text(encoding="utf-8")
    kernel = (ROOT / "ui" / "kernel.py").read_text(encoding="utf-8")
    js = (ROOT / "ui" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    for blob in (server, kernel, js, html):
        assert "/api/send" not in blob
        assert "/api/commercial" not in blob
        assert "/api/outreach" not in blob
        assert "commercial.wrapper" not in blob
        assert "from commercial" not in blob
        assert "from counsel" not in blob
    assert "Export CSV" in html
    assert "Export JSON" in html
    assert "/api/detection/export" in js
    assert "/api/detection/score" in js


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from ui.server import app

    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(tmp_path / "workspace"))
    return TestClient(app, base_url=BASE)


@pytest.mark.parametrize("path", SEND_OUTREACH_PATHS)
def test_send_and_outreach_routes_are_absent(client, path: str) -> None:
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        res = client.request(method, path, json={"explicit_approval": True})
        assert res.status_code == 404, (method, path, res.status_code)


def test_detection_csv_and_json_lead_export(client) -> None:
    status = client.get("/api/detection")
    assert status.status_code == 200
    body = status.json()
    assert body["train_enabled"] is False
    assert body["promote"] is False

    scored = client.post(
        "/api/detection/score",
        json={"profile": "hospice", "kind": "hospice", "synthetic": True},
    )
    assert scored.status_code == 200
    payload = scored.json()
    assert payload["train_enabled"] is False
    assert payload["promote"] is False
    if not payload.get("ok"):
        helper = (payload.get("error") or "") + " " + (payload.get("display") or {}).get(
            "helper", ""
        )
        assert "requirements-ml.txt" in helper or "not available" in helper
        blocked = client.post("/api/detection/export", json={"format": "csv"})
        assert blocked.status_code == 200
        assert blocked.json()["ok"] is False
        return

    assert payload["scored"] is True
    assert payload["leads"]
    assert payload["leads"][0]["label"] == "review lead"

    csv_export = client.post("/api/detection/export", json={"format": "csv"})
    assert csv_export.status_code == 200
    csv_body = csv_export.json()
    assert csv_body["ok"] is True
    assert csv_body["format"] == "csv"
    assert csv_body["filename"] == "detection-leads.csv"
    rows = list(csv.DictReader(io.StringIO(csv_body["body"])))
    assert rows
    assert list(rows[0].keys()) == LEAD_FIELDS
    assert rows[0]["npi"].startswith("0000000")

    json_export = client.post("/api/detection/export", json={"format": "json"})
    assert json_export.status_code == 200
    json_body = json_export.json()
    assert json_body["ok"] is True
    assert json_body["format"] == "json"
    parsed = json.loads(json_body["body"])
    assert parsed["schema"] == "fraudforge.detection.leads.v0"
    assert parsed["count"] == len(payload["leads"])
    assert parsed["leads"][0]["npi"]

    refused = client.post("/api/detection/export", json={"format": "xlsx"})
    assert refused.status_code == 200
    assert refused.json()["ok"] is False
