#!/usr/bin/env python3
"""Fail the build when a public repository file leaks something private.

The repository is public, so every tracked byte is public too. This gate scans tracked files for
private network addresses, personal paths, credential-looking assignments and well-known token
formats. It has no third-party dependencies and never touches the network.

Usage:
    python3 scripts/check_no_secrets.py [--all]

By default only files tracked by git are scanned; --all walks the working tree instead.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# This file necessarily contains the patterns it searches for, so it is not scanned.
SKIP_PATHS = {Path("scripts/check_no_secrets.py")}

# Directories never worth scanning even with --all.
SKIP_DIRS = {"venv", "site", "dist", "node_modules", "__pycache__"}

# Hidden entries are skipped too (tool scratch state, caches), except the repository's own dotfiles.
KEEP_DOTFILES = {
    ".github",
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    ".editorconfig",
    ".env.example",
}

# Placeholder shapes that legitimately appear in examples and documentation.
PLACEHOLDER = re.compile(
    r"""^(?:
        <[^>]*>                 # <host>, <token>
        |\$\{[^}]*\}            # ${VAR}
        |replace-with[\w-]*     # replace-with-a-long-random-string
        |change-me[\w-]*|changeme|example[\w-]*|placeholder[\w-]*
        |your[\w-]*             # your-token
        |x{4,}|\*{3,}|-+        # xxxx, ***, ---
        |none|null|empty
        |value|published\ value
    )$""",
    re.IGNORECASE | re.VERBOSE,
)

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private IPv4 address",
        re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
        ),
    ),
    (
        "personal home path",
        re.compile(r"(?:/home/|/Users/|C:\\\\Users\\\\)[A-Za-z][\w.-]+"),
    ),
    (
        "LAN-style hostname",
        re.compile(
            r"\b[a-z0-9][a-z0-9-]{0,61}\.(?:local|lan|home|internal|intranet)\b", re.IGNORECASE
        ),
    ),
    (
        "credential-like assignment",
        re.compile(
            r"""(?ix)
            (?<![A-Za-z0-9])(?:pass(?:word|wd)?|secret|token|api[_-]?key|client[_-]?secret|private[_-]?key)
            \s*[:=]\s*
            ["']?
            (?P<value>[A-Za-z0-9+/_=.-]{16,})
            """
        ),
    ),
    (
        "known token format",
        re.compile(
            r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
            r"|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
            r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
        ),
    ),
    (
        "session cookie value",
        re.compile(r"\bPHPSESSID=[0-9a-zA-Z]{20,}"),
    ),
]

BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".zip",
    ".gz",
    ".woff",
    ".woff2",
    ".pdf",
}

ALLOW_MARKER = "secret-check: allow"


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return walk_files()
    return [Path(p) for p in out.decode("utf-8").split("\0") if p]


def walk_files() -> list[Path]:
    files: list[Path] = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        parts = path.relative_to(REPO_ROOT).parts
        if any(part in SKIP_DIRS for part in parts[:-1]):
            continue
        if any(part.startswith(".") and part not in KEEP_DOTFILES for part in parts):
            continue
        files.append(path.relative_to(REPO_ROOT))
    return files


def read_text(path: Path) -> str | None:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def findings(path: Path, text: str) -> list[tuple[int, str, str]]:
    hits: list[tuple[int, str, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if ALLOW_MARKER in line:
            continue
        for label, pattern in PATTERNS:
            match = pattern.search(line)
            if not match:
                continue
            value = match.groupdict().get("value") if "value" in pattern.groupindex else None
            if value is not None and PLACEHOLDER.match(value):
                continue
            hits.append((lineno, label, line.strip()[:160]))
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all", action="store_true", help="scan the working tree instead of git files"
    )
    args = parser.parse_args()

    files = walk_files() if args.all else tracked_files()
    problems: list[str] = []

    for rel in sorted(files):
        if rel in SKIP_PATHS:
            continue
        text = read_text(REPO_ROOT / rel)
        if text is None:
            continue
        for lineno, label, snippet in findings(rel, text):
            problems.append(f"{rel}:{lineno}: {label}: {snippet}")

    if problems:
        print("Refusing to publish: private data found in tracked files.\n", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(
            "\nFix the file, or add a trailing 'secret-check: allow' comment when the match is a"
            " documented placeholder.",
            file=sys.stderr,
        )
        return 1

    print(f"secret check: {len(files)} files scanned, no private data found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
