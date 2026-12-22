"""Tests for scripts/leak_check.py.

No real private term appears in this file. The private-term tests use neutral
placeholders, and every parametrized case has an index-based id so test
output never carries a payload. Synthetic generic payloads (fake keys, NPIs,
addresses) are built from pieces at run time so this file itself passes the
generic scan of the repository.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import scripts.leak_check as leak_check
from scripts.leak_check import (
    PRIVATE_FILE_ENV,
    PRIVATE_TEXT_ENV,
    PrivateTermsError,
    generic_findings,
    load_private_terms,
    main,
    normalize,
    parse_private_terms,
    private_findings,
    scan,
)

ROOT = Path(__file__).resolve().parents[1]

# Placeholder private list. Index 1..5 in order; the allow line has no index.
PLACEHOLDER_TERMS = "\n".join(
    [
        "# placeholder list for tests",
        "",
        r"allow: \bquax\s+standard\b",
        "alphaplaceholder",
        "Zeta Example",
        "quax",
        "omega42",
        r"re: XQ-\d{3}\b",
    ]
)
PLACEHOLDER_WORDS = ("alphaplaceholder", "zeta", "example", "quax", "omega42", "xq-")


def _ids(prefix: str, values: list) -> list[str]:
    return [f"{prefix}{index:02d}" for index in range(len(values))]


def _write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def terms():
    return parse_private_terms(PLACEHOLDER_TERMS)


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


def test_repo_passes_leak_check() -> None:
    # Generic checks always; private terms too when the environment supplies them.
    assert scan(ROOT, load_private_terms()) == []


def test_leak_check_still_scans_detection_and_ui_sources() -> None:
    scanned = {path.relative_to(ROOT).as_posix() for path in leak_check.iter_files(ROOT)}
    for rel in (
        "scripts/leak_check.py",
        "detection/cli.py",
        "detection/pipeline.py",
        "config/fraud_types/dme.yaml",
        "ui/server.py",
        "ui/kernel.py",
        "tests/test_leak_check.py",
        "tests/test_detection_pipeline.py",
    ):
        assert rel in scanned, rel
    assert "counsel" not in leak_check.SKIP_DIRS
    assert "commercial" not in leak_check.SKIP_DIRS
    assert "detection" not in leak_check.SKIP_DIRS
    assert ".venv-gnn" in leak_check.SKIP_DIRS
    assert not any(rel == ".venv-gnn" or rel.startswith(".venv-gnn/") for rel in scanned)


def test_leak_check_flags_a_planted_npi_under_detection(tmp_path: Path) -> None:
    planted = tmp_path / "detection"
    planted.mkdir()
    (planted / "cli.py").write_text("npi = '" + "123456" + "7893" + "'\n", encoding="utf-8")
    assert scan(tmp_path) == ["detection/cli.py:1: npi"]


# ---------------------------------------------------------------------------
# Generic checks
# ---------------------------------------------------------------------------

GENERIC_CAUGHT = [
    # NPIs outside the synthetic range
    ("npi", "123456" + "7893"),
    ("npi", "123-456-" + "7893"),
    ("npi", "1234 567 " + "893"),
    ("npi", "000000" + "1000"),
    # email outside noreply and example domains
    ("email", "user" + "@" + "gmail.com"),
    ("email", "user" + "@" + "proton.me"),
    ("email", "first.last" + "@" + "hospital.org"),
    ("email", "someone" + "@" + "github.com"),
    # IP addresses
    ("ipv4", "10.1.2." + "3"),
    ("ipv4", "8.8." + "4.4"),
    ("ipv6", "2001:db8:" + ":1"),
    # personal paths, generic forms
    ("home-dir", "/" + "Users/alice/x"),
    ("home-dir", "/" + "home/alice"),
    ("home-dir", "/" + "media/disk"),
    ("home-dir", "x/" + "media/disk"),
    ("home-dir", "C:" + "\\Users\\alice"),
    ("home-dir", "C:/" + "Users/alice"),
    ("volume", "/" + "Volumes/Backup"),
    ("volume", "/run/" + "media/alice"),
    # cloud project identifiers
    ("cloud-project", "project" + "_id=acme-billing-99"),
    ("cloud-project", "bot@acme-billing-99" + ".iam.gserviceaccount.com"),
    ("cloud-project", "projects/" + "acme-prod-12345"),
    ("cloud-project", "gcp" + " project id"),
    # secrets and keys
    ("secret-sk", "sk" + "-" + "a" * 20),
    ("secret-live", "sk" + "_live_" + "a" * 12),
    ("secret-ant", "sk" + "-ant-" + "ab_cd-" + "a" * 16),
    ("secret-proj", "sk" + "-proj-" + "ab_cd-" + "a" * 16),
    ("secret-hf", "hf" + "_" + "a" * 20),
    ("secret-npm", "npm" + "_" + "a" * 20),
    ("secret-gh", "ghp" + "_" + "a" * 20),
    ("secret-gh", "gho" + "_" + "a" * 20),
    ("secret-gh", "ghs" + "_" + "a" * 20),
    ("secret-pat", "github" + "_pat_" + "a" * 20),
    ("secret-aws", "AK" + "IA" + "A" * 16),
    ("secret-aws-key", "aws_secret" + "_access_key = " + "A" * 20),
    ("secret-slack", "xox" + "b-" + "a" * 12),
    ("secret-slack-hook", "https://hooks." + "slack.com/services/T00/B00/x"),
    ("secret-azure", "https://acct.blob." + "core.windows.net/c"),
    ("secret-google-key", "AI" + "za" + "A" * 20),
    ("secret-jwt", "ey" + "J" + "abcdefgh.ijklmnop.qrstuvwx"),
    ("secret-key-assign", "KEY" + "=supersecret"),
    ("secret-password", "PASS" + "WORD=supersecret"),
    ("secret-password", "DB_PASS" + "WORD=supersecret"),
    ("secret-api-key", "OPENAI_API" + "_KEY=supersecret"),
    ("secret-token-assign", "export GITHUB_TO" + "KEN=supersecret"),
    ("secret-password-spaced", "pass" + "word = supersecret"),
    ("secret-private-key", "-----BEGIN " + "PRIVATE KEY-----"),
    ("secret-private-key", "-----BEGIN " + "RSA PRIVATE KEY-----"),
    ("secret-private-key", "-----BEGIN " + "OPENSSH PRIVATE KEY-----"),
    ("secret-private-key", "-----BEGIN " + "EC PRIVATE KEY-----"),
    ("secret-private-key", "-----BEGIN " + "ENCRYPTED PRIVATE KEY-----"),
    ("secret-bucket-url", "gs:" + "//bucket/obj"),
    ("secret-bucket-url", "s3:" + "//bucket/obj"),
]


@pytest.mark.parametrize(("label", "payload"), GENERIC_CAUGHT, ids=_ids("generic", GENERIC_CAUGHT))
def test_generic_pattern_is_caught(tmp_path: Path, label: str, payload: str) -> None:
    assert label in generic_findings(payload)
    _write(tmp_path, "sample.txt", payload + "\n")
    assert any(row.endswith(": " + label) for row in scan(tmp_path))


GENERIC_ALLOWED = [
    "npi 0000000881 and 000-000-0999 and 0000000000",
    "ip 127.0.0.1 0.0.0.0 ::1",
    "mail 1234567+octo-example@users.noreply.github.com",
    "mail noreply@github.com",
    "mail person@example.com, desk@example.org, x@corp.example, y@host.test",
    "path /path/to/external-data and ~/fraudforge and ./data/x",
    "time 10:30 and ratio 3:4 and version 1.2.3",
    "uvicorn ui.server:app --port 8765",
    "API_KEY=",
    "KEY = short",
]


@pytest.mark.parametrize("text", GENERIC_ALLOWED, ids=_ids("allowed", GENERIC_ALLOWED))
def test_generic_allowed_text(tmp_path: Path, text: str) -> None:
    assert generic_findings(text) == []
    _write(tmp_path, "note.txt", text + "\n")
    assert scan(tmp_path) == []


def test_findings_never_echo_the_value(tmp_path: Path) -> None:
    npi = "123456" + "7893"
    ip = "10.9.8." + "7"
    mail = "user" + "@" + "gmail.com"
    _write(tmp_path, "note.txt", f"{npi}\n{ip}\n{mail}\n")
    rows = scan(tmp_path)
    assert rows == ["note.txt:1: npi", "note.txt:2: ipv4", "note.txt:3: email"]


def test_npi_escape_does_not_suppress(tmp_path: Path) -> None:
    _write(tmp_path, "note.txt", "123456" + "7893" + " # npi-ok\n")
    assert any(row.endswith(": npi") for row in scan(tmp_path))


DENIED_FILES = [
    "store.db",
    "store.duckdb",
    "store.sqlite",
    "store.sqlite3",
    "rows.parquet",
    "bundle.zip",
    "note.pdf",
    "pixel.png",
    "sheet.xlsx",
    "memo.docx",
    "model.pkl",
    "weights.pt",
]


@pytest.mark.parametrize("name", DENIED_FILES, ids=_ids("denied", DENIED_FILES))
def test_binary_and_database_suffixes_are_denied(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_bytes(b"\xff\xfe")
    assert scan(tmp_path) == [f"{name}: binary"]


def _png(*extra_chunks: tuple[bytes, bytes]) -> bytes:
    import struct
    import zlib

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    for kind, body in extra_chunks:
        out += chunk(kind, body)
    return out + chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b"")


def _gif(comment: bytes | None = None) -> bytes:
    out = b"GIF89a" + b"\x01\x00\x01\x00" + b"\x80\x00\x00" + b"\x00\x00\x00\xff\xff\xff"
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    if comment is not None:
        out += b"\x21\xfe" + bytes([len(comment)]) + comment + b"\x00"
    out += b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00" + b"\x02\x02\x44\x01\x00"
    return out + b"\x3b"


def test_allowlisted_binary_is_not_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leak_check, "BINARY_ALLOW", frozenset({"pixel.png", "loop.gif"}))
    (tmp_path / "pixel.png").write_bytes(_png())
    (tmp_path / "loop.gif").write_bytes(_gif())
    assert scan(tmp_path) == []


def test_allowlisted_media_still_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = {"fake.png", "meta.png", "note.gif", "big.png"}
    monkeypatch.setattr(leak_check, "BINARY_ALLOW", frozenset(names))
    monkeypatch.setattr(leak_check, "MEDIA_MAX_BYTES", {".png": 200, ".gif": 5 * 1024 * 1024})
    (tmp_path / "fake.png").write_bytes(b"\xff\xfe")
    (tmp_path / "meta.png").write_bytes(_png((b"tEXt", b"Comment\x00/" + b"home/someone/x")))
    (tmp_path / "note.gif").write_bytes(_gif(b"made on a laptop"))
    (tmp_path / "big.png").write_bytes(_png((b"pHYs", b"\x00" * 400)))
    found = scan(tmp_path)
    assert "fake.png: not a valid png" in found
    assert "meta.png: png metadata chunk tEXt" in found
    assert "note.gif: gif comment block" in found
    assert any(row.startswith("big.png: media over") for row in found)


def test_repo_media_is_allowlisted_and_clean() -> None:
    for rel in sorted(leak_check.BINARY_ALLOW):
        path = leak_check.ROOT / rel
        assert path.is_file(), rel
        assert rel.startswith("docs/images/")
        assert leak_check.media_findings(path) == [], rel


def test_undecodable_text_fails(tmp_path: Path) -> None:
    (tmp_path / "bad.txt").write_bytes(b"\xff\xfe not utf-8")
    assert scan(tmp_path) == ["bad.txt: undecodable"]


TEXT_SUFFIXES = ["rows.csv", "rows.jsonl", "nb.ipynb", "q.sql", "run.sh", ".env", "app.env", "conf.yaml"]


@pytest.mark.parametrize("name", TEXT_SUFFIXES, ids=_ids("text", TEXT_SUFFIXES))
def test_other_text_suffixes_are_scanned(tmp_path: Path, name: str) -> None:
    _write(tmp_path, name, "host 10.1.2." + "3\n")
    assert scan(tmp_path) == [f"{name}:1: ipv4"]


def test_skip_dirs_are_not_scanned(tmp_path: Path) -> None:
    _write(tmp_path, ".git/config", "host 10.1.2." + "3\n")
    _write(tmp_path, "__pycache__/x.txt", "host 10.1.2." + "3\n")
    _write(tmp_path, ".venv-gnn/lib/site.txt", "host 10.1.2." + "3\n")
    assert scan(tmp_path) == []


def test_gitignored_directories_are_not_scanned(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / ".gitignore").write_text("ignored-venv/\n", encoding="utf-8")
    _write(tmp_path, "ignored-venv/lib/site.txt", "host 10.1.2." + "3\n")
    _write(tmp_path, "keep.txt", "nothing private here\n")
    scanned = {path.relative_to(tmp_path).as_posix() for path in leak_check.iter_files(tmp_path)}
    assert "keep.txt" in scanned
    assert "ignored-venv/lib/site.txt" not in scanned
    assert scan(tmp_path) == []


# ---------------------------------------------------------------------------
# Private terms: parsing and loading
# ---------------------------------------------------------------------------


def test_parse_counts_terms_and_skips_comments(terms) -> None:
    assert len(terms) == 5
    assert [term.index for term in terms.terms] == [1, 2, 3, 4, 5]
    assert len(terms.allows) == 1
    assert terms.terms[4].regex is not None


def test_normalize_folds_case_separators_and_leet() -> None:
    target = normalize("alphaplaceholder")
    assert normalize("Alpha-Place_holder") == target
    assert normalize("4LPH4 PL4C3H0LD3R") == target
    assert normalize("álpha\u200bplacehölder") == target
    assert normalize("Zeta Example") == normalize("zeta_example") == normalize("ZetaExample")


def test_load_returns_none_without_environment() -> None:
    assert load_private_terms({}) is None
    assert load_private_terms({PRIVATE_TEXT_ENV: "", PRIVATE_FILE_ENV: ""}) is None
    assert load_private_terms({PRIVATE_TEXT_ENV: "  \n "}) is None


def test_load_from_inline_env() -> None:
    loaded = load_private_terms({PRIVATE_TEXT_ENV: PLACEHOLDER_TERMS.replace("\n", "\r\n")})
    assert loaded is not None and len(loaded) == 5


def test_load_from_file_env(tmp_path: Path) -> None:
    path = _write(tmp_path, "terms.txt", PLACEHOLDER_TERMS)
    loaded = load_private_terms({PRIVATE_FILE_ENV: str(path)})
    assert loaded is not None and len(loaded) == 5


def test_file_and_inline_lists_combine(tmp_path: Path) -> None:
    path = _write(tmp_path, "terms.txt", PLACEHOLDER_TERMS)
    loaded = load_private_terms({PRIVATE_FILE_ENV: str(path), PRIVATE_TEXT_ENV: "betaplaceholder"})
    assert loaded is not None and len(loaded) == 6
    assert private_findings("see betaplaceholder", loaded) == [6]


def test_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PrivateTermsError):
        load_private_terms({PRIVATE_FILE_ENV: str(tmp_path / "absent.txt")})


def test_bad_regex_is_an_error_without_echo() -> None:
    with pytest.raises(PrivateTermsError) as info:
        parse_private_terms("re: (unclosed")
    assert "unclosed" not in str(info.value)


# ---------------------------------------------------------------------------
# Private terms: matching
# ---------------------------------------------------------------------------

PRIVATE_CAUGHT = [
    (1, "see alphaplaceholder here"),
    (1, "ALPHA PLACEHOLDER"),
    (1, "Alpha-Place_holder"),
    (1, "AlphaPlaceholder"),
    (1, "4lph4pl4c3h0ld3r"),
    (1, "a l p h a p l a c e h o l d e r"),
    (1, "alpha\u200bplaceholder"),
    (1, "álphaplacehölder"),
    (1, "x_alphaplaceholder"),
    (1, "'alpha' + 'place' + 'holder'"),
    (2, "zeta example"),
    (2, "ZetaExample"),
    (2, "zeta_example"),
    (2, "Z3ta Ex4mple"),
    (2, "ZETA-EXAMPLE"),
    (3, "quax"),
    (3, "Quax!"),
    (3, "q u a x"),
    (3, "qu4x"),
    (3, "qu@x"),
    (3, "QUAX-7"),
    (3, "quaxCount"),
    (3, "two quaxs"),
    (4, "omega42"),
    (4, "Omega 42"),
    (4, "0mega-42"),
    (4, "OMEGA_42"),
    (5, "ticket XQ-123"),
]


@pytest.mark.parametrize(("index", "text"), PRIVATE_CAUGHT, ids=_ids("private", PRIVATE_CAUGHT))
def test_private_variant_is_caught(terms, index: int, text: str) -> None:
    assert index in private_findings(text, terms)


PRIVATE_IGNORED = [
    "aquax",
    "quaxing",
    "squaxe",
    "quax standard",
    "zeta alone",
    "an example alone",
    "xalpha placeholdery",
    "xomega42y",
    "ticket XQ-12",
    "omega 7 42",
]


@pytest.mark.parametrize("text", PRIVATE_IGNORED, ids=_ids("ignored", PRIVATE_IGNORED))
def test_private_near_miss_is_ignored(terms, text: str) -> None:
    assert private_findings(text, terms) == []


def test_private_path_name_is_caught(tmp_path: Path, terms) -> None:
    _write(tmp_path, "docs/quax_notes.md", "nothing here\n")
    assert scan(tmp_path, terms) == ["docs/quax_notes.md: private-term #3 in path"]


def test_scan_reports_index_only(tmp_path: Path, terms) -> None:
    _write(tmp_path, "a.md", "line one\nAlpha Placeholder and qu4x\n")
    assert scan(tmp_path, terms) == ["a.md:2: private-term #1", "a.md:2: private-term #3"]


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _leaky_tree(root: Path) -> None:
    _write(root, "notes.md", "Alpha-Placeholder met ZetaExample about qu4x and XQ-123\n")


def _assert_no_placeholder(output: str) -> None:
    lowered = output.lower()
    for word in PLACEHOLDER_WORDS:
        assert word not in lowered


def test_main_without_terms_says_skipped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _leaky_tree(tmp_path)
    assert main([str(tmp_path)], environ={}) == 0
    out = capsys.readouterr().out
    assert "private terms skipped" in out
    assert out.strip().endswith("leak_check: ok")


def test_main_with_inline_terms_fails_without_echo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _leaky_tree(tmp_path)
    assert main([str(tmp_path)], environ={PRIVATE_TEXT_ENV: PLACEHOLDER_TERMS}) == 1
    out = capsys.readouterr().out
    for index in (1, 2, 3, 5):
        assert f"notes.md:1: private-term #{index}" in out
    _assert_no_placeholder(out)


def test_main_with_term_file_fails_without_echo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tree = tmp_path / "tree"
    _leaky_tree(tree)
    path = _write(tmp_path, "private/terms.txt", PLACEHOLDER_TERMS)
    assert main([str(tree)], environ={PRIVATE_FILE_ENV: str(path)}) == 1
    out = capsys.readouterr().out
    assert "private terms loaded (5 term(s))" in out
    _assert_no_placeholder(out)


def test_main_with_terms_passes_clean_tree(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _write(tmp_path, "notes.md", "nothing private here\n")
    assert main([str(tmp_path)], environ={PRIVATE_TEXT_ENV: PLACEHOLDER_TERMS}) == 0
    assert capsys.readouterr().out.strip().endswith("leak_check: ok")


def test_main_with_unreadable_term_file_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path)], environ={PRIVATE_FILE_ENV: str(tmp_path / "absent.txt")}) == 2
    assert "cannot be read" in capsys.readouterr().out

