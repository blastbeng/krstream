"""Put the published installer in a directory Kodi can browse over HTTP.

Kodi's "Install from zip file" can walk an HTTP directory, so the documentation site mirrors the
one Kodi artifact under ``/repo``. It is a mirror, never a second build: the zip, its checksum and
``version.txt`` are copied from the newest published Release, and the checksum is verified here so a
truncated download never reaches the site. What lands on Pages is exactly the bytes of the Release.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import shutil
import sys
from pathlib import Path

INSTALLER = "krstream-installer.zip"
CHECKSUM = f"{INSTALLER}.sha256"
VERSION = "version.txt"
FILES = (INSTALLER, CHECKSUM, VERSION)

_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+)*$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def published_checksum(path: Path) -> str:
    """The hash in a ``<hash>  <file>`` checksum file, refusing anything unreadable."""
    token = (path.read_text(encoding="utf-8", errors="replace").strip().split() or [""])[0]
    if not _SHA256.match(token):
        raise SystemExit(f"{path} does not carry a sha256")
    return token.lower()


def published_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not _VERSION.match(text):
        raise SystemExit(f"{path} does not carry a version: {text[:40]!r}")
    return text


def human_size(size: int) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024 or unit == "MB":
            return f"{size} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} MB"


def index_page(version: str, sizes: dict[str, str]) -> str:
    """A plain anchor list: Kodi's HTTP browser reads links, a person reads the sizes."""
    rows = "\n".join(
        f'<a href="{html.escape(name)}">{html.escape(name)}</a>  {sizes[name]}' for name in FILES
    )
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head><meta charset="utf-8">'
        "<title>krstream installer files</title></head>\n<body>\n"
        "<h1>krstream installer files</h1>\n"
        f"<p>Release {html.escape(version)}, published by CI. The zip below is the single Kodi "
        "artifact and is byte-identical to the one attached to the GitHub Release.</p>\n"
        "<pre>\n"
        '<a href="../">../</a>\n'
        f"{rows}\n"
        "</pre>\n"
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
    version = published_version(assets / VERSION)

    target = Path(args.site) / "repo"
    target.mkdir(parents=True, exist_ok=True)
    sizes = {name: human_size((assets / name).stat().st_size) for name in FILES}
    for name in FILES:
        shutil.copyfile(assets / name, target / name)
    (target / "index.html").write_text(index_page(version, sizes), encoding="utf-8")
    print(f"repo directory: {INSTALLER} {version} ({actual})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
