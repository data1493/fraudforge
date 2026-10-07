#!/usr/bin/env python3
"""Fail unless every PR-branch commit uses the repository owner's noreply identity.

Checks commits reachable from HEAD that are not contained in origin/main,
including merge commits. A GitHub-created merge is accepted only when its
committer is GitHub <noreply@github.com> and its author is the allowed
noreply identity. An "Update branch" merge authored with a personal email
fails. The root commit on main is out of scope.

The owner handle is not stored in this file. It comes from
``FF_COMMIT_OWNER``, else ``GITHUB_REPOSITORY_OWNER`` (set by GitHub
Actions), else the ``github.com/<owner>/`` part of the ``origin`` remote.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[1]

OWNER_ENV = "FF_COMMIT_OWNER"
_GITHUB_EMAIL = "noreply@github.com"
_GITHUB_NAME = "GitHub"
_NOREPLY_DOMAIN = "users.noreply.github.com"
_REMOTE_OWNER = re.compile(r"github\.com[:/]+([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/")
_BY_TRAILER = re.compile(r"(?im)^[ \t]*([A-Za-z][A-Za-z0-9-]*)-by:[ \t]*(.*)$")
_TRAILER = re.compile(r"(?im)^[ \t]*[A-Za-z][A-Za-z0-9-]*:[ \t]*(.*)$")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def is_noreply_address(email: str, owner: str) -> bool:
    """True only for ``[digits+]<owner>@users.noreply.github.com``."""
    if not owner:
        return False
    pattern = r"(?:\d+\+)?" + re.escape(owner.lower()) + "@" + re.escape(_NOREPLY_DOMAIN)
    return re.fullmatch(pattern, email.strip().lower()) is not None


def _name_ok(name: str, owner: str) -> bool:
    return name.strip() in {owner, _GITHUB_NAME}


def _trailer_findings(sha: str, body: str, owner: str) -> list[str]:
    findings: list[str] = []
    for line in body.splitlines():
        byline = _BY_TRAILER.match(line)
        trailer = _TRAILER.match(line)
        if byline is None and trailer is None:
            continue
        emails = _EMAIL.findall(line)
        if byline is not None:
            raw_name = byline.group(2)
            if "<" in raw_name:
                raw_name = raw_name[: raw_name.rfind("<")]
            if (
                not _name_ok(raw_name, owner)
                or not emails
                or any(not is_noreply_address(email, owner) for email in emails)
            ):
                findings.append(f"{sha}: trailer")
            continue
        if emails and any(not is_noreply_address(email, owner) for email in emails):
            findings.append(f"{sha}: trailer")
    return findings


def _committer_ok(name: str, email: str, owner: str) -> bool:
    if name.strip() == _GITHUB_NAME and email.strip().lower() == _GITHUB_EMAIL:
        return True
    return is_noreply_address(email, owner) and _name_ok(name, owner)


def audit(rows: list[dict[str, str]], owner: str) -> list[str]:
    findings: list[str] = []
    for row in rows:
        sha = row["sha"]
        if not is_noreply_address(row["author_email"], owner) or not _name_ok(row["author_name"], owner):
            findings.append(f"{sha}: author")
        if not _committer_ok(row["committer_name"], row["committer_email"], owner):
            findings.append(f"{sha}: committer")
        findings.extend(_trailer_findings(sha, row.get("body") or "", owner))
    return findings


def _git(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )


def commits_not_on_base(root: Path, base_ref: str = "origin/main") -> list[dict[str, str]]:
    listed = _git(root, ["rev-list", "HEAD", "--not", base_ref])
    if listed.returncode != 0:
        raise RuntimeError(listed.stderr.strip() or "git rev-list failed")
    rows: list[dict[str, str]] = []
    for sha in listed.stdout.split():
        shown = _git(
            root,
            ["log", "-1", "--format=%an%x1f%ae%x1f%cn%x1f%ce%x1f%B", sha],
        )
        if shown.returncode != 0:
            raise RuntimeError(shown.stderr.strip() or "git log failed")
        author_name, author_email, committer_name, committer_email, body = (
            shown.stdout.split("\x1f", 4)
        )
        rows.append(
            {
                "sha": sha,
                "author_name": author_name,
                "author_email": author_email,
                "committer_name": committer_name,
                "committer_email": committer_email,
                "body": body,
            }
        )
    return rows


def resolve_owner(root: Path, environ: Mapping[str, str] | None = None) -> str:
    """The repository owner handle, from the environment or the origin remote."""
    env = os.environ if environ is None else environ
    for key in (OWNER_ENV, "GITHUB_REPOSITORY_OWNER"):
        value = (env.get(key) or "").strip()
        if value:
            return value
    remote = _git(root, ["remote", "get-url", "origin"])
    if remote.returncode == 0:
        match = _REMOTE_OWNER.search(remote.stdout.strip())
        if match:
            return match.group(1)
    return ""


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]).resolve() if argv else ROOT
    base = argv[1] if argv and len(argv) > 1 else "origin/main"
    owner = resolve_owner(root)
    if not owner:
        print(f"commit_emails: owner unknown; set {OWNER_ENV} or add a github.com origin remote")
        return 1
    try:
        rows = commits_not_on_base(root, base)
    except RuntimeError as exc:
        print(f"commit_emails: {exc}")
        return 1
    findings = audit(rows, owner)
    if findings:
        print(f"commit_emails: {len(findings)} finding(s)")
        for row in findings:
            print(row)
        return 1
    print(f"commit_emails: ok ({len(rows)} commit(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
