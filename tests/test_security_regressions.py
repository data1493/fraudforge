"""Regression tests for the detection UI security holes.

B1  quote escape in the SPA and the FastAPI CSRF floor
H1  retrain self-test / hunger ranker on a fresh clone
H2  every server string is escaped before it reaches the page
H3  no absolute paths in API JSON or CLI output
M1  Host / Origin allowlist, JSON-only writes, security headers, lock routes
M2  atomic, locked writes for detection lead files
M3  malformed detection bodies stay clean 4xx
M4  NUL / unexpected errors stay JSON without a traceback
M5  package builder --out refuses live inboxes and any sent dir
Low runtime lock file stays gitignored
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import ui.kernel as kernel
from packages.package_builder import BuilderError, refuse_sent_target
from ui.server import app

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / "ui" / "static" / "app.js"
BASE = "http://127.0.0.1:8765"
SAME_ORIGIN = {"Origin": BASE}


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ws = tmp_path / "ws"
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(ws))
    return ws


@pytest.fixture()
def client(workspace: Path) -> TestClient:
    return TestClient(app, base_url=BASE)


def _js() -> str:
    return APP_JS.read_text(encoding="utf-8")


def _escape_text_source() -> str:
    js = _js()
    start = js.index("function escapeText(value)")
    end = js.index("\n  }\n", start) + 4
    return js[start:end]


def test_b1_escape_text_escapes_single_quote_statically() -> None:
    src = _escape_text_source()
    for needle in ("&amp;", "&lt;", "&gt;", "&quot;", "&#39;"):
        assert needle in src, needle


def test_b1_escape_text_runs_in_node() -> None:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("FF_REQUIRE_NODE"):
            pytest.fail("node is required (FF_REQUIRE_NODE is set) but not on PATH")
        pytest.skip("node not installed; static check above still runs")
    payload = "x' autofocus onfocus='alert(1)\" <img src=x onerror=alert(2)> &"
    script = _escape_text_source() + "\nprocess.stdout.write(escapeText(" + json.dumps(payload) + "));"
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout
    assert "'" not in out and '"' not in out and "<" not in out and ">" not in out
    assert "&#39;" in out and "&lt;img" in out and out.endswith("&amp;")


def test_b1_fastapi_floor_closes_no_content_type_csrf() -> None:
    """>=0.120 was asked for; 0.120-0.131 still parse a body with no Content-Type."""
    text = (ROOT / "ui" / "requirements.txt").read_text(encoding="utf-8")
    match = re.search(r"^fastapi>=0\.(\d+),<1$", text, re.MULTILINE)
    assert match and int(match.group(1)) >= 132, text


def test_b1_installed_fastapi_refuses_missing_content_type(client: TestClient) -> None:
    """Even with the guard bypassed (no Origin), a body with no Content-Type is refused."""
    res = client.post("/api/detection/export", content=b'{"format": "csv"}')
    assert res.status_code in (415, 422)


def test_h1_retrain_self_test_skips_missing_committed_attempt() -> None:
    from retrain.attempt import committed_attempt_path

    assert not committed_attempt_path().is_file(), "fresh clone ships no committed attempt"
    proc = subprocess.run(
        [sys.executable, "-m", "retrain.attempt", "--self-test"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "committed attempt: not in this clone (skipped)" in proc.stdout
    assert "Traceback" not in proc.stderr


def test_h1_ranker_missing_and_malformed_paths(tmp_path: Path) -> None:
    missing = subprocess.run(
        [sys.executable, "-m", "hunger.ranker", "hunger/tickets"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert missing.returncode == 0
    assert "Hunger list empty" in missing.stdout
    assert "Traceback" not in missing.stderr
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    broken = subprocess.run(
        [sys.executable, "-m", "hunger.ranker", str(bad)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert broken.returncode == 2
    assert "not valid JSON" in broken.stderr
    assert "Traceback" not in broken.stderr


def test_h1_scout_runbook_points_at_paths_that_exist() -> None:
    text = (ROOT / "hunger" / "SCOUT_RUNBOOK.md").read_text(encoding="utf-8")
    assert "python -m hunger.ranker hunger/fixtures/seed_tickets.json" in text
    assert (ROOT / "hunger" / "fixtures" / "seed_tickets.json").is_file()


def test_h2_lead_rows_use_text_content_and_escape() -> None:
    js = _js()
    start = js.index("function renderLeads(")
    body = js[start : js.index("async function loadHome", start)]
    assert "escapeText(row.rank)" in body
    assert "escapeText(row.npi" in body
    assert "escapeText(row.score)" in body
    assert "textContent" in body
    assert "innerHTML = \"\"" in body or 'innerHTML = ""' in body


def test_h2_no_unescaped_known_payload_fields() -> None:
    js = _js()
    assert "innerHTML = line" not in js
    assert "innerHTML = row" not in js


def _all_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _all_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _all_strings(item)


def test_h3_api_json_has_no_absolute_paths(client: TestClient, workspace: Path) -> None:
    bodies = []
    for path in ("/api/health", "/api/home", "/api/guide", "/api/how-to-run", "/api/detection"):
        res = client.get(path)
        assert res.status_code == 200, path
        bodies.append((path, res.json()))
    scored = client.post(
        "/api/detection/score",
        json={"profile": "hospice", "kind": "hospice", "synthetic": True},
        headers=SAME_ORIGIN,
    )
    assert scored.status_code == 200
    bodies.append(("score", scored.json()))
    exported = client.post("/api/detection/export", json={"format": "csv"}, headers=SAME_ORIGIN)
    assert exported.status_code == 200
    bodies.append(("export", exported.json()))
    forbidden = [str(workspace.resolve()), str(ROOT.resolve()), str(Path.home().resolve())]
    for path, body in bodies:
        for text in _all_strings(body):
            for bad in forbidden:
                assert bad not in text, f"{path}: {text[:120]}"


@pytest.mark.parametrize(
    "module",
    ["packages.strength", "packages.package_builder", "retrain.attempt", "hunger.ranker"],
)
def test_h3_cli_self_tests_print_no_absolute_paths(module: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", module, "--self-test"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout + proc.stderr
    for bad in (str(ROOT.resolve()), "/tmp/", str(Path.home())):
        assert bad not in out, (module, bad)


def test_m1_foreign_host_is_refused(workspace: Path) -> None:
    rebinding = TestClient(app, base_url="http://evil.example:8765")
    assert rebinding.get("/api/health").status_code == 403
    assert rebinding.post("/api/detection/export", json={"format": "csv"}).status_code == 403
    wrong_port = TestClient(app, base_url="http://127.0.0.1:8765")
    res = wrong_port.get("/api/health", headers={"Host": "127.0.0.1:9999"})
    assert res.status_code == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Origin": "http://127.0.0.1:9999"},
        {"Origin": "http://localhost.evil.example:8765"},
        {"Referer": "http://evil.example/page"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_m1_cross_site_writes_are_refused(client: TestClient, headers: dict) -> None:
    for path, body in (
        ("/api/detection/score", {"profile": "hospice", "kind": "hospice", "synthetic": True}),
        ("/api/detection/export", {"format": "csv"}),
    ):
        res = client.post(path, json=body, headers=headers)
        assert res.status_code == 403, (path, headers, res.status_code)


@pytest.mark.parametrize(
    "origin", [BASE, "http://localhost:8765", "http://[::1]:8765", None]
)
def test_m1_same_origin_and_scripts_still_work(client: TestClient, origin: str | None) -> None:
    headers = {"Origin": origin} if origin else {}
    res = client.post("/api/detection/export", json={"format": "json"}, headers=headers)
    assert res.status_code == 200


def test_m1_non_json_bodies_are_refused(client: TestClient) -> None:
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        res = client.post(
            "/api/detection/export",
            content=b'{"format":"csv"}',
            headers={"Content-Type": ctype, **SAME_ORIGIN},
        )
        assert res.status_code == 415, ctype


def test_m1_security_headers_on_every_response(client: TestClient) -> None:
    for path in ("/", "/static/app.js", "/api/health", "/api/nope"):
        res = client.get(path)
        csp = res.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp, path
        assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp, path
        assert res.headers.get("x-frame-options") == "DENY", path
        assert res.headers.get("x-content-type-options") == "nosniff", path


@pytest.mark.parametrize(
    "path",
    [
        "/api/ml-desk/train",
        "/api/ml-desk/promote",
        "/api/ml-desk/promote/",
    ],
)
def test_m1_lock_routes_are_403_for_any_shape(client: TestClient, path: str) -> None:
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        res = client.request(method, path)
        assert res.status_code == 403, (method, path, res.status_code)
    for body, ctype in (
        (b"{bad", "application/json"),
        (b'{"explicit_approval": "yes"}', "application/json"),
        (b"explicit_approval=true", "application/x-www-form-urlencoded"),
        (b'{"explicit_approval": true}', "text/plain"),
    ):
        res = client.post(path, content=body, headers={"Content-Type": ctype})
        assert res.status_code == 403, (path, body, res.status_code)
    hostile = client.post(
        path,
        json={"explicit_approval": True},
        headers={"Origin": "http://evil.example", "X-HTTP-Method-Override": "GET"},
    )
    assert hostile.status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/api/send",
        "/api/commercial/send",
        "/api/commercial",
        "/api/outreach",
        "/api/send/",
        "/API/SEND",
        "/api/Commercial/Send/",
        "/api/%73end",
        "/api/%2573end",
        "/api//send",
        "/api/./send",
        "/api/ml-desk/../send",
        "/api/run/commercial",
        "/api/run/send",
        "/api/run/outreach",
    ],
)
def test_m1_send_and_outreach_routes_are_absent(client: TestClient, path: str) -> None:
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        res = client.request(method, path)
        assert res.status_code == 404, (method, path, res.status_code)


def test_m1_send_refusal_receipt(client: TestClient) -> None:
    res = client.post("/api/send", json={"explicit_approval": True})
    assert res.status_code == 404


def test_m2_concurrent_detection_score_keeps_lead_file(workspace: Path) -> None:
    errors: list[BaseException] = []

    def score() -> None:
        try:
            kernel.detection_score(profile="dme", kind="general", synthetic=True)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=score) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    dest = workspace / kernel.DETECTION_LEADS_JSON
    if dest.is_file():
        payload = json.loads(dest.read_text(encoding="utf-8"))
        assert isinstance(payload.get("leads"), list)
    assert not list(workspace.glob("*.tmp"))


def test_m2_failed_write_keeps_old_file(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    dest = workspace / kernel.DETECTION_LEADS_JSON
    dest.write_text('{"leads": [{"npi": "0000000881"}]}\n', encoding="utf-8")
    before = dest.read_text(encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(kernel.os, "replace", boom)
    with pytest.raises(OSError):
        kernel._store_detection_leads([{"npi": "0000000001"}], out=workspace)
    assert dest.read_text(encoding="utf-8") == before
    assert not list(workspace.glob("*.tmp"))


def test_m3_malformed_score_body_is_clean_4xx(client: TestClient) -> None:
    res = client.post(
        "/api/detection/score",
        content=b"{not json",
        headers={"Content-Type": "application/json", **SAME_ORIGIN},
    )
    assert res.status_code in {400, 422}
    assert "Traceback" not in res.text


def test_m4_nul_byte_model_path_is_clean_400(client: TestClient) -> None:
    res = client.post(
        "/api/detection/score",
        json={"model": "model\x00.json", "synthetic": True},
        headers=SAME_ORIGIN,
    )
    assert res.status_code == 400
    assert "Traceback" not in res.text


def test_m4_unexpected_error_hides_internals(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import ui.server as server

    def explode() -> dict:
        raise RuntimeError("secret /very/internal/path")

    monkeypatch.setattr(server, "health", explode)
    quiet = TestClient(app, base_url=BASE, raise_server_exceptions=False)
    res = quiet.get("/api/health")
    assert res.status_code == 500
    assert "internal/path" not in res.text and "Traceback" not in res.text
    assert res.json()["detail"]["error"].startswith("Internal error")


@pytest.mark.parametrize(
    "rel",
    [
        "packages/inbox/sent",
        "packages/inbox/human_review",
        "packages/inbox",
        "counsel/inbox/send",
        "counsel/inbox/sent",
        "counsel/inbox/human_review",
        "packages/builder_out/sent",
        "packages/inbox/../inbox/sent",
    ],
)
def test_m5_builder_out_refuses_inboxes_and_sent(rel: str) -> None:
    with pytest.raises(BuilderError):
        refuse_sent_target(ROOT / rel, root=ROOT)


def test_m5_builder_out_refuses_outside_sent_and_symlinks(tmp_path: Path) -> None:
    with pytest.raises(BuilderError, match="sent"):
        refuse_sent_target(tmp_path / "x" / "sent", root=ROOT)
    link = tmp_path / "link"
    link.symlink_to(ROOT / "packages" / "inbox")
    with pytest.raises(BuilderError):
        refuse_sent_target(link / "human_review", root=ROOT)
    refuse_sent_target(tmp_path / "builder_out", root=ROOT)
    refuse_sent_target(ROOT / "packages" / "builder_out", root=ROOT)


def test_m5_cli_refuses_counsel_inbox() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.package_builder",
            "--from-json",
            "packages/demo/feedstock/demo-0000000881-ready.json",
            "--out",
            "counsel/inbox/human_review",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "never writes under counsel/inbox/" in proc.stderr
    review = ROOT / "counsel" / "inbox" / "human_review"
    assert not review.exists() or not list(review.glob("pkg-*.md"))


def test_low_runtime_lock_file_is_gitignored() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".ui_state.lock" in text
