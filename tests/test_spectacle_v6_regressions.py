"""Regression tests for the spectacle-v6 Skeptic softs (Part A).

1  GETs never write: GET /api/review and GET /api/commercial add no Progress row
2  pkg-*.md symlinks (and a symlinked human_review dir) are skipped, never followed
3  error bodies (incl. the train/promote 403) carry no absolute paths
4  #constructor / #__proto__ / #toString cannot blank the page (Set, not object)
5  package builder --out inbox refusal is case-insensitive
6  a malformed hunger ticket is a clean 400, not a 500
7  request body / query size caps (413) and no echo of huge queries
8  an invalid saved-view name is a 400, and the UI handles it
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
SAME_ORIGIN = {"Origin": BASE}
FIXTURE_991 = ROOT / "packages" / "fixtures" / "pkg-20260904-0000000991-v1.md"
ABS_PATH_RE = re.compile(r"(?<![\w$~.])/(?:tmp|home|Users|var|private|root|workspace)/")


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ws = tmp_path / "ws"
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(ws))
    return ws


@pytest.fixture()
def client(workspace: Path) -> TestClient:
    return TestClient(app, base_url=BASE)


def _rows(client: TestClient) -> int:
    return len(client.get("/api/progress").json()["rows"])


def _no_abs(text: str, *extra: Path) -> None:
    for needle in (str(ROOT), str(Path.home()), *(str(p) for p in extra)):
        assert needle not in text, "absolute path leaked"
    assert not ABS_PATH_RE.search(text), "absolute path leaked"


# ------------------------------------------------------------------ 1 GETs ---


def test_1_gets_never_add_progress_rows(client: TestClient) -> None:
    assert client.post("/api/build", json={"mode": "ready"}).status_code == 200
    before = _rows(client)
    cross_site = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "image", "Referer": "http://evil.test/"}
    for path in ("/api/review", "/api/review?record=1", "/api/commercial", "/api/commercial?record=1"):
        assert client.get(path).status_code == 200, path
        client.get(path, headers=cross_site)
    assert _rows(client) == before
    assert client.post("/api/run/review", json={}).status_code == 200
    assert client.post("/api/run/commercial", json={}).status_code == 200
    assert _rows(client) == before + 2


def test_1_kernel_defaults_do_not_record(workspace: Path) -> None:
    kernel.commercial_surface()
    kernel.review_latest()
    assert not (workspace / ".ui_progress.json").exists()


def test_1_ui_buttons_record_with_post() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert '"/api/run/review", { method: "POST"' in js
    assert '"/api/run/commercial", { method: "POST"' in js
    assert 'api("/api/commercial")' not in js
    assert "record=1" not in js


# --------------------------------------------------------------- 2 symlink ---


def _outside_package(tmp_path: Path) -> tuple[Path, str]:
    marker = "OUTSIDE-SYMLINK-MARKER-7741"
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "pkg-20991231-0000000999-v1.md"
    target.write_text(FIXTURE_991.read_text(encoding="utf-8") + f"\n\n{marker}\n", encoding="utf-8")
    return target, marker


def _all_reads(client: TestClient) -> str:
    paths = (
        "/api/review", "/api/package", "/api/preview", "/api/artifacts", "/api/ml-desk",
        "/api/case-search?q=0000000999", "/api/home", "/api/progress",
        "/api/why-this-score?q=pkg-20991231-0000000999-v1",
    )
    out = [client.get(p).text for p in paths]
    out.append(client.post("/api/ml-desk/score", json={"query": "pkg-20991231-0000000999-v1"}).text)
    dl = client.get("/api/package/download")
    out.append(dl.text if dl.status_code != 200 else dl.content.decode("utf-8", "replace"))
    return "\n".join(out)


def test_2_pkg_symlink_to_outside_file_is_skipped(client: TestClient, workspace: Path, tmp_path: Path) -> None:
    target, marker = _outside_package(tmp_path)
    review = workspace / "human_review"
    review.mkdir(parents=True)
    (review / target.name).symlink_to(target)
    text = _all_reads(client)
    assert marker not in text
    assert "0000000999" not in client.get("/api/artifacts").text
    review_body = client.get("/api/review").json()
    assert review_body["found"] is False
    assert review_body["inbox"]["builder_out_human_review"] == 0
    assert client.get("/api/package/download").status_code == 404


def test_2_symlinked_review_dir_is_not_followed(client: TestClient, workspace: Path, tmp_path: Path) -> None:
    target, marker = _outside_package(tmp_path)
    workspace.mkdir(parents=True)
    (workspace / "human_review").symlink_to(target.parent, target_is_directory=True)
    text = _all_reads(client)
    assert marker not in text
    assert client.get("/api/review").json()["found"] is False


def test_2_real_draft_still_listed_next_to_a_symlink(client: TestClient, workspace: Path, tmp_path: Path) -> None:
    target, marker = _outside_package(tmp_path)
    assert client.post("/api/build", json={"mode": "ready"}).status_code == 200
    (workspace / "human_review" / target.name).symlink_to(target)
    body = client.get("/api/review").json()
    assert body["found"] is True and "0000000881" in json.dumps(body["draft"])
    assert marker not in _all_reads(client)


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


# ------------------------------------------------------------ 3 error paths ---


def test_3_train_promote_403_has_no_absolute_paths(client: TestClient, workspace: Path) -> None:
    client.post("/api/build", json={"mode": "ready"})
    for path in ("/api/ml-desk/train", "/api/ml-desk/promote"):
        for method in ("GET", "POST", "PUT"):
            res = client.request(method, path, json={"explicit_approval": True})
            assert res.status_code == 403
            _no_abs(res.text, workspace, workspace.resolve())


def test_3_every_error_body_is_path_free(client: TestClient, workspace: Path) -> None:
    client.post("/api/build", json={"mode": "ready"})
    cases = [
        ("GET", "/api/health", {"headers": {"Host": "evil.test"}}),
        ("POST", "/api/workspaces", {"json": {"name": "a"}, "headers": {"Origin": "http://evil.test"}}),
        ("POST", "/api/workspaces", {"content": b"name=a", "headers": {"Content-Type": "text/plain"}}),
        ("POST", "/api/workspaces", {"json": {"name": "<b>"}}),
        ("POST", "/api/send", {"json": {"explicit_approval": True}}),
        ("POST", "/api/commercial/send", {"json": {}}),
        ("POST", "/api/run/nope", {}),
        ("POST", "/api/run/demo", {"json": {"kind": "not-a-kind"}}),
        ("POST", "/api/build", {"json": {"mode": "not-a-mode"}}),
        ("GET", "/api/package?path=a%00b", {}),
        ("GET", "/api/package/download?path=../../etc/passwd", {}),
        ("GET", "/api/home?db=1", {}),
        ("GET", "/api/case-search?q=" + "x" * (MAX_QUERY_BYTES + 10), {}),
        ("POST", "/api/watch-list", {"json": {"npi": "<svg>", "action": "pin"}}),
        ("GET", "/api/nope", {}),
    ]
    for method, path, kwargs in cases:
        res = client.request(method, path, **kwargs)
        assert res.status_code < 500, (method, path[:40])
        _no_abs(res.text, workspace, workspace.resolve())


def test_3_hunger_error_is_path_free(client: TestClient, workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    bad = workspace / "bad.json"
    bad.write_text("[{]", encoding="utf-8")
    monkeypatch.setattr(kernel, "DEMO_TICKETS_REL", str(bad))
    res = client.get("/api/hunger")
    assert res.status_code == 400
    _no_abs(res.text, workspace, workspace.resolve())


# ----------------------------------------------------------- 4 hash routes ---


def test_4_tab_routing_uses_a_set_not_an_object() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    assert "const allowed = new Set([" in js
    assert "allowed.has(initial)" in js and "allowed.has(row.room)" in js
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
if (leaked.length || !allowed.has("home")) { console.log(JSON.stringify(leaked)); process.exit(1); }
"""
    proc = subprocess.run([node, "-e", snippet], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


# --------------------------------------------------------- 5 casefold inbox ---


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


# ------------------------------------------------------------ 6 hunger 400 ---


@pytest.mark.parametrize(
    "payload",
    [
        "[{]",
        "[1, 2]",
        json.dumps([{"id": "SYN-1"}]),
        json.dumps([{"id": "SYN-1", "gap_type": "nope", "status": "open"}]),
        "\"just a string\"",
    ],
)
def test_6_malformed_hunger_ticket_is_400(
    client: TestClient, workspace: Path, monkeypatch: pytest.MonkeyPatch, payload: str
) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    bad = workspace / "tickets.json"
    bad.write_text(payload, encoding="utf-8")
    monkeypatch.setattr(kernel, "DEMO_TICKETS_REL", str(bad))
    res = client.get("/api/hunger")
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert detail["ok"] is False and "Demo tickets" in detail["error"]
    assert "Traceback" not in res.text


def test_6_missing_tickets_is_400(client: TestClient, workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kernel, "DEMO_TICKETS_REL", str(workspace / "nope.json"))
    res = client.get("/api/hunger")
    assert res.status_code == 400 and "missing" in res.json()["detail"]["error"]


def test_6_real_tickets_still_rank(client: TestClient) -> None:
    res = client.get("/api/hunger")
    assert res.status_code == 200 and res.json()["tickets"]


# ------------------------------------------------------------- 7 size caps ---


def test_7_oversized_body_is_413(client: TestClient, workspace: Path) -> None:
    filler = "A" * (MAX_BODY_BYTES + 100)
    body = json.dumps({"name": "big", "layout": {"x": filler}}).encode()
    res = client.post("/api/workspaces", content=body, headers={"Content-Type": "application/json"})
    assert res.status_code == 413
    assert "AAAAAAAAAA" not in res.text and len(res.content) < 1000
    assert res.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in res.headers["Content-Security-Policy"]
    assert not (workspace / ".ui_workspaces.json").exists()


def test_7_chunked_body_without_length_is_capped(client: TestClient) -> None:
    def chunks():
        yield b'{"name": "big", "layout": {"x": "'
        for _ in range(20):
            yield b"B" * 65536
        yield b'"}}'

    res = client.post("/api/workspaces", content=chunks(), headers={"Content-Type": "application/json"})
    assert res.status_code == 413
    assert "BBBBBBBB" not in res.text


def test_7_oversized_query_is_413_without_echo(client: TestClient) -> None:
    needle = "Q" * (MAX_QUERY_BYTES + 1)
    for path in ("/api/case-search?q=", "/api/why-this-score?q=", "/api/similar-npis?npi="):
        res = client.get(path + needle)
        assert res.status_code == 413, path
        assert "QQQQQQQQ" not in res.text


def test_7_echoed_queries_are_truncated(client: TestClient) -> None:
    q = "z" * 5000
    for path in ("/api/case-search?q=", "/api/why-this-score?q="):
        res = client.get(path + q)
        assert res.status_code == 200
        assert "z" * (kernel.ECHO_MAX + 1) not in res.text
    res = client.post("/api/ml-desk/score", json={"query": "y" * 50000})
    assert res.status_code == 200
    assert "y" * (kernel.ECHO_MAX + 1) not in res.text


def test_7_normal_requests_still_pass(client: TestClient) -> None:
    assert client.post("/api/workspaces", json={"name": "ok view", "room": "home"}).status_code == 200
    assert client.get("/api/case-search?q=0000000881").status_code == 200


# --------------------------------------------------------- 8 workspace 400 ---


@pytest.mark.parametrize("name", ["", "   ", "<img src=x>", "a'b", "x" * 65, "-lead", "é"])
def test_8_invalid_workspace_name_is_400(client: TestClient, name: str) -> None:
    res = client.post("/api/workspaces", json={"name": name, "room": "home"}, headers=SAME_ORIGIN)
    assert res.status_code == 400
    detail = res.json()["detail"]
    assert detail["ok"] is False and detail["error"]
    assert "invalid" not in detail
    assert isinstance(detail.get("views"), list)
    assert client.get("/api/workspaces").json()["views"] == []


def test_8_valid_workspace_name_is_200(client: TestClient) -> None:
    res = client.post("/api/workspaces", json={"name": "Q3 review_1.a-b", "room": "home"}, headers=SAME_ORIGIN)
    assert res.status_code == 200 and res.json()["ok"] is True


def test_8_ui_handles_400_and_checks_names_first() -> None:
    js = APP_JS.read_text(encoding="utf-8")
    start = js.index("async function saveWorkspace()")
    body = js[start : js.index("function restoreWorkspace", start)]
    assert "WORKSPACE_NAME_RE.test(name)" in body
    assert "err && err.status" in body
    status_branch = body[body.index("err && err.status") : body.index("return;", body.index("err && err.status"))]
    assert "persistLocalWorkspaces" not in status_branch
    assert 'id="workspace-error"' in (ROOT / "ui" / "static" / "index.html").read_text(encoding="utf-8")


def test_8_js_and_python_name_rules_agree() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed")
    js = APP_JS.read_text(encoding="utf-8")
    line = next(l for l in js.splitlines() if "const WORKSPACE_NAME_RE" in l)
    names = ["a", "Q3 review", "x" * 64, "x" * 65, "", " a", "-a", "a<b", "a'b", "a\"b", "a/b", "é", "a.b_c-d"]
    script = line + "\nconst names = " + json.dumps(names) + ";\nconsole.log(JSON.stringify(names.map((n) => WORKSPACE_NAME_RE.test(n))));"
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    js_says = json.loads(proc.stdout)
    py_says = [kernel.valid_workspace_name(n) and n == n.strip() for n in names]
    assert js_says == py_says


# ------------------------------------------------- Part B: README spectacle ---


def test_b_readme_media_exist_and_are_small() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    top = readme[: readme.index("## Prerequisites")]
    for rel, limit in (("docs/images/hero-home.png", 512 * 1024), ("docs/images/demo.gif", 5 * 1024 * 1024)):
        assert f"]({rel})" in top
        assert (ROOT / rel).stat().st_size <= limit, rel
    assert "./scripts/demo.sh" in top
    assert "What's here, and what's not" in top
    assert "synthetic data" in top
    backstory = top[top.index("## Backstory") :]
    assert "private build" in backstory and "not in this repository" in backstory
    assert "2h50m" in backstory and "one H200" in backstory
    assert "overlay weight 0.00" in backstory
    assert "not a working detector" in backstory
    assert "53 minutes" not in readme


def test_b_demo_script_is_executable_and_parses() -> None:
    script = ROOT / "scripts" / "demo.sh"
    assert script.stat().st_mode & 0o111
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash not installed")
    assert subprocess.run([bash, "-n", str(script)]).returncode == 0
