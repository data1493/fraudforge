"""Regenerate the README hero screenshot and demo GIF from the synthetic fixtures.

    pip install -r ui/requirements.txt -r requirements-smoke.txt
    python -m playwright install chromium
    python scripts/make_media.py            # writes docs/images/hero-home.png + demo.gif

Needs ffmpeg on PATH. The app runs from a throwaway copy of this checkout
(default workspace, synthetic fixtures only), so nothing here is touched and
the images show repo-relative paths only. Captions are overlaid during the
recording; every number on screen comes from the real app.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "docs" / "images"
VIEWPORT = {"width": 1280, "height": 800}
GIF_LIMIT = 5 * 1024 * 1024
GIF_TARGET = 3 * 1024 * 1024  # aim lower than the hard limit

CAPTION_JS = """
(text) => {
  let el = document.getElementById("ff-caption");
  if (!text) { if (el) el.remove(); return; }
  if (!el) {
    el = document.createElement("div");
    el.id = "ff-caption";
    const s = el.style;
    s.position = "fixed"; s.left = "50%"; s.bottom = "28px"; s.transform = "translateX(-50%)";
    s.zIndex = "9999"; s.padding = "12px 22px"; s.borderRadius = "12px";
    s.background = "rgba(6, 10, 14, 0.92)"; s.color = "#e8fffb";
    s.border = "1px solid rgba(45, 226, 200, 0.55)";
    s.font = "600 20px system-ui, -apple-system, Segoe UI, sans-serif";
    s.boxShadow = "0 10px 30px rgba(0,0,0,0.45)"; s.whiteSpace = "nowrap";
    document.body.appendChild(el);
  }
  el.textContent = text;
}
"""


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
    raise RuntimeError(f"server did not answer {url}")


def _copy_checkout(dest: Path) -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode("utf-8").split("\0")
    for rel in filter(None, listed):
        src = ROOT / rel
        if src.is_file() and not src.is_symlink():
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, target)


def _record(base: str, workdir: Path) -> tuple[Path, Path, float, float]:
    from playwright.sync_api import sync_playwright

    video_dir = workdir / "video"
    hero_raw = workdir / "hero-raw.png"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        started = time.monotonic()
        context = browser.new_context(
            viewport=VIEWPORT, device_scale_factor=1,
            record_video_dir=str(video_dir), record_video_size=VIEWPORT,
        )
        page = context.new_page()
        caption = lambda text: page.evaluate(CAPTION_JS, text)  # noqa: E731
        page.goto(base + "/#home", wait_until="networkidle")
        page.wait_for_function("() => document.getElementById('app-online').textContent.trim() === 'Online'")
        page.wait_for_timeout(300)
        trim = time.monotonic() - started

        caption("FraudForge · local review app · synthetic data only")
        page.wait_for_timeout(2200)

        page.click("[data-tab='demo']")
        caption("1 · Demo: the feedstock gate checks the case data")
        page.click("#panel-demo [data-action='demo-ready']")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1800)
        caption("A weak case is refused on purpose (bounce B11)")
        page.click("#panel-demo [data-action='demo-bounce']")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1800)

        page.click("[data-tab='builder']")
        caption("2 · Build package: a scored draft lands in Drafts")
        page.click("#panel-builder [data-action='builder-ready']")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2400)

        page.click("[data-tab='review']")
        page.wait_for_load_state("networkidle")
        caption("3 · Review: Strength 100/100, floor 70 · a person decides")
        page.wait_for_timeout(1200)
        page.locator("#panel-review [data-action='preview']").first.click()
        page.wait_for_load_state("networkidle")
        page.evaluate("window.scrollTo({top: 360, behavior: 'smooth'})")
        page.wait_for_timeout(2200)

        status = page.evaluate(
            """async () => (await fetch('/api/send', {method: 'POST',
                 headers: {'Content-Type': 'application/json'},
                 body: JSON.stringify({explicit_approval: true})})).status"""
        )
        if status != 403:
            raise RuntimeError(f"/api/send answered {status}, expected 403")
        page.locator("#panel-review [data-action='send']").first.scroll_into_view_if_needed()
        caption(f"4 · Send stays locked: button off, POST /api/send → {status}")
        page.wait_for_timeout(3000)
        end = time.monotonic() - started
        caption("")

        page.click("[data-tab='home']")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(600)
        page.screenshot(path=str(hero_raw))
        context.close()
        browser.close()
    video = next(video_dir.glob("*.webm"))
    return video, hero_raw, trim, end


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args], check=True)


def _to_gif(video: Path, out: Path, trim: float, end: float) -> None:
    ladder = ((960, 8, 128), (960, 7, 96), (880, 7, 96), (800, 6, 64))
    for width, fps, colors in ladder:
        graph = (
            f"fps={fps},scale={width}:-1:flags=lanczos,split[a][b];"
            f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
        )
        _ffmpeg("-ss", f"{trim:.2f}", "-t", f"{end - trim:.2f}", "-i", str(video), "-vf", graph, "-loop", "0",
                "-map_metadata", "-1", str(out))
        if out.stat().st_size <= GIF_TARGET:
            return
    if out.stat().st_size <= GIF_LIMIT:
        return
    raise RuntimeError(f"{out.name} is still over 5 MB")


def _to_png(raw: Path, out: Path) -> None:
    graph = "split[a][b];[a]palettegen=max_colors=256:stats_mode=full[p];[b][p]paletteuse=dither=none"
    _ffmpeg("-i", str(raw), "-vf", graph, "-map_metadata", "-1", "-pix_fmt", "pal8", str(out))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=MEDIA)
    args = parser.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        print("make_media: ffmpeg is required", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ff-media-") as tmp:
        work = Path(tmp)
        repo = work / "repo"
        _copy_checkout(repo)
        env = {k: v for k, v in os.environ.items() if k != "FRAUDFORGE_WORKSPACE"}
        port = _free_port()
        base = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "ui.server:app", "--host", "127.0.0.1",
             "--port", str(port), "--log-level", "warning"],
            cwd=repo, env=env,
        )
        try:
            _wait_for(base + "/api/health")
            video, hero_raw, trim, end = _record(base, work)
        finally:
            server.terminate()
            server.wait(timeout=15)
        _to_gif(video, args.out / "demo.gif", trim, end)
        _to_png(hero_raw, args.out / "hero-home.png")
    for name in ("hero-home.png", "demo.gif"):
        size = (args.out / name).stat().st_size
        print(f"make_media: {name} {size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
