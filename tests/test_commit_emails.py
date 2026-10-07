"""PR-branch commit identities must use the repository owner's noreply identity.

The owner here is a placeholder; the real handle is resolved at run time.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from scripts.commit_emails import audit, is_noreply_address, resolve_owner

OWNER = "octo-example"
USERS = "users.noreply.github.com"
GOOD_EMAIL = "1234567+" + OWNER + "@" + USERS
PERSONAL = "dev@personal.example"
GITHUB_NOREPLY = "noreply@github.com"


def _row(**overrides: str) -> dict[str, str]:
    row = {
        "sha": "abc",
        "author_name": OWNER,
        "author_email": GOOD_EMAIL,
        "committer_name": OWNER,
        "committer_email": GOOD_EMAIL,
        "body": "",
    }
    row.update(overrides)
    return row


def test_noreply_predicate() -> None:
    assert is_noreply_address(OWNER + "@" + USERS, OWNER)
    assert is_noreply_address(GOOD_EMAIL, OWNER)
    assert is_noreply_address(GOOD_EMAIL.upper(), OWNER)
    assert is_noreply_address("someone@" + USERS, OWNER) is False
    assert is_noreply_address("123+dev@" + USERS, OWNER) is False
    assert is_noreply_address(OWNER + "@noreply.github.com", OWNER) is False
    assert is_noreply_address("", OWNER) is False
    assert is_noreply_address(PERSONAL, OWNER) is False
    assert is_noreply_address(GITHUB_NOREPLY, OWNER) is False


def test_unknown_owner_never_matches() -> None:
    assert is_noreply_address(GOOD_EMAIL, "") is False
    assert audit([_row()], "") != []


def test_audit_flags_author_and_committer() -> None:
    assert audit([_row()], OWNER) == []
    bad = audit(
        [
            _row(sha="abc", author_email=PERSONAL),
            _row(sha="def", committer_email=PERSONAL),
        ],
        OWNER,
    )
    assert any(row.endswith("author") for row in bad)
    assert any(row.endswith("committer") for row in bad)


def test_github_web_committer_is_allowed() -> None:
    assert audit([_row(committer_name="GitHub", committer_email=GITHUB_NOREPLY)], OWNER) == []


def test_github_noreply_is_not_a_valid_author() -> None:
    bad = audit([_row(author_name="GitHub", author_email=GITHUB_NOREPLY)], OWNER)
    assert any(row.endswith("author") for row in bad)


def test_other_author_name_is_rejected() -> None:
    bad = audit([_row(author_name="Ada")], OWNER)
    assert any(row.endswith("author") for row in bad)


def test_name_with_at_is_rejected() -> None:
    bad = audit([_row(author_name="ada@personal.example")], OWNER)
    assert any(row.endswith("author") for row in bad)


def test_by_trailers_must_use_the_allowed_identity() -> None:
    personal = "Co-authored-by: Ada <ada@personal.example>\n"
    signed = "Signed-off-by: Ada <ada@other.example>\n"
    reported = "Reported-by: Ada <ada@personal.example>\n"
    good = "Co-authored-by: " + OWNER + " <" + GOOD_EMAIL + ">\n"
    assert any(row.endswith("trailer") for row in audit([_row(body=personal)], OWNER))
    assert any(row.endswith("trailer") for row in audit([_row(body=signed)], OWNER))
    assert any(row.endswith("trailer") for row in audit([_row(body=reported)], OWNER))
    assert audit([_row(body=good)], OWNER) == []


def test_update_branch_merge_with_personal_author_fails() -> None:
    """GitHub 'Update branch' merges are audited, not skipped.

    Committer GitHub <noreply@github.com> is allowed. An author address on a
    personal domain is not, so this shape must fail.
    """
    bad = audit(
        [
            _row(
                sha="update-branch",
                author_email=PERSONAL,
                committer_name="GitHub",
                committer_email=GITHUB_NOREPLY,
                body="Update branch\n",
            )
        ],
        OWNER,
    )
    assert any(row.endswith("author") for row in bad)
    assert not any(row.endswith("committer") for row in bad)


def test_owner_resolution_order(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert resolve_owner(tmp_path, {}) == ""
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", "https://github.com/" + OWNER + "/demo.git"],
        check=True,
    )
    assert resolve_owner(tmp_path, {}) == OWNER
    assert resolve_owner(tmp_path, {"GITHUB_REPOSITORY_OWNER": "from-actions"}) == "from-actions"
    assert (
        resolve_owner(tmp_path, {"GITHUB_REPOSITORY_OWNER": "from-actions", "FF_COMMIT_OWNER": "pinned"})
        == "pinned"
    )
