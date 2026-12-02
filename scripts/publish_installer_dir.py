"""Publish the one Kodi artifact in a directory Kodi can browse over HTTP.

Kodi's "Install from zip file" can walk an HTTP directory, so the documentation site mirrors the one
Kodi artifact under ``/repo``. It is a mirror, never a second build: the zip and its checksum are
copied from the newest published Release, and the checksum is verified here so a truncated download
never reaches the site. What lands on Pages is exactly the bytes of the Release.

``/repo`` is a file directory and nothing else: the installer zip, its ``.sha256``, and an
autoindex-shaped ``index.html`` that lists them by name, date and size — the same thing a web server
prints for a directory. There is no prose, no localized copy and no separate "direct link": the file
name is the link, and the directory holds no ``addons.xml``, no second zip and no older version
(contract §7.15, §17).
"""

from __future__ import annotations

import argparse
import hashlib
import html
import shutil
import sys
import time
from pathlib import Path

INSTALLER = "krstream-installer.zip"
CHECKSUM = f"{INSTALLER}.sha256"
PAGE = "index.html"
FILES = (INSTALLER, CHECKSUM)

# Older deployments also wrote localized copies of the listing; they are removed, not republished.
RETIRED = (Path("ko") / "repo", Path("it") / "repo")

_SHA256_HEX = 64


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def published_checksum(path: Path) -> str:
    """The hash in a ``<hash>  <file>`` checksum file, refusing anything unreadable."""
    token = (path.read_text(encoding="utf-8", errors="replace").strip().split() or [""])[0]
    if len(token) != _SHA256_HEX or any(
        character not in "0123456789abcdefABCDEF" for character in token
    ):
        raise SystemExit(f"{path} does not carry a sha256")
    return token.lower()


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size}B"
    for unit in ("K", "M", "G"):
        size /= 1024
        if size < 1024 or unit == "G":
            return f"{size:.0f}{unit}" if size >= 10 else f"{size:.1f}{unit}"
    return f"{size:.0f}G"


def modified(path: Path) -> str:
    """The timestamp as a directory listing prints it; UTC, so two builds agree."""
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(path.stat().st_mtime))


def index_page(entries: list[tuple[str, str, str]]) -> str:
    """A plain directory listing: one row per file, the name is the link."""
    rows = "\n".join(
        f'<tr><td><a href="{html.escape(name)}">{html.escape(name)}</a></td>'
        f"<td>{html.escape(stamp)}</td><td>{html.escape(size)}</td></tr>"
        for name, stamp, size in entries
    )
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Index of /repo</title>\n"
        "<style>"
        "body{font-family:monospace;margin:1.5rem}"
        "table{border-collapse:collapse}"
        "th,td{text-align:left;padding:.1rem 1.2rem .1rem 0}"
        "th{border-bottom:1px solid #999}"
        "</style>\n</head>\n<body>\n"
        "<h1>Index of /repo</h1>\n"
        "<table>\n"
        "<tr><th>Name</th><th>Last modified</th><th>Size</th></tr>\n"
        '<tr><td><a href="../">../</a></td><td></td><td>-</td></tr>\n'
        f"{rows}\n"
        "</table>\n"
        "</body>\n</html>\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, help="directory holding the release assets")
    parser.add_argument("--site", required=True, help="built documentation site")
    args = parser.parse_args(argv)

    assets = Path(args.assets)
    missing = [name for name in FILES if not (assets / name).is_file()]
    if missing:
        print(f"missing release assets: {', '.join(missing)}", file=sys.stderr)
        return 1

    installer = assets / INSTALLER
    expected = published_checksum(assets / CHECKSUM)
    actual = sha256(installer)
    if actual != expected:
        print(f"{INSTALLER} is {actual}, the release says {expected}", file=sys.stderr)
        return 1

    site = Path(args.site)
    for retired in RETIRED:
        shutil.rmtree(site / retired, ignore_errors=True)

    target = site / "repo"
    target.mkdir(parents=True, exist_ok=True)
    for stale in target.iterdir():
        if stale.name not in (*FILES, PAGE):
            if stale.is_dir():
                shutil.rmtree(stale)
            else:
                stale.unlink()
    for name in FILES:
        shutil.copyfile(assets / name, target / name)

    entries = [
        (name, modified(target / name), human_size((target / name).stat().st_size))
        for name in FILES
    ]
    (target / PAGE).write_text(index_page(entries), encoding="utf-8")

    print(f"repo directory: {INSTALLER} ({actual})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
