"""The browser bundle must parse and its tabs, panels, and handlers must line up.

pytest cannot run a browser, so this file checks what a browser would trip on:
``node --check`` on app.js, identifier-shaped ids and data-* values in
index.html, and the wiring between tabs, panels, buttons, and the JS handlers.
``scripts/ui_smoke.py`` does the real headless-browser pass in CI.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "ui" / "static"
APP_JS = STATIC / "app.js"
INDEX = STATIC / "index.html"
ID_SHAPE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CHECKED_ATTRS = ("id", "data-tab", "data-panel", "data-run", "data-action", "data-chip", "data-jump", "data-room")


@pytest.fixture(autouse=True)
def _redirect_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep any app writes out of the tree."""
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(tmp_path / "workspace"))


class _Collect(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.elements: list[tuple[str, dict[str, str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append((tag, {key: value or "" for key, value in attrs}))


def _elements() -> list[tuple[str, dict[str, str]]]:
    parser = _Collect()
    parser.feed(INDEX.read_text(encoding="utf-8"))
    return parser.elements


def _values(attr: str) -> list[str]:
    return [attrs[attr] for _, attrs in _elements() if attr in attrs]


def _js() -> str:
    return APP_JS.read_text(encoding="utf-8")


def _js_object_keys(start_marker: str, end_marker: str) -> set[str]:
    """Top-level keys of an object literal (one key per line, or a one-line object)."""
    js = _js()
    start = js.index(start_marker) + len(start_marker)
    body = js[start : js.index(end_marker, start)]
    if "\n" not in body.strip():
        return set(re.findall(r"(?:^|,)\s*\"?([A-Za-z0-9_-]+)\"?\s*:", body.strip()))
    return set(re.findall(r"^\s*\"?([A-Za-z0-9_-]+)\"?\s*:", body, re.MULTILINE))


def test_app_js_parses_with_node() -> None:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("FF_REQUIRE_NODE"):
            pytest.fail("node is required (FF_REQUIRE_NODE is set) but not on PATH")
        pytest.skip("node not installed; CI runs this check with FF_REQUIRE_NODE=1")
    result = subprocess.run([node, "--check", str(APP_JS)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_app_js_has_no_spaced_identifiers() -> None:
    """Catches the bulk-rename damage node would reject, even without node."""
    problems = []
    for lineno, line in enumerate(_js().splitlines(), start=1):
        bare_key = re.match(r"^\s*([A-Za-z_$][\w$]*)\s+([A-Za-z_$][\w$]*)\s*:(?!:)", line)
        if bare_key and bare_key.group(1) not in {"case", "default"}:
            problems.append(lineno)
        if re.search(r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s+[A-Za-z_$][\w$]*\s*=", line):
            problems.append(lineno)
        if re.search(r"\.[A-Za-z_$][\w$]*\s+[A-Za-z_$][\w$]*\s*\)", line) and "typeof" not in line:
            problems.append(lineno)
    assert problems == []


@pytest.mark.parametrize("attr", CHECKED_ATTRS, ids=[a.replace("-", "_") for a in CHECKED_ATTRS])
def test_ids_and_data_values_are_tokens(attr: str) -> None:
    bad = [value for value in _values(attr) if not ID_SHAPE.match(value)]
    assert bad == []


def test_ids_are_unique() -> None:
    ids = _values("id")
    assert len(ids) == len(set(ids))


def test_every_tab_has_one_panel_and_a_js_route() -> None:
    tabs = _values("data-tab")
    panels = {attrs["data-panel"]: attrs.get("id") for _, attrs in _elements() if "data-panel" in attrs}
    js = _js()
    start = js.index("const allowed = new Set([") + len("const allowed = new Set([")
    allowed = set(re.findall(r'"([A-Za-z0-9_-]+)"', js[start : js.index("]);", start)]))
    assert len(tabs) == len(set(tabs))
    assert set(tabs) == set(panels)
    for name in tabs:
        assert panels[name] == f"panel-{name}"
    assert set(tabs) == allowed


def test_jump_targets_are_tabs() -> None:
    tabs = set(_values("data-tab"))
    assert set(_values("data-jump")) <= tabs
    kernel_jumps = set(re.findall(r'"jump":\s*"([^"]*)"', (ROOT / "ui" / "kernel.py").read_text(encoding="utf-8")))
    assert kernel_jumps and kernel_jumps <= tabs


def test_every_action_button_has_a_handler() -> None:
    handlers = _js_object_keys("const run = {", "}[action]")
    actions = set(_values("data-action"))
    assert actions <= handlers
    # Handlers for screen buttons should have a button (download/send are wired too).
    assert handlers - actions == set()


def test_every_run_button_routes_to_a_tab_and_the_api() -> None:
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from ui.server import app  # noqa: PLC0415

    route = _js_object_keys("const TAB_FOR = {", "};")
    runs = set(_values("data-run"))
    assert runs and runs <= route
    assert route <= set(_values("data-tab"))
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    for name in sorted(runs):
        # An unknown action is 404; a known one must not be (no body needed to route).
        response = client.post(f"/api/run/{name}", json={"mode": "ready", "kind": "ready"})
        assert response.status_code != 404, name


def test_status_chips_exist_for_js_kinds() -> None:
    chips = set(_values("data-chip"))
    chip_for = _js()
    start = chip_for.index("const CHIP_FOR = {")
    kinds = set(re.findall(r':\s*"([a-z0-9-]+)"', chip_for[start : chip_for.index("};", start)]))
    assert kinds <= chips


def test_element_ids_used_by_js_exist() -> None:
    ids = set(_values("id"))
    used = set(re.findall(r'getElementById\("([^"]+)"\)', _js()))
    used |= set(re.findall(r'querySelector(?:All)?\("#([A-Za-z0-9_-]+)', _js()))
    assert used - ids == set()


def test_css_id_selectors_exist() -> None:
    ids = set(_values("id"))
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    selectors = re.findall(r"#([A-Za-z][A-Za-z0-9_-]*)(?=[^{}]*\{)", css)
    assert set(selectors) - ids == set()
