#!/usr/bin/env python
"""Secret scan for casaley-mcp. It must report ZERO findings before every commit.

Usage:
  python scripts/scan_secrets.py            # tracked files + new untracked, non-ignored files
  python scripts/scan_secrets.py --staged   # only what goes into the commit (pre-commit hook)
  python scripts/scan_secrets.py PATH...    # specific paths

Besides generic patterns, if the local casaley-mcp cache holds the search key (or CASALEY_SCAN_KEY is set),
the literal key is searched for too.
"""

from __future__ import annotations

import math
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIPPED_FILES = {"uv.lock"}
BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".sqlite",
    ".whl",
    ".gz",
    ".zip",
}
FAKE_KEY = "fake-test-key"

# Patterns are built from pieces so that this file does not match itself.
PATTERNS = {
    "Bearer header": re.compile("Bear" + r"er\s+(?!" + FAKE_KEY + r")[A-Za-z0-9._\-]{20,}"),
    "key_ style secret (Conekta/Stripe)": re.compile(r"\b(?:key|sk|pk)_(?:live_|test_)?[A-Za-z0-9]{16,}\b"),
    "Cloudflare cookie with value": re.compile("(?:__cf" + "_bm|cf_clear" + r"ance)\s*=\s*[A-Za-z0-9._\-]{10,}"),
    "Set-Cookie header with value": re.compile("set-" + r"cookie\"?\s*:\s*\"?[^\s=\"]+=", re.IGNORECASE),
    "site session token": re.compile("token" + r"_web\"?\s*[:=]\s*\"[^\"]{6,}"),
    "real SEARCH_KEY assignment": re.compile("SEARCH" + r"_KEY\s*=\s*\"(?!" + FAKE_KEY + r")[^\"]{8,}\""),
    "x-api-key with value": re.compile("x-api" + r"-key\"?\s*[:=]\s*\"(?!" + FAKE_KEY + r")[A-Za-z0-9]{12,}"),
    "email address": re.compile(
        r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com|anthropic\.com|example\.)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    ),
    "site anonymous client id": re.compile("web-" + r"anon-\d{6,}"),
}
# A public address of the site (in case it is quoted) and the SSH form of a GitHub remote, which is not an email.
ALLOWED_EMAILS = {"entrega.domicilio@casaley.com.mx", "git@github.com"}
TOKEN_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9/_\-.])[A-Za-z0-9]{32,}(?![A-Za-z0-9/_\-.])")
# Where the search key lives in the cache: current schema first, then the older Spanish-named schema.
_CACHE_QUERIES = (
    "SELECT value FROM entries WHERE key = 'search_key'",
    "SELECT valor FROM cache WHERE clave = 'llave_busqueda'",
)


def shannon_entropy(text: str) -> float:
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def looks_like_secret(token: str) -> bool:
    """Key-like strings: upper case, lower case and digits mixed, with high entropy. Hex hashes are ignored."""
    if re.fullmatch(r"[0-9a-f]+", token) or token.isdigit():
        return False
    classes = sum(bool(re.search(p, token)) for p in ("[a-z]", "[A-Z]", "[0-9]"))
    return classes == 3 and shannon_entropy(token) > 4.0


def known_keys() -> list[str]:
    keys = [v for v in [os.environ.get("CASALEY_SCAN_KEY")] if v]
    try:
        from platformdirs import user_cache_dir

        db = Path(os.environ.get("CASALEY_CACHE_DIR") or user_cache_dir("casaley-mcp")) / "cache.sqlite"
        if db.exists():
            connection = sqlite3.connect(db)
            try:
                for query in _CACHE_QUERIES:
                    try:
                        row = connection.execute(query).fetchone()
                    except sqlite3.Error:
                        continue
                    if row:
                        keys.append(str(row[0]).strip('"'))
            finally:
                connection.close()
    except Exception:  # the scan must work even without a cache
        pass
    return [k for k in keys if len(k) >= 8]


def list_files(staged: bool) -> list[Path]:
    if staged:
        command = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    else:
        command = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    output = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in output.splitlines() if line.strip()]


def scan_line(line: str, literal_keys: list[str]) -> list[str]:
    """Returns the names of every finding in one line of text."""
    findings: list[str] = []
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(line):
            if name == "email address" and match.group(0).lower() in ALLOWED_EMAILS:
                continue
            findings.append(name)
    for match in TOKEN_CANDIDATE_RE.finditer(line):
        if looks_like_secret(match.group(0)):
            findings.append(f"high-entropy string ({len(match.group(0))} chars)")
    findings.extend("LITERAL SEARCH KEY" for key in literal_keys if key in line)
    return findings


def read_text(path: Path) -> str | None:
    """Text of a scannable file, or None for binaries, skipped files and directories."""
    if path.name in SKIPPED_FILES or path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


def scan(paths: list[Path]) -> list[str]:
    findings: list[str] = []
    literal_keys = known_keys()
    for path in paths:
        text = read_text(path)
        if text is None:
            continue
        relative = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        for number, line in enumerate(text.splitlines(), 1):
            findings.extend(f"{relative}:{number}: {name}" for name in scan_line(line, literal_keys))
    return findings


def main(argv: list[str]) -> int:
    staged = "--staged" in argv
    paths = [Path(a).resolve() for a in argv if not a.startswith("--")] or list_files(staged)
    findings = scan(paths)
    for finding in findings:
        print(finding)
    print(f"secret scan: {len(paths)} files, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
