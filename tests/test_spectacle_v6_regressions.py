"""Regression tests for the detection UI Skeptic softs.

1  GETs never write lead files
2  lead JSON symlinks are skipped, never followed
3  error bodies (incl. the train/promote 403) carry no absolute paths
4  #constructor / #__proto__ / #toString cannot blank the page (Set, not object)
5  package builder --out inbox refusal is case-insensitive
6  request body / query size caps (413) and no echo of huge queries
7  README names detection, scoring, and CSV/JSON export
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import ui.kernel as kernel
from packages.package_builder import BuilderError, refuse_sent_target
from ui.server import MAX_BODY_BYTES, MAX_QUERY_BYTES, app

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "ui" / "static" / "app.js"
BASE = "http://127.0.0.1:8765"
ABS_PATH_RE = re.compile(r"(?<![\w$~.])/(?:tmp|home|Users|var|private|root|workspace)/")


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ws = tmp_path / "ws"
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(ws))
    return ws


@pytest.fixture()
def client(workspace: Path) -> TestClient:
    return TestClient(app, base_url=BASE)


def _no_abs(text: str, *extra: Path) -> None:
    for needle in (str(ROOT), str(Path.home()), *(str(p) for p in extra)):
        assert needle not in text, "absolute path leaked"
    assert not ABS_PATH_RE.search(text), "absolute path leaked"


def test_1_gets_never_write_lead_files(client: TestClient, workspace: Path) -> None:
    for path in ("/api/home", "/api/detection", "/api/guide", "/api/how-to-run", "/api/health"):
        assert client.get(path).status_code == 200, path
        client.get(
            path,
            headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "image"},
        )
    assert not (workspace / kernel.DETECTION_LEADS_JSON).exists()
    assert client.get("/api/commercial").status_code == 404
    assert client.post("/api/run/commercial", json={}).status_code == 404


def test_1_kernel_status_does_not_write(workspace: Path) -> None:
    kernel.detection_status()
    kernel.home()
    assert not (workspace / kernel.DETECTION_LEADS_JSON).exists()


def test_2_lead_symlink_is_not_followed(workspace: Path, tmp_path: Path) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"leads": [{"npi": "0000000999", "rank": 1}]}), encoding="utf-8")
    (workspace / kernel.DETECTION_LEADS_JSON).symlink_to(outside)
    loaded = kernel._load_detection_leads(out=workspace)
    assert loaded == []
    exported = kernel.detection_export(fmt="json", out=workspace)
    assert exported["ok"] is False
    assert "0000000999" not in json.dumps(exported)


def test_2_plain_file_inside_rejects_links_and_escapes(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    real = root / "pkg-a.md"
    real.write_text("x", encoding="utf-8")
    outside = tmp_path / "pkg-b.md"
    outside.write_text("y", encoding="utf-8")
    inside_link = root / "pkg-link.md"
    inside_link.symlink_to(real)
    escape_link = root / "pkg-escape.md"
    escape_link.symlink_to(outside)
    assert kernel.plain_file_inside(real, [root])
    assert not kernel.plain_file_inside(inside_link, [root])
    assert not kernel.plain_file_inside(escape_link, [root])
    assert not kernel.plain_file_inside(outside, [root])
    assert not kernel.plain_file_inside(root / "missing.md", [root])


def test_3_train_promote_403_has_no_absolute_paths(client: TestClient, workspace: Path) -> None:
    for path in ("/api/ml-desk/train", "/api/ml-desk/promote"):
        for method in ("GET", "POST", "PUT"):
            res = client.request(method, path, json={"explicit_approval": True})
            assert res.status_code == 403
            _no_abs(res.text, workspace, workspace.resolve())


def test_3_every_error_body_is_path_free(client: TestClient, workspace: Path) -> None:
    cases = [
        ("GET", "/api/health", {"headers": {"Host": "evil.test"}}),
        ("POST", "/api/detection/export", {"json": {"format": "csv"}, "headers": {"Origin": "http://evil.test"}}),
        ("POST", "/api/detection/export", {"content": b"format=csv", "headers": {"Content-Type": "text/plain"}}),
        ("POST", "/api/send", {"json": {"explicit_approval": True}}),
        ("POST", "/api/commercial/send", {"json": {}}),
        ("POST", "/api/outreach", {"json": {}}),
        ("GET", "/api/home?db=1", {}),
        ("GET", "/api/detection?q=" + "x" * (MAX_QUERY_BYTES + 10), {}),
        ("GET", "/api/nope", {}),
        ("POST", "/api/detection/score", {"json": {"model": "a\x00b.json"}}),
    ]
    for method, path, kwargs in cases:
        res = client.request(method, path, **kwargs)
        assert res.status_code < 500, (method, path[:40])
        _no_abs(res.text, workspace, workspace.resolve())


def test_4_tab_routing_uses_a_set_not_an_object() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "const allowed = new Set([" in js
    assert "allowed.has(initial)" in js
    assert not re.search(r"\ballowed\[", js)


def test_4_prototype_names_are_not_tabs_in_node() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    js = APP_JS.read_text(encoding="utf-8")
    start = js.index("const allowed = new Set([")
    end = js.index("]);", start) + 3
    snippet = js[start:end] + """
const bad = ["constructor", "__proto__", "toString", "hasOwnProperty", "valueOf"];
const leaked = bad.filter((name) => allowed.has(name));
if (leaked.length || !allowed.has("home") || !allowed.has("detect")) { console.log(JSON.stringify(leaked)); process.exit(1); }
"""
    proc = subprocess.run([node, "-e", snippet], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    "rel",
    [
        "packages/INBOX/human_review",
        "Packages/Inbox",
        "PACKAGES/INBOX/draft_package",
        "counsel/INBOX/human_review",
        "Counsel/Inbox",
        "packages/builder_out/SENT",
        "packages/builder_out/Sent/x",
    ],
)
def test_5_inbox_refusal_is_case_insensitive(rel: str) -> None:
    with pytest.raises(BuilderError):
        refuse_sent_target(ROOT / rel, root=ROOT)


def test_5_case_variant_root_is_still_relative(tmp_path: Path) -> None:
    root = tmp_path / "Repo"
    root.mkdir()
    with pytest.raises(BuilderError):
        refuse_sent_target(tmp_path / "REPO" / "packages" / "Inbox", root=root)
    refuse_sent_target(root / "packages" / "builder_out", root=root)


def test_6_oversized_body_is_413(client: TestClient, workspace: Path) -> None:
    filler = "A" * (MAX_BODY_BYTES + 100)
    body = json.dumps({"format": "csv", "note": filler}).encode()
    res = client.post("/api/detection/export", content=body, headers={"Content-Type": "application/json"})
    assert res.status_code == 413
    assert "AAAAAAAAAA" not in res.text and len(res.content) < 1000
    assert res.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in res.headers["Content-Security-Policy"]
    assert not (workspace / "detection-leads.csv").exists()


def test_6_chunked_body_without_length_is_capped(client: TestClient) -> None:
    def chunks():
        yield b'{"format": "csv", "note": "'
        for _ in range(20):
            yield b"B" * 65536
        yield b'"}'

    res = client.post("/api/detection/export", content=chunks(), headers={"Content-Type": "application/json"})
    assert res.status_code == 413
    assert "BBBBBBBB" not in res.text


def test_6_oversized_query_is_413_without_echo(client: TestClient) -> None:
    needle = "Q" * (MAX_QUERY_BYTES + 1)
    res = client.get("/api/home?q=" + needle)
    assert res.status_code == 413
    assert "QQQQQQQQ" not in res.text


def test_7_readme_names_detection_and_lead_export() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "What's here, and what's not" in readme
    assert "synthetic" in readme.lower()
    assert "CSV" in readme and "JSON" in readme
    assert "python -m detection.cli" in readme
    assert "Export CSV" in (ROOT / "ui" / "static" / "index.html").read_text(encoding="utf-8")


def test_7_demo_script_is_executable_and_parses() -> None:
    script = ROOT / "scripts" / "demo.sh"
    if not script.is_file():
        pytest.skip("demo script is owned by another cleanup lane")
    assert script.stat().st_mode & 0o111
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash not installed")
    assert subprocess.run([bash, "-n", str(script)]).returncode == 0
