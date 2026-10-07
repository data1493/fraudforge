"""Regression tests for the clean-main-v5 hole fixes.

B1  stored XSS via saved-view names (quote escape + name validation + fastapi floor)
H1  retrain self-test / hunger ranker on a fresh clone
H2  every server string is escaped before it reaches innerHTML
H3  no absolute paths in API JSON or CLI output
M1  Host / Origin allowlist, JSON-only writes, security headers, lock routes
M2  atomic, locked writes for the runtime JSON files
M3  malformed fixture → clean 400 (not 500)
M4  NUL / lone-surrogate / unexpected errors → clean 4xx/5xx JSON, no traceback
M5  package builder --out refuses live inboxes and any sent dir
Low ML desk de-dupe, dateless enforcement rows, quiet Review refresh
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


# --------------------------------------------------------------------- B1 ---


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


def test_b1_workspace_attribute_uses_escaped_name() -> None:
    js = _js()
    start = js.index("function renderWorkspaces(data)")
    body = js[start : js.index("async function loadWorkspaces", start)]
    assert 'const name = escapeText(row.name || "—");' in body
    assert "data-workspace='\" +\n          name +" in body


@pytest.mark.parametrize(
    "name",
    [
        "x' autofocus onfocus='alert(1)",
        '"><img src=x onerror=alert(1)>',
        "<script>alert(1)</script>",
        "a" * 65,
        "../etc",
        " ",
        "name\x00nul",
        "emoji 😀",
    ],
)
def test_b1_save_workspace_rejects_unsafe_names(workspace: Path, name: str) -> None:
    result = kernel.save_workspace(name=name, room="home")
    assert result["ok"] is False
    assert result["views"] == []


@pytest.mark.parametrize("name", ["Q3 review", "case-881_v2", "a" * 64, "My.View"])
def test_b1_save_workspace_accepts_safe_names(workspace: Path, name: str) -> None:
    result = kernel.save_workspace(name=name, room="review")
    assert result["ok"] is True
    assert [row["name"] for row in result["views"]] == [name]


def test_b1_stored_payload_rows_are_dropped_on_read(workspace: Path) -> None:
    workspace.mkdir(parents=True)
    (workspace / kernel.WORKSPACES_NAME).write_text(
        json.dumps(
            {
                "views": [
                    {"name": "x' onfocus='alert(1)", "room": "home"},
                    {"name": "ok view", "room": "nope"},
                    {"name": "big", "layout": {"a": "b" * 20000}},
                ]
            }
        ),
        encoding="utf-8",
    )
    views = kernel.list_workspaces()["views"]
    assert [row["name"] for row in views] == ["ok view"]
    assert views[0]["room"] is None


def test_b1_watch_pin_rejects_markup(workspace: Path) -> None:
    bad = kernel.watch_list_pin(npi="<img src=x onerror=alert(1)>")
    assert bad["ok"] is False
    assert kernel.watch_list_pin(npi="0000000881")["ok"] is True
    assert kernel.watch_list_pin(npi="SYN-0881")["ok"] is True


def test_b1_fastapi_floor_closes_no_content_type_csrf() -> None:
    """>=0.120 was asked for; 0.120-0.131 still parse a body with no Content-Type."""
    text = (ROOT / "ui" / "requirements.txt").read_text(encoding="utf-8")
    match = re.search(r"^fastapi>=0\.(\d+),<1$", text, re.MULTILINE)
    assert match and int(match.group(1)) >= 132, text


def test_b1_installed_fastapi_refuses_missing_content_type(client: TestClient) -> None:
    """Even with the guard bypassed (no Origin), a body with no Content-Type is refused."""
    res = client.post("/api/workspaces", content=b'{"name": "nct", "room": "home"}')
    assert res.status_code in (415, 422)
    assert client.get("/api/workspaces").json()["views"] == []


# --------------------------------------------------------------------- H1 ---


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


# --------------------------------------------------------------------- H2 ---

# innerHTML sinks that interpolate server data, and the escaped form each must use.
ESCAPED_SINKS = {
    "renderProgress": 'return "<li>" + escapeText(line) + "</li>";',
    "renderArtifactItems": "escapeText(name) +",
    "renderArtifacts": "escapeText(path) +",
    "runReview": "escapeText(inbox.live_human_review)",
    "renderPreview": "escapeText(line)",
    "renderTileCard": 'escapeText(item.label || "")',
    "loadHunger": "escapeText(subject)",
    "renderMlCases": "const id = escapeText(",
    "renderCaseRows": "const label = escapeText(",
    "renderWatchBoard": 'escapeText(item.label || item.id || "—")',
    "renderEnforcement": 'escapeText(row.label || row.npi || "—")',
    "renderPeopleMap": "escapeText(seed.id)",
}


@pytest.mark.parametrize("func,needle", sorted(ESCAPED_SINKS.items()))
def test_h2_innerhtml_sinks_escape_server_strings(func: str, needle: str) -> None:
    js = _js()
    start = js.index(f"function {func}(")
    nxt = re.search(r"\n  (?:async )?function ", js[start + 10 :])
    body = js[start : start + 10 + (nxt.start() if nxt else len(js))]
    assert needle in body, f"{func} must escape server strings"


def test_h2_no_unescaped_known_payload_fields() -> None:
    """Old raw patterns from the e2e report must not come back."""
    js = _js()
    for raw in (
        '"<td>" + t.id +',
        "\"<li>\" + line + \"</li>\"",
        "data-workspace='\" + row.name",
        "\"<div class='k'>\" +\n      (item.label",
        "\"<span>\" + name + \"</span><span class='bar'>",
    ):
        assert raw not in js, raw


def test_h2_pillar_bars_have_no_inline_style_markup() -> None:
    js = _js()
    start = js.index("function renderPillars(")
    body = js[start : js.index("async function runReview", start)]
    assert "innerHTML" not in body
    assert "style='" not in body and 'style="' not in body


# --------------------------------------------------------------------- H3 ---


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
    assert client.post("/api/demo/ready", headers=SAME_ORIGIN).status_code == 200
    for mode in ("ready", "bounce", "pull"):
        assert client.post("/api/build", json={"mode": mode}, headers=SAME_ORIGIN).status_code == 200
    bodies = []
    for path in (
        "/api/health", "/api/home", "/api/review", "/api/package", "/api/commercial",
        "/api/hunger", "/api/people-map", "/api/ml-desk", "/api/case-search",
        "/api/watch-list", "/api/why-this-score?q=0000000881", "/api/enforcement-timeline",
        "/api/workspaces", "/api/similar-npis", "/api/progress", "/api/artifacts",
    ):
        res = client.get(path)
        assert res.status_code == 200, path
        bodies.append((path, res.json()))
    res = client.post("/api/ml-desk/score", json={"query": "0000000881"}, headers=SAME_ORIGIN)
    bodies.append(("score", res.json()))
    forbidden = [str(workspace.resolve()), str(ROOT.resolve()), str(Path.home().resolve())]
    for path, body in bodies:
        for text in _all_strings(body):
            for bad in forbidden:
                assert bad not in text, f"{path}: {text[:120]}"
    review = dict(bodies)["/api/review"]
    notes = review["strength"]["notes"]
    assert "scored_path=pkg-20260906-0000000881-v1.md" in notes, notes


def test_h3_strength_scored_path_is_relative(tmp_path: Path) -> None:
    from packages.strength import display_path, score_package

    outside = tmp_path / "pkg-20260906-0000000881-v1.md"
    assert display_path(outside) == outside.name
    inside = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000991-v1.md"
    assert display_path(inside) == "packages/fixtures/pkg-20260904-0000000991-v1.md"
    scored = score_package(inside.read_text(encoding="utf-8"), path=str(inside))
    assert "scored_path=packages/fixtures/pkg-20260904-0000000991-v1.md" in scored.notes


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


# --------------------------------------------------------------------- M1 ---


def test_m1_foreign_host_is_refused(workspace: Path) -> None:
    rebinding = TestClient(app, base_url="http://evil.example:8765")
    assert rebinding.get("/api/health").status_code == 403
    assert rebinding.post("/api/watch-list", json={"npi": "0000000881"}).status_code == 403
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
def test_m1_cross_site_writes_are_refused(client: TestClient, workspace: Path, headers: dict) -> None:
    for path, body in (
        ("/api/workspaces", {"name": "csrf", "room": "home"}),
        ("/api/watch-list", {"npi": "0000000881"}),
        ("/api/build", {"mode": "ready"}),
        ("/api/demo/ready", None),
    ):
        res = client.post(path, json=body, headers=headers)
        assert res.status_code == 403, (path, headers, res.status_code)
    assert not (workspace / kernel.WORKSPACES_NAME).exists()
    assert not (workspace / kernel.WATCH_PINS_NAME).exists()


@pytest.mark.parametrize(
    "origin", [BASE, "http://localhost:8765", "http://[::1]:8765", None]
)
def test_m1_same_origin_and_scripts_still_work(client: TestClient, origin: str | None) -> None:
    headers = {"Origin": origin} if origin else {}
    res = client.post("/api/workspaces", json={"name": "mine", "room": "home"}, headers=headers)
    assert res.status_code == 200 and res.json()["ok"] is True


def test_m1_non_json_bodies_are_refused(client: TestClient, workspace: Path) -> None:
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        res = client.post(
            "/api/workspaces",
            content=b'{"name":"csrf","room":"home"}',
            headers={"Content-Type": ctype, **SAME_ORIGIN},
        )
        assert res.status_code == 415, ctype
    assert not (workspace / kernel.WORKSPACES_NAME).exists()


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
        "/api/send", "/api/commercial/send", "/api/ml-desk/train", "/api/ml-desk/promote",
        "/api/send/", "/API/SEND", "/api/Commercial/Send/", "/api/%73end", "/api/%2573end",
        "/api//send", "/api/./send", "/api/ml-desk/../send", "/api/ml-desk/promote/",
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
        path, json={"explicit_approval": True}, headers={"Origin": "http://evil.example", "X-HTTP-Method-Override": "GET"}
    )
    assert hostile.status_code == 403


def test_m1_send_refusal_receipt(client: TestClient) -> None:
    body = client.post("/api/send", json={"explicit_approval": True}).json()["detail"]
    assert body["sent_written"] is False and body["explicit_approval_honored"] is False
    assert body["ignored_flag"] is True


# --------------------------------------------------------------------- M2 ---


def test_m2_concurrent_workspace_saves_keep_every_view(workspace: Path) -> None:
    names = [f"view {i}" for i in range(40)]
    errors: list[BaseException] = []

    def save(name: str) -> None:
        try:
            kernel.save_workspace(name=name, room="home")
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=save, args=(n,)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    data = json.loads((workspace / kernel.WORKSPACES_NAME).read_text(encoding="utf-8"))
    assert sorted(row["name"] for row in data["views"]) == sorted(names)
    assert not list(workspace.glob("*.tmp"))


def test_m2_concurrent_pins_and_progress(workspace: Path) -> None:
    ids = [f"SYN-{i:04d}" for i in range(30)]
    threads = [threading.Thread(target=kernel.watch_list_pin, kwargs={"npi": i}) for i in ids]
    threads += [
        threading.Thread(target=kernel._append_progress, args=(workspace, {"action": "demo", "n": i}))
        for i in range(30)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    pins = json.loads((workspace / kernel.WATCH_PINS_NAME).read_text(encoding="utf-8"))["pins"]
    assert sorted(p["id"] for p in pins) == sorted(ids)
    runs = json.loads((workspace / kernel.PROGRESS_NAME).read_text(encoding="utf-8"))["runs"]
    assert sorted(r["n"] for r in runs) == list(range(30))


def test_m2_failed_write_keeps_old_file(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert kernel.save_workspace(name="keep me", room="home")["ok"] is True
    dest = workspace / kernel.WORKSPACES_NAME
    before = dest.read_text(encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(kernel.os, "replace", boom)
    result = kernel.save_workspace(name="second", room="home")
    assert result["ok"] is False
    assert dest.read_text(encoding="utf-8") == before
    assert not list(workspace.glob("*.tmp"))


# --------------------------------------------------------------------- M3 ---


def test_m3_malformed_builder_fixture_is_clean_400(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "bad-ready.json"
    bad.write_text('{"npi": \n', encoding="utf-8")
    monkeypatch.setattr(kernel, "DEFAULT_READY_JSON", bad)
    res = client.post("/api/build", json={"mode": "ready"}, headers=SAME_ORIGIN)
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert "not valid JSON" in detail["error"]
    assert "Traceback" not in res.text and str(tmp_path) not in res.text


def test_m3_malformed_demo_fixture_is_clean_400(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "bad-demo.json"
    bad.write_text("<<<", encoding="utf-8")
    monkeypatch.setattr(kernel, "READY_JSON_REL", str(bad))
    for path, body in (("/api/demo/ready", None), ("/api/run/demo", {"kind": "ready"})):
        res = client.post(path, json=body, headers=SAME_ORIGIN)
        assert res.status_code == 400, path
        assert "not valid JSON" in res.text and "Traceback" not in res.text


def test_m3_bad_run_kind_or_mode_is_400(client: TestClient) -> None:
    assert client.post("/api/run/demo", json={"kind": "not-a-kind"}).status_code == 400
    assert client.post("/api/run/builder", json={"mode": "not-a-mode"}).status_code == 400
    res = client.post("/api/run/nope")
    assert res.status_code == 404 and "build (or builder)" in res.text


# --------------------------------------------------------------------- M4 ---


def test_m4_nul_byte_paths_are_clean_400(client: TestClient) -> None:
    for path in ("/api/package/download?path=%00", "/api/package?path=a%00b"):
        res = client.get(path)
        assert res.status_code == 400, path
        assert "Traceback" not in res.text


def test_m4_lone_surrogates_never_500(client: TestClient, workspace: Path) -> None:
    raw = b'{"name": "y", "room": "home", "layout": {"a": "\\ud800"}}'
    res = client.post("/api/workspaces", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 400 and res.json()["detail"]["ok"] is False
    assert client.get("/api/workspaces").status_code == 200
    raw = b'{"query": "\\ud800", "action": "score"}'
    res = client.post("/api/ml-desk/score", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code < 500
    raw = b'{"name": "x", "filters": {"a": 1e999}}'
    res = client.post("/api/workspaces", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 400 and res.json()["detail"]["ok"] is False
    assert client.get("/api/workspaces").status_code == 200


def test_m4_unexpected_error_hides_internals(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import ui.server as server

    def explode() -> dict:
        raise RuntimeError("secret /very/internal/path")

    monkeypatch.setattr(server, "list_progress", explode)
    quiet = TestClient(app, base_url=BASE, raise_server_exceptions=False)
    res = quiet.get("/api/progress")
    assert res.status_code == 500
    assert "internal/path" not in res.text and "Traceback" not in res.text
    assert res.json()["detail"]["error"].startswith("Internal error")


# --------------------------------------------------------------------- M5 ---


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
            sys.executable, "-m", "packages.package_builder",
            "--from-json", "packages/demo/feedstock/demo-0000000881-ready.json",
            "--out", "counsel/inbox/human_review",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1
    assert "never writes under counsel/inbox/" in proc.stderr
    assert not list((ROOT / "counsel" / "inbox" / "human_review").glob("pkg-*.md"))


# -------------------------------------------------------------------- Low ---


def test_low_ml_desk_lists_each_case_once(client: TestClient) -> None:
    assert client.post("/api/build", json={"mode": "ready"}).status_code == 200
    cases = client.get("/api/ml-desk").json()["cases"]
    ids = [row["id"] for row in cases]
    assert len(ids) == len(set(ids))
    row = next(r for r in cases if r["id"].endswith("0000000881-v1"))
    assert row["bin"] == "Drafts"


def test_low_enforcement_hides_dateless_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = kernel._load_people_map_snapshot(ROOT)
    assert snapshot is not None
    patched = dict(snapshot)
    patched["enforcement"] = list(snapshot["enforcement"]) + [
        {"enforcement_id": 99, "npi": "0000000204", "person_id": "ao-0204", "link_type": "review"}
    ]
    monkeypatch.setattr(kernel, "_load_people_map_snapshot", lambda root, *a, **k: patched)
    timeline = kernel.enforcement_timeline()
    assert all(row["at"] for row in timeline["events"])
    assert timeline["undated_hidden"] == 1


def test_low_quiet_review_adds_no_progress_row(client: TestClient) -> None:
    assert client.post("/api/build", json={"mode": "ready"}).status_code == 200
    before = len(client.get("/api/progress").json()["rows"])
    quiet = client.get("/api/review?record=0").json()
    assert quiet["found"] is True and isinstance(quiet["strength"]["total"], int)
    assert len(client.get("/api/progress").json()["rows"]) == before
    client.get("/api/review")  # plain GET never records either (Part A #1)
    assert len(client.get("/api/progress").json()["rows"]) == before
    client.post("/api/run/review", json={})
    assert len(client.get("/api/progress").json()["rows"]) == before + 1


def test_low_runtime_lock_file_is_gitignored() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".ui_state.lock" in text
