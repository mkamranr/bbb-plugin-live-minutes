"""Release hygiene: the repository must not contain organisation-specific names,
addresses or secrets.

The forbidden terms are stored as truncated SHA-256 hashes (length, hash) so this
file does not itself publish them. Every window of the right length in every text
file is hashed and compared. Generated folders are skipped.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", ".test-build", "__pycache__", ".venv", ".pytest_cache"}
SKIP_SUFFIXES = {".png", ".jpg", ".ico", ".woff", ".woff2", ".pdf", ".docx", ".db"}
FORBIDDEN = {   # (length, sha256(term.lower())[:16])
    (4, "a8e637868c5bf190"), (7, "a19ba2fce4a549c4"), (5, "71c0dc91181b1ff0"), (6, "d98ff78c626b6f1d"),
    (7, "651719bbdc9f39ab"), (6, "d382a36822c9a1c8"), (6, "2ca31b5c258ce97d"), (8, "e10fe31bd06121d1"),
    (6, "2c7fb1c9640d251c"), (13, "b88d475b03e39434"), (7, "77551de1358f5ea4"),
}
SECRETS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]


def _files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(ROOT).parts)) and p.suffix not in SKIP_SUFFIXES:
            try:
                yield p, p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


def _hits(text: str) -> set[int]:
    low = text.lower()
    found = set()
    for n in {n for n, _ in FORBIDDEN}:
        want = {h for m, h in FORBIDDEN if m == n}
        for i in range(len(low) - n + 1):
            if hashlib.sha256(low[i:i + n].encode()).hexdigest()[:16] in want:
                found.add(i)
    return found


def test_detector_works():
    # mutation guard: a detector that finds nothing would pass every repository
    probe = bytes([121, 97, 109, 97]).decode()        # one of the forbidden terms, spelled out as bytes
    assert _hits(f"x {probe.upper()} y")
    assert not _hits("an ordinary sentence about BigBlueButton meetings")


def test_no_internal_names_or_addresses():
    bad = []
    for p, text in _files():
        for i in sorted(_hits(text))[:3]:
            line = text.count("\n", 0, i) + 1
            bad.append(f"{p.relative_to(ROOT)}:{line}")
    assert not bad, "organisation-specific term found at: " + ", ".join(bad)


def test_no_secrets():
    bad = [f"{p.relative_to(ROOT)}: {rx.pattern}" for p, text in _files() for rx in SECRETS if rx.search(text)]
    assert not bad, bad
