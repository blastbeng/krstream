"""Publish the one Kodi artifact in a directory Kodi can browse over HTTP.

Kodi's "Install from zip file" can walk an HTTP directory, so the documentation site mirrors the one
Kodi artifact under ``/repo``. It is a mirror, never a second build: the zip and its checksum are
copied from the newest published Release, and the checksum is verified here so a truncated download
never reaches the site. What lands on Pages is exactly the bytes of the Release.

``/repo`` is a file directory and nothing else: the installer zip, its ``.sha256``, and one listing
page per language. The English listing sits beside the files at ``/repo/``; the Korean and Italian
ones live at ``/ko/repo/`` and ``/it/repo/`` and link the same zip, so a reader arrives on a page in
their own language and still installs the identical file. Every listing prints the release version,
the sha256 and the direct URL of the file (contract §7.12, §7.15, §17). The directory holds no
``addons.xml``, no second zip, no older version and no extra data file: the version is read from the
zip's own manifest, never from a file written beside it.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import shutil
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

INSTALLER = "krstream-installer.zip"
CHECKSUM = f"{INSTALLER}.sha256"
PAGE = "index.html"
FILES = (INSTALLER, CHECKSUM)

# Where the published site keeps the zip. Absolute so every listing prints the same direct URL.
PUBLIC_BASE = "https://blastbeng.github.io/krstream"

# The manifest the add-on ships inside the zip; its version is what the listing prints.
MANIFEST = "plugin.video.krstream/addon.xml"

# One listing per language: the English page beside the files, the other two in their own subtree.
LISTINGS = (
    ("en", Path("repo"), "../"),
    ("ko", Path("ko") / "repo", "../../"),
    ("it", Path("it") / "repo", "../../"),
)

_LABELS = {
    "en": {
        "title": "krstream installer",
        "version": "Version",
        "file": "File",
        "sha256": "SHA-256",
        "direct": "Direct link",
        "hint": "Install this file in Kodi: Add-ons → Install from zip file.",
        "checksum": "checksum",
    },
    "ko": {
        "title": "krstream 설치 파일",
        "version": "버전",
        "file": "파일",
        "sha256": "SHA-256",
        "direct": "직접 링크",
        "hint": "Kodi에서 이 파일을 설치하세요: 부가 기능 → zip 파일에서 설치.",
        "checksum": "체크섬",
    },
    "it": {
        "title": "installer di krstream",
        "version": "Versione",
        "file": "File",
        "sha256": "SHA-256",
        "direct": "Link diretto",
        "hint": "Installa questo file in Kodi: Componenti aggiuntivi → Installa da file zip.",
        "checksum": "checksum",
    },
}

_LANGUAGE_NAME = {"en": "English", "ko": "한국어", "it": "Italiano"}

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


def installed_version(installer: Path) -> str:
    """The version the zip itself declares, so no side file has to be published."""
    try:
        with zipfile.ZipFile(installer) as archive:
            manifest = archive.read(MANIFEST)
    except (KeyError, zipfile.BadZipFile) as error:
        raise ValueError(f"{installer.name} carries no {MANIFEST}: {error}") from error
    version = ElementTree.fromstring(manifest).get("version")
    if not version:
        raise ValueError(f"{installer.name}: {MANIFEST} has no version")
    return version


def listing_page(lang: str, version: str, digest: str) -> str:
    """A short listing: the version, the sha256, the direct URL, and the files themselves."""
    labels = _LABELS[lang]
    direct = f"{PUBLIC_BASE}/repo/{INSTALLER}"
    switcher = " · ".join(
        f'<a href="{html.escape(_relative(lang, other))}">{_LANGUAGE_NAME[other]}</a>'
        if other != lang
        else _LANGUAGE_NAME[other]
        for other in ("en", "ko", "it")
    )
    return (
        "<!doctype html>\n"
        f'<html lang="{lang}">\n<head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(labels['title'])}</title>\n"
        "<style>"
        "body{font-family:system-ui,sans-serif;margin:1.5rem;line-height:1.5}"
        "table{border-collapse:collapse}"
        "th,td{text-align:left;padding:.2rem 1.2rem .2rem 0;vertical-align:top}"
        "code{font-family:monospace;overflow-wrap:anywhere}"
        "footer{margin-top:1.5rem;font-size:.9rem;color:#555}"
        "</style>\n</head>\n<body>\n"
        f"<h1>{html.escape(labels['title'])}</h1>\n"
        "<table>\n"
        f"<tr><th>{html.escape(labels['version'])}</th><td>{html.escape(version)}</td></tr>\n"
        f"<tr><th>{html.escape(labels['file'])}</th><td>"
        f'<a href="{_zip_href(lang)}">{INSTALLER}</a> '
        f'(<a href="{_zip_href(lang)}.sha256">{html.escape(labels["checksum"])}</a>)</td></tr>\n'
        f"<tr><th>{html.escape(labels['sha256'])}</th><td><code>{digest}</code></td></tr>\n"
        f"<tr><th>{html.escape(labels['direct'])}</th>"
        f'<td><a href="{html.escape(direct)}">{html.escape(direct)}</a></td></tr>\n'
        "</table>\n"
        f"<p>{html.escape(labels['hint'])}</p>\n"
        f"<footer>{switcher}</footer>\n"
        "</body>\n</html>\n"
    )


def _zip_href(lang: str) -> str:
    """The zip's address relative to this listing: beside it in English, one level up elsewhere."""
    return INSTALLER if lang == "en" else f"../../repo/{INSTALLER}"


def _relative(current: str, other: str) -> str:
    """A link from one listing to another, so the switcher works on every page."""
    if other == current:
        return PAGE
    if current == "en":
        return f"{other}/repo/"
    if other == "en":
        return "../../repo/"
    return f"../../{other}/repo/"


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

    try:
        version = installed_version(installer)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    site = Path(args.site)
    for lang, directory, _ in LISTINGS:
        target = site / directory
        target.mkdir(parents=True, exist_ok=True)
        for stale in target.iterdir():
            if lang == "en" and stale.name in FILES:
                continue
            if stale.is_dir():
                shutil.rmtree(stale)
            else:
                stale.unlink()
        if lang == "en":
            for name in FILES:
                shutil.copyfile(assets / name, target / name)
        (target / PAGE).write_text(listing_page(lang, version, actual), encoding="utf-8")

    print(f"repo directory: {INSTALLER} {version} ({actual})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
