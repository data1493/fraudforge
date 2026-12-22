"""Public markdown must not keep blank fragments from link removal."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", ".venv-gnn", "venv", "__pycache__", ".pytest_cache", "node_modules"}
FENCE = re.compile(r"```.*?```", re.DOTALL)
BLANK_PREP = re.compile(r"\b(?:in|from|under) [.,]")
EMPTY_PARENS = re.compile(r"(?<![A-Za-z0-9_])\(\)")
SEPARATOR = re.compile(r"\|?[\s:|-]+\|?")


def _empty_table_cell(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped:
        return False
    if SEPARATOR.fullmatch(stripped) and "-" in stripped:
        return False
    cells = stripped.split("|")
    if stripped.startswith("|"):
        cells = cells[1:]
    if stripped.endswith("|"):
        cells = cells[:-1]
    return any(cell.strip() == "" for cell in cells)


def prose_problems(root: Path) -> list[str]:
    problems: list[str] = []
    for path in root.rglob("*.md"):
        if any(part in SKIP for part in path.parts):
            continue
        text = FENCE.sub("", path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            if BLANK_PREP.search(line):
                problems.append(f"{rel}:{lineno}: blank-prep")
            if EMPTY_PARENS.search(line):
                problems.append(f"{rel}:{lineno}: empty-parens")
            if _empty_table_cell(line):
                problems.append(f"{rel}:{lineno}: empty-cell")
    return problems


def test_public_markdown_has_no_blank_fragments() -> None:
    assert prose_problems(ROOT) == []


def test_detector_flags_blank_fragments(tmp_path: Path) -> None:
    (tmp_path / "bad.md").write_text(
        "See it in .\n"
        "Taken from .\n"
        "Stored under ,\n"
        "Call () now.\n"
        "| name | value |\n"
        "| --- | --- |\n"
        "| yes | |\n",
        encoding="utf-8",
    )
    (tmp_path / "ok.md").write_text(
        "Use transition() here.\n| a | b |\n| --- | --- |\n",
        encoding="utf-8",
    )
    found = prose_problems(tmp_path)
    assert any(row.startswith("bad.md:") and row.endswith("blank-prep") for row in found)
    assert any(row.startswith("bad.md:") and row.endswith("empty-parens") for row in found)
    assert any(row.startswith("bad.md:") and row.endswith("empty-cell") for row in found)
    assert not any(row.startswith("ok.md:") for row in found)
