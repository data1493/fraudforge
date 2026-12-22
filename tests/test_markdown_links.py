"""Relative links in Markdown must resolve to a file or directory in this tree."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", ".venv-gnn", "venv", "__pycache__", ".pytest_cache"}
FENCE = re.compile(r"```.*?```", re.S)
INLINE = re.compile(r"!\[[^\[\]]*\]\(([^)\s]+)|(?<!!)\[([^\[\]]*)\]\(([^)\s]+)")
REFDEF = re.compile(r"^\[[^\]]+\]:\s+(\S+)\s*$", re.M)


def broken_markdown_links(root: Path) -> list[str]:
    broken: list[str] = []
    for path in root.rglob("*.md"):
        if any(part in SKIP for part in path.parts):
            continue
        text = FENCE.sub("", path.read_text(encoding="utf-8"))
        targets = [match.group(1) or match.group(3) for match in INLINE.finditer(text)]
        targets.extend(match.group(1) for match in REFDEF.finditer(text))
        for target in targets:
            raw = target.strip().strip("<>")
            if not raw or raw.startswith(("#", "mailto:", "http://", "https://")):
                continue
            raw = raw.split("#", 1)[0]
            if not raw:
                continue
            dest = (root / raw[1:]) if raw.startswith("/") else (path.parent / raw)
            try:
                dest = dest.resolve()
            except OSError:
                broken.append(f"{path.relative_to(root)} -> {target}")
                continue
            if not dest.exists():
                broken.append(f"{path.relative_to(root).as_posix()} -> {target}")
    return broken


def test_no_broken_relative_markdown_links() -> None:
    assert broken_markdown_links(ROOT) == []
