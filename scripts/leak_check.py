#!/usr/bin/env python3
"""Fail if the tree contains secrets, personal data, or non-synthetic NPIs.

The public checks are generic: real-looking NPIs (only 0000000000-0000000999
are synthetic), email addresses outside noreply and reserved example domains,
IP addresses other than loopback and the any-address, credentials and keys,
cloud project identifiers, personal home-directory and mounted-volume paths,
and binary, archive, or database files.

Gitignored directories, including workspace virtualenvs such as ``.venv-gnn/``,
are skipped. A local ignored tree is not part of the repository scan.

Private terms are optional and never live in this repository. Supply them at
run time, one per line:

* ``FF_PRIVATE_TERMS_FILE`` names a file of terms, or
* ``FF_PRIVATE_TERMS`` holds the terms themselves (for a CI secret).

Both may be set; the lists are combined. Matching is normalized so spacing,
case, separators, camelCase, accents, zero-width characters, and simple
leetspeak do not hide a term. A finding names the file, the line, and the
term's 1-based index in the list. The matched text is never printed.

Term-list syntax: ``# comment``, ``re: <python regex>`` for a raw regex on the
original line, ``allow: <regex>`` for a case-insensitive span that is blanked
before terms are checked, and anything else is a literal term.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Mapping

ROOT = Path(__file__).resolve().parents[1]

PRIVATE_FILE_ENV = "FF_PRIVATE_TERMS_FILE"
PRIVATE_TEXT_ENV = "FF_PRIVATE_TERMS"

SKIP_DIRS = {
    ".git",
    ".venv",
    ".venv-gnn",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
}
BINARY_SUFFIXES = {
    # images and documents
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".icns", ".bmp", ".pdf",
    ".xlsx", ".xls", ".docx", ".doc",
    # fonts
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # archives
    ".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".tar",
    # compiled code
    ".pyc", ".pyo", ".so", ".dll", ".dylib", ".class", ".wasm", ".o", ".a",
    # model weights and columnar data
    ".pt", ".pth", ".pkl", ".bin", ".parquet", ".npy", ".npz", ".safetensors",
    # databases
    ".db", ".duckdb", ".sqlite", ".sqlite3",
    # media
    ".mp3", ".mp4", ".mov", ".wav", ".ogg", ".webm",
}
# Relative posix paths that may keep a denied suffix: the README media only.
# Allowed images are still checked: size cap, valid structure, and no embedded
# text metadata (PNG tEXt/iTXt/zTXt/eXIf/tIME, GIF comments or foreign app
# blocks). What the pixels show is reviewed by eye before each commit.
BINARY_ALLOW: frozenset[str] = frozenset({"docs/images/hero-home.png", "docs/images/demo.gif"})
MEDIA_MAX_BYTES = {".png": 512 * 1024, ".gif": 5 * 1024 * 1024}
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_PNG_TEXT_CHUNKS = {b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME"}
_GIF_TRAILER, _GIF_EXTENSION, _GIF_IMAGE = 0x3B, 0x21, 0x2C
_GIF_DESC_FLAGS = 9  # offset of the packed-flags byte in an image descriptor

# ---------------------------------------------------------------------------
# Generic checks
# ---------------------------------------------------------------------------

_PLAIN_NPI = re.compile(r"(?<!\d)(\d{10})(?!\d)")
_FMT_NPI = re.compile(r"(?<!\d)(\d{3})[.\-\s](\d{3})[.\-\s](\d{4})(?!\d)")
_GROUPED_NPI = re.compile(r"(?<!\d)(\d{4})[.\-\s](\d{3})[.\-\s](\d{3})(?!\d)")

_IPV4 = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
)
_ALLOWED_IPV4 = frozenset({"127.0.0.1", "0.0.0.0"})


def _ipv6() -> re.Pattern[str]:
    h = r"[0-9a-fA-F]{1,4}"
    edge_l = r"(?<![A-Za-z0-9:])"
    edge_r = r"(?![A-Za-z0-9:])"
    forms = [
        rf"(?:{h}:){{7}}{h}",
        rf"(?:{h}:){{1,6}}:{h}",
        rf"(?:{h}:){{1,5}}(?::{h}){{1,2}}",
        rf"(?:{h}:){{1,4}}(?::{h}){{1,3}}",
        rf"(?:{h}:){{1,3}}(?::{h}){{1,4}}",
        rf"(?:{h}:){{1,2}}(?::{h}){{1,5}}",
        rf"{h}:(?::{h}){{1,6}}",
        rf"::(?:{h})(?::{h})*",
        rf"(?:{h}:){{1,7}}:",
    ]
    return re.compile("|".join(edge_l + form + edge_r for form in forms))


_IPV6 = _ipv6()
_ALLOWED_IPV6 = frozenset({"::1"})

_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]+@((?:[A-Za-z0-9\-]+\.)+[A-Za-z]{2,})\b")
# Reserved for documentation (RFC 2606 / RFC 6761) or GitHub's noreply relay.
_ALLOWED_MAIL_DOMAINS = frozenset(
    {"example.com", "example.org", "example.net", "users.noreply.github.com", "noreply.github.com"}
)
_ALLOWED_MAIL_TLDS = (".example", ".test", ".invalid", ".localhost")
_NOREPLY_LOCAL = re.compile(r"(?i)^no-?reply$")

# Personal paths, written generically: macOS and Linux home directories,
# removable or mounted volumes, and Windows profiles.
_HOME_DIR = re.compile(r"/(?:Users|(?i:home|media))/|(?i:\b[a-z]:[\\/]users[\\/])")
_VOLUME = re.compile(r"/(?:Volumes|(?i:run/media|mnt/[a-z]/users))/")

_CLOUD_PROJECT = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:gcp|google)[-_ ]project(?:[-_ ]?id)?(?![A-Za-z0-9])"
)
_CLOUD_PATH = re.compile(r"(?i)projects/[a-z][a-z0-9-]{5,28}[a-z0-9]")
_PROJECT_ASSIGN = re.compile(
    r"(?i)(?<![A-Za-z0-9])project(?:[_\- ]?id)?\s*[=:]\s*['\"]?[a-z][a-z0-9\-]{5,28}[a-z0-9]"
)
_SERVICE_ACCOUNT = re.compile(r"(?i)[a-z0-9][a-z0-9\-]*\.iam\.gserviceaccount\.com")

_ASSIGN = r"\s*=\s*\S{8,}"
SECRETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("secret-sk", re.compile(r"\bsk-[A-Za-z0-9]{16,}")),
    ("secret-live", re.compile(r"\bsk_live_[A-Za-z0-9]{8,}")),
    ("secret-ant", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("secret-proj", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{20,}")),
    ("secret-hf", re.compile(r"\bhf_[A-Za-z0-9]{16,}")),
    ("secret-npm", re.compile(r"\bnpm_[A-Za-z0-9]{16,}")),
    ("secret-gh", re.compile(r"\bgh[oprsu]_[A-Za-z0-9]{16,}")),
    ("secret-pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}")),
    ("secret-aws", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("secret-aws-key", re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*\S{20,}")),
    ("secret-slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("secret-slack-hook", re.compile(r"hooks\.slack\.com/services/")),
    ("secret-azure", re.compile(r"blob\.core\.windows\.net")),
    ("secret-google-key", re.compile(r"\bAIza[A-Za-z0-9_\-]{16,}")),
    ("secret-jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("secret-key-assign", re.compile(r"^[ \t]*(?:export[ \t]+)?KEY" + _ASSIGN)),
    ("secret-password", re.compile(r"^[ \t]*(?:export[ \t]+)?(?:DB_)?PASSWORD" + _ASSIGN)),
    ("secret-api-key", re.compile(r"^[ \t]*(?:export[ \t]+)?[A-Z_]*API_KEY" + _ASSIGN)),
    ("secret-token-assign", re.compile(r"^[ \t]*(?:export[ \t]+)?[A-Z_]*(?:SECRET|TOKEN)" + _ASSIGN)),
    ("secret-password-spaced", re.compile(r"(?i)^[ \t]*password[ \t]*=[ \t]*\S{8,}")),
    (
        "secret-private-key",
        re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----"),
    ),
    ("secret-bucket-url", re.compile(r"\b(?:gs|s3):/{2}")),
)


def _synthetic_npi(value: str) -> bool:
    """Only 0000000000-0000000999 count as synthetic."""
    return len(value) == 10 and value.startswith("0000000")


def _mail_allowed(local: str, domain: str) -> bool:
    domain = domain.lower()
    if domain in _ALLOWED_MAIL_DOMAINS or domain.endswith(".users.noreply.github.com"):
        return True
    if domain.endswith(_ALLOWED_MAIL_TLDS) or domain == "localhost":
        return True
    return domain == "github.com" and bool(_NOREPLY_LOCAL.match(local))


def generic_findings(line: str) -> list[str]:
    """Labels for every generic problem on one line. Values are never echoed."""
    found: list[str] = []
    if _HOME_DIR.search(line):
        found.append("home-dir")
    if _VOLUME.search(line):
        found.append("volume")
    if (
        _CLOUD_PROJECT.search(line)
        or _CLOUD_PATH.search(line)
        or _PROJECT_ASSIGN.search(line)
        or _SERVICE_ACCOUNT.search(line)
    ):
        found.append("cloud-project")
    for match in _EMAIL.finditer(line):
        local = match.group(0).split("@", 1)[0]
        if not _mail_allowed(local, match.group(1)):
            found.append("email")
            break
    for label, pattern in SECRETS:
        if pattern.search(line):
            found.append(label)
    numbers: set[str] = set()
    for match in _PLAIN_NPI.finditer(line):
        numbers.add(match.group(1))
    for pattern in (_FMT_NPI, _GROUPED_NPI):
        for match in pattern.finditer(line):
            numbers.add("".join(match.groups()))
    if any(not _synthetic_npi(number) for number in numbers):
        found.append("npi")
    if any(m.group(0) not in _ALLOWED_IPV4 for m in _IPV4.finditer(line)):
        found.append("ipv4")
    if any(m.group(0).lower() not in _ALLOWED_IPV6 for m in _IPV6.finditer(line)):
        found.append("ipv6")
    return found


# ---------------------------------------------------------------------------
# Optional private terms
# ---------------------------------------------------------------------------

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u00ad\u180e\u200b\u200c\u200d\u2060\ufeff"), None)
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z]{2,})")
# Leet folding. "l" joins "1" and "i" so either spelling of one maps the same.
_LEET_LETTERS = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "l": "i"})
_LEET_SYMBOLS = str.maketrans({"@": "a", "$": "s", "!": "i", "|": "i", "+": "t"})
_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_SHORT_TERM = 5


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.translate(_ZERO_WIDTH))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return _CAMEL.sub(" ", text).casefold()


def _token(raw: str, *, digits: bool) -> str:
    if digits and any(ch.isalpha() for ch in raw):
        return raw.translate(_LEET_LETTERS)
    return raw.replace("l", "i")


def _tokens(text: str, *, symbols_as_letters: bool, digits: bool = True) -> list[str]:
    folded = _fold(text)
    if symbols_as_letters:
        folded = folded.translate(_LEET_SYMBOLS)
    return [_token(part, digits=digits) for part in _NON_ALNUM.split(folded) if part]


def normalize(text: str) -> str:
    """Collapse ``text`` to its comparison form (no separators, case, or leet)."""
    return "".join(_tokens(text, symbols_as_letters=False))


@dataclass(frozen=True)
class PrivateTerm:
    index: int
    forms: frozenset[str] = frozenset()
    regex: re.Pattern[str] | None = None

    @property
    def whole_tokens(self) -> bool:
        return max((len(form) for form in self.forms), default=0) <= _SHORT_TERM


@dataclass(frozen=True)
class PrivateTerms:
    terms: tuple[PrivateTerm, ...]
    allows: tuple[re.Pattern[str], ...] = ()

    def __len__(self) -> int:
        return len(self.terms)


class PrivateTermsError(ValueError):
    """The private term list could not be read or parsed (no term is echoed)."""


def parse_private_terms(text: str, start: int = 1) -> PrivateTerms:
    terms: list[PrivateTerm] = []
    allows: list[re.Pattern[str]] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        index = start + len(terms)
        if line.startswith("allow:"):
            try:
                allows.append(re.compile(line[6:].strip(), re.IGNORECASE | re.MULTILINE))
            except re.error:
                raise PrivateTermsError(f"term list line {lineno}: bad allow regex") from None
            continue
        if line.startswith("re:"):
            try:
                terms.append(PrivateTerm(index=index, regex=re.compile(line[3:].strip())))
            except re.error:
                raise PrivateTermsError(f"term list line {lineno}: bad regex (term #{index})") from None
            continue
        forms = {
            "".join(_tokens(line, symbols_as_letters=sym, digits=dig))
            for sym in (False, True)
            for dig in (False, True)
        }
        forms.discard("")
        if forms:
            terms.append(PrivateTerm(index=index, forms=frozenset(forms)))
    return PrivateTerms(terms=tuple(terms), allows=tuple(allows))


def load_private_terms(environ: Mapping[str, str] | None = None) -> PrivateTerms | None:
    """Read terms from the environment. ``None`` when neither variable is set."""
    env = os.environ if environ is None else environ
    chunks: list[str] = []
    path = (env.get(PRIVATE_FILE_ENV) or "").strip()
    if path:
        try:
            chunks.append(Path(path).expanduser().read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            raise PrivateTermsError(f"{PRIVATE_FILE_ENV} is set but the file cannot be read") from None
    inline = env.get(PRIVATE_TEXT_ENV) or ""
    if inline.strip():
        chunks.append(inline.replace("\r\n", "\n"))
    if not chunks:
        return None
    return parse_private_terms("\n".join(chunks))


def _hits(collapsed: str, bounds: set[int], form: str, whole: bool) -> bool:
    start = collapsed.find(form)
    while start != -1:
        end = start + len(form)
        if whole:
            if start in bounds and (end in bounds or (end + 1 in bounds and collapsed[end] == "s")):
                return True
        elif start in bounds or end in bounds:
            return True
        start = collapsed.find(form, start + 1)
    return False


def private_findings(line: str, private: PrivateTerms) -> list[int]:
    """1-based indexes of the private terms present on ``line``."""
    for allow in private.allows:
        line = allow.sub(" ", line)
    views: list[tuple[str, set[int]]] = []
    for sym in (False, True):
        tokens = _tokens(line, symbols_as_letters=sym)
        bounds = {0}
        offset = 0
        for token in tokens:
            offset += len(token)
            bounds.add(offset)
        views.append(("".join(tokens), bounds))
    found: list[int] = []
    for term in private.terms:
        if term.regex is not None:
            hit = bool(term.regex.search(line))
        else:
            whole = term.whole_tokens
            hit = any(
                _hits(collapsed, bounds, form, whole)
                for collapsed, bounds in views
                for form in term.forms
            )
        if hit:
            found.append(term.index)
    return found


# ---------------------------------------------------------------------------
# Tree walk
# ---------------------------------------------------------------------------


def _png_findings(data: bytes) -> list[str]:
    if not data.startswith(_PNG_SIG):
        return ["not a valid png"]
    found: list[str] = []
    pos = len(_PNG_SIG)
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos : pos + 4], "big")
        kind = data[pos + 4 : pos + 8]
        if kind in _PNG_TEXT_CHUNKS:
            found.append(f"png metadata chunk {kind.decode('ascii', 'replace')}")
        pos += 12 + length
        if kind == b"IEND":
            break
    else:
        found.append("truncated png")
    return found


def _byte_at(data: bytes, index: int) -> int:
    return data[index] if 0 <= index < len(data) else 0


def _gif_findings(data: bytes) -> list[str]:
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 13:
        return ["not a valid gif"]
    found: list[str] = []
    pos = 13
    flags = data[10]
    if flags & 0x80:
        pos += 3 * (2 ** ((flags & 0x07) + 1))

    def skip_blocks(at: int) -> int:
        while at < len(data):
            size = data[at]
            at += 1
            if size == 0:
                return at
            at += size
        return at

    while pos < len(data):
        marker = data[pos]
        if marker == _GIF_TRAILER:
            return found
        if marker == _GIF_EXTENSION:
            label = _byte_at(data, pos + 1)
            if label == 0xFE:
                found.append("gif comment block")
            elif label == 0xFF:
                ident = data[pos + 3 : pos + 14]
                if ident != b"NETSCAPE2.0":
                    found.append("gif application block")
            pos = skip_blocks(pos + 2)
        elif marker == _GIF_IMAGE:
            packed = _byte_at(data, pos + _GIF_DESC_FLAGS)
            pos += 10
            if packed & 0x80:  # local color table
                pos += 3 * (2 ** ((packed & 0x07) + 1))
            pos = skip_blocks(pos + 1)  # LZW min code size, then data blocks
        else:
            found.append("malformed gif")
            return found
    found.append("truncated gif")
    return found


def media_findings(path: Path) -> list[str]:
    """Checks for an allowlisted image: size cap, structure, no text metadata."""
    suffix = path.suffix.lower()
    limit = MEDIA_MAX_BYTES.get(suffix)
    if limit is None:
        return []
    data = path.read_bytes()
    found = [] if len(data) <= limit else [f"media over {limit // 1024} KB"]
    found += _png_findings(data) if suffix == ".png" else _gif_findings(data)
    return found


def git_ignored_prefixes(root: Path) -> tuple[str, ...]:
    """Untracked paths gitignore excludes, with ignored directories collapsed."""
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--others",
                "--ignored",
                "--exclude-standard",
                "--directory",
            ],
            capture_output=True,
            check=False,
        )
    except OSError:
        return ()
    if proc.returncode != 0:
        return ()
    prefixes: list[str] = []
    for raw in proc.stdout.split(b"\0"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="surrogateescape").replace("\\", "/").rstrip("/")
        if rel:
            prefixes.append(rel)
    return tuple(prefixes)


def is_git_ignored(rel: str, prefixes: tuple[str, ...]) -> bool:
    for prefix in prefixes:
        if rel == prefix or rel.startswith(prefix + "/"):
            return True
    return False


def iter_files(root: Path) -> Iterator[Path]:
    ignored = git_ignored_prefixes(root)
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        kept: list[str] = []
        for name in dirnames:
            child = f"{rel_dir}/{name}" if rel_dir else name
            if name in SKIP_DIRS or is_git_ignored(child, ignored):
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            rel = f"{rel_dir}/{name}" if rel_dir else name
            if any(part in SKIP_DIRS for part in Path(rel).parts):
                continue
            if is_git_ignored(rel, ignored):
                continue
            path = Path(dirpath) / name
            if path.is_file():
                found.append(path)
    yield from sorted(found)


def scan(root: Path, private: PrivateTerms | None = None) -> list[str]:
    findings: list[str] = []
    for path in iter_files(root):
        rel = path.relative_to(root).as_posix()
        if private is not None:
            for index in private_findings(rel, private):
                findings.append(f"{rel}: private-term #{index} in path")
        if path.suffix.lower() in BINARY_SUFFIXES:
            if rel not in BINARY_ALLOW:
                findings.append(f"{rel}: binary")
            else:
                findings.extend(f"{rel}: {label}" for label in media_findings(path))
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeError:
            findings.append(f"{rel}: undecodable")
            continue
        except OSError:
            findings.append(f"{rel}: unreadable")
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for label in generic_findings(line):
                findings.append(f"{rel}:{lineno}: {label}")
            if private is not None:
                for index in private_findings(line, private):
                    findings.append(f"{rel}:{lineno}: private-term #{index}")
    return findings


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    root = Path(argv[0]).resolve() if argv else ROOT
    try:
        private = load_private_terms(environ)
    except PrivateTermsError as exc:
        print(f"leak_check: error: {exc}")
        return 2
    if private is None:
        print(
            f"leak_check: private terms skipped ({PRIVATE_FILE_ENV} and {PRIVATE_TEXT_ENV} unset);"
            " generic checks only"
        )
    else:
        print(f"leak_check: private terms loaded ({len(private)} term(s))")
    findings = scan(root, private)
    if findings:
        print(f"leak_check: {len(findings)} finding(s)")
        for row in findings:
            print(row)
        return 1
    print("leak_check: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
