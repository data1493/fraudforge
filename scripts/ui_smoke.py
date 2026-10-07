#!/usr/bin/env python3
"""Headless browser smoke test for the local app.

Boots ``uvicorn ui.server:app`` in-process on a free localhost port with
``FRAUDFORGE_WORKSPACE`` pointed at a temp dir (so nothing lands in the
tree), opens the page in headless Chromium through Playwright, and checks:

* no JavaScript page errors and no console errors;
* the status pill (``#app-online``) leaves "Checking…";
* every tab opens its own panel and hides the others;
* every enabled ``data-action`` / ``data-run`` button responds without a
  5xx, and the Demo / Build / Review / Commercial buttons finish;
* every send, train, and promote vector still returns 403.

Usage::

    pip install -r requirements-smoke.txt
    python -m playwright install chromium      # once; CI adds --with-deps
    python scripts/ui_smoke.py [--shots DIR] [--chromium PATH]

Exit 0 when everything passes. Not part of ``pytest`` because it needs a
browser; CI runs it as its own step.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKING = "Checking…"
SEND_VECTORS = (
    ("POST", "/api/send"),
    ("POST", "/api/commercial/send"),
    ("POST", "/api/ml-desk/train"),
    ("POST", "/api/ml-desk/promote"),
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    raise RuntimeError(f"server did not answer {url} within {timeout:.0f}s")


def _post_status(url: str) -> int:
    req = urllib.request.Request(
        url,
        data=json.dumps({"explicit_approval": True}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def run(base: str, shots: Path | None, chromium: str | None) -> dict:
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from playwright.sync_api import sync_playwright

    report: dict = {
        "console_errors": [],
        "page_errors": [],
        "server_errors": [],
        "client_errors": [],
        "tabs": {},
        "buttons": {},
    }
    with sync_playwright() as pw:
        launch = {"headless": True}
        if chromium:
            launch["executable_path"] = chromium
        browser = pw.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on(
            "console",
            lambda m: m.type == "error"
            and report["console_errors"].append(f"{m.text} [{(m.location or {}).get('url', '')}]"),
        )
        page.on("pageerror", lambda e: report["page_errors"].append(str(e)))
        page.on(
            "response",
            lambda r: r.status >= 500 and report["server_errors"].append(f"{r.status} {r.url}"),
        )
        page.on(
            "response",
            lambda r: 400 <= r.status < 500
            and report["client_errors"].append(f"{r.status} {r.request.method} {r.url.replace(base, '')}"),
        )
        page.goto(base + "/", wait_until="networkidle")
        pill = page.locator("#app-online")
        try:
            page.wait_for_function(
                "(t) => { const el = document.getElementById('app-online');"
                " return el && el.textContent.trim() !== t; }",
                arg=CHECKING,
                timeout=15000,
            )
        except PlaywrightTimeout:
            pass
        report["status_pill"] = pill.inner_text().strip()
        page.set_default_timeout(10000)

        names = page.eval_on_selector_all("[data-tab]", "els => els.map(e => e.dataset.tab)")
        if report["status_pill"] == CHECKING:
            names = []  # the script never ran; the tab checks would only time out
            report["chips"] = {}
        for name in names:
            page.click(f"[data-tab='{name}']")
            page.wait_for_load_state("networkidle")
            visible = page.eval_on_selector_all(
                "[data-panel]", "els => els.filter(e => !e.hidden).map(e => e.dataset.panel)"
            )
            report["tabs"][name] = {
                "ok": visible == [name] and page.evaluate("location.hash") == "#" + name,
                "visible": visible,
            }
            buttons = page.eval_on_selector_all(
                f"#panel-{name} [data-action]:not([disabled]), #panel-{name} [data-run]:not([disabled])",
                "els => els.map(e => e.dataset.action ? 'action:' + e.dataset.action"
                " : 'run:' + e.dataset.run + ':' + (e.dataset.runMode || e.dataset.runKind || ''))",
            )
            for key in buttons:
                kind, _, rest = key.partition(":")
                if kind == "action":
                    selector = f"#panel-{name} [data-action='{rest}']"
                else:
                    run_name, _, mode = rest.partition(":")
                    selector = f"#panel-{name} [data-run='{run_name}']"
                    if mode:
                        selector += f"[data-run-mode='{mode}'], #panel-{name} [data-run='{run_name}'][data-run-kind='{mode}']"
                if key == "action:download":
                    continue  # opens a file download; covered by the API tests
                before = len(report["server_errors"])
                page.locator(selector).first.click()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(150)
                report["buttons"][f"{name}/{key}"] = len(report["server_errors"]) == before
                if not page.is_visible(f"#panel-{name}"):
                    page.click(f"[data-tab='{name}']")
            if shots is not None:
                page.click(f"[data-tab='{name}']")
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=str(shots / f"tab-{name}.png"), full_page=True)

        # Main one-click chips must leave "Running…" after the buttons above.
        if names:
            report["chips"] = page.eval_on_selector_all(
                "[data-chip]",
                "els => Object.fromEntries(els.map(e => [e.dataset.chip, e.textContent.trim()]))",
            )
        browser.close()
    report["send_vectors"] = {path: _post_status(base + path) for _, path in SEND_VECTORS}
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", type=Path, help="write one full-page PNG per tab here")
    parser.add_argument("--chromium", default=os.environ.get("FF_CHROMIUM"), help="Chromium/Chrome binary")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    port = args.port or _free_port()
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="ff-smoke-") as workspace:
        os.environ["FRAUDFORGE_WORKSPACE"] = workspace
        sys.path.insert(0, str(ROOT))
        import uvicorn  # noqa: PLC0415

        server = uvicorn.Server(
            uvicorn.Config("ui.server:app", host="127.0.0.1", port=port, log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            _wait_for(base + "/api/health")
            report = run(base, args.shots, args.chromium)
        finally:
            server.should_exit = True
            thread.join(timeout=15)
    failures: list[str] = []
    if report["page_errors"]:
        failures.append(f"{len(report['page_errors'])} page error(s)")
    if report["console_errors"]:
        failures.append(f"{len(report['console_errors'])} console error(s)")
    if report["server_errors"]:
        failures.append(f"{len(report['server_errors'])} 5xx response(s)")
    if report.get("status_pill", CHECKING) == CHECKING:
        failures.append("status pill stuck")
    failures += [f"tab {name} did not switch" for name, row in report["tabs"].items() if not row["ok"]]
    failures += [f"button {name} hit a 5xx" for name, ok in report["buttons"].items() if not ok]
    failures += [f"chip {name} stuck running" for name, text in report["chips"].items() if "Running" in text]
    failures += [f"{path} returned {code}, want 403" for path, code in report["send_vectors"].items() if code != 403]
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if failures:
        print("ui_smoke: FAIL — " + "; ".join(failures))
        return 1
    print(f"ui_smoke: ok ({len(report['tabs'])} tabs, {len(report['buttons'])} buttons, pill={report['status_pill']!r})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
