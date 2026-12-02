"""Put the published installer in a directory Kodi can browse over HTTP.

Kodi's "Install from zip file" can walk an HTTP directory, so the documentation site mirrors the
one Kodi artifact under ``/repo``. It is a mirror, never a second build: the zip and its checksum
are copied from the newest published Release, and the checksum is verified here so a truncated
download never reaches the site. What lands on Pages is exactly the bytes of the Release.

The directory holds two files and the listing pages only (contract §7.15, §17): no ``addons.xml``,
no second zip, no ``version.txt``. The version is printed on the pages, read from the Release, but
the file itself stays a Release asset. The listing exists in English at ``/repo/`` and in Korean and
Italian at ``/ko/repo/`` and ``/it/repo/``, all pointing at the same zip.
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
FILES = (INSTALLER, CHECKSUM)
DIRECT_URL = f"https://blastbeng.github.io/krstream/repo/{INSTALLER}"

_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+)*$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")

# One page per language, at the path the contract names. ``root`` is how a page gets back to the
# site root, ``repo`` how it reaches the directory that actually holds the two files.
LANGUAGES = {
    "en": {
        "path": "repo",
        "lang": "en",
        "root": "../",
        "repo": "",
        "title": "krstream installer files",
        "intro": (
            "Release {version}, published by CI. This directory holds the single Kodi artifact "
            "and its checksum, copied from the GitHub Release after the checksum was verified. "
            "Kodi can install from it: Add-ons → Install from zip file."
        ),
        "files": "Files",
        "version": "Version",
        "sha": "sha256",
        "direct": "Direct link",
        "about": (
            "It is not a Kodi repository: there is no catalogue to subscribe to, and updates "
            "arrive through the add-on's own updater."
        ),
    },
    "ko": {
        "path": "ko/repo",
        "lang": "ko",
        "root": "../../",
        "repo": "../../repo/",
        "title": "krstream 설치 프로그램 파일",
        "intro": (
            "{version} 릴리스, CI가 게시했습니다. 이 디렉터리에는 Kodi용 단일 산출물과 그 "
            "체크섬만 있으며, GitHub 릴리스에서 복사한 뒤 체크섬을 확인했습니다. Kodi에서 "
            "Add-ons → Install from zip file로 설치할 수 있습니다."
        ),
        "files": "파일",
        "version": "버전",
        "sha": "sha256",
        "direct": "직접 링크",
        "about": (
            "Kodi 저장소가 아닙니다. 구독할 카탈로그가 없고, 업데이트는 애드온 자체 업데이터가 "
            "가져옵니다."
        ),
    },
    "it": {
        "path": "it/repo",
        "lang": "it",
        "root": "../../",
        "repo": "../../repo/",
        "title": "file dell'installer krstream",
        "intro": (
            "Release {version}, pubblicata da CI. Questa cartella contiene l'unico artefatto Kodi "
            "e il suo checksum, copiati dalla Release GitHub dopo aver verificato il checksum. "
            "Kodi può installare da qui: Add-ons → Install from zip file."
        ),
        "files": "File",
        "version": "Versione",
        "sha": "sha256",
        "direct": "Link diretto",
        "about": (
            "Non è un repository Kodi: non c'è un catalogo a cui iscriversi e gli aggiornamenti "
            "arrivano dall'updater dell'add-on stesso."
        ),
    },
}

_SWITCHER = (
    '<p class="languages">'
    '<a href="{en}">English</a> · <a href="{ko}">한국어</a> · <a href="{it}">Italiano</a>'
    "</p>"
)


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


def index_page(language: str, version: str, digest: str, sizes: dict[str, str]) -> str:
    """One listing page: links Kodi reads, the version, the checksum and the direct URL."""
    text = LANGUAGES[language]
    rows = "\n".join(
        f'<a href="{text["repo"]}{html.escape(name)}">{html.escape(name)}</a>  {sizes[name]}'
        for name in FILES
    )
    return (
        "<!doctype html>\n"
        f'<html lang="{text["lang"]}">\n<head><meta charset="utf-8">'
        f"<title>{html.escape(text['title'])}</title></head>\n<body>\n"
        f"<h1>{html.escape(text['title'])}</h1>\n"
        f"<p>{html.escape(text['intro']).format(version=html.escape(version))}</p>\n"
        + _SWITCHER.format(
            en=text["root"] + "repo/",
            ko=text["root"] + "ko/repo/",
            it=text["root"] + "it/repo/",
        )
        + f"\n<p>{html.escape(text['version'])}: <code>{html.escape(version)}</code><br>"
        f"{html.escape(text['sha'])}: <code>{html.escape(digest)}</code><br>"
        f'{html.escape(text["direct"])}: <a href="{DIRECT_URL}">{DIRECT_URL}</a></p>\n'
        f"<h2>{html.escape(text['files'])}</h2>\n"
        "<pre>\n"
        f'<a href="{text["root"]}">../</a>\n'
        f"{rows}\n"
        "</pre>\n"
        f"<p>{html.escape(text['about'])}</p>\n"
        "</body>\n</html>\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, help="directory holding the release assets")
    parser.add_argument("--site", required=True, help="built documentation site")
    args = parser.parse_args(argv)

    assets = Path(args.assets)
    missing = [name for name in (*FILES, VERSION) if not (assets / name).is_file()]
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

    site = Path(args.site)
    target = site / "repo"
    target.mkdir(parents=True, exist_ok=True)
    sizes = {name: human_size((assets / name).stat().st_size) for name in FILES}
    for name in FILES:
        shutil.copyfile(assets / name, target / name)

    for language, text in LANGUAGES.items():
        page = site / text["path"] / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(index_page(language, version, actual, sizes), encoding="utf-8")

    print(f"repo directory: {INSTALLER} {version} ({actual})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
