#!/usr/bin/env python3
"""Build the Kodi add-on repository that GitHub Pages serves under /krstream/repo.

Kodi reads a repository as a folder holding ``addons.xml`` and its ``.md5`` — a repository whose
checksum it cannot verify is ignored — plus one zip per add-on, in ``<addon-id>/<id>-<version>.zip``.
Pages does not produce a directory listing, so the folder also carries an ``index.html`` of links:
without it Kodi cannot browse the path, and neither can a person.

Everything is rebuilt from the repository itself, offline and deterministically, so the published
path always describes the newest release: the plugin zip comes from ``scripts/build_addon.py``, the
repository entry point is packaged from ``addon/repository.krstream``, and both are listed.

Usage:
    python3 scripts/build_kodi_repo.py [--out site/repo]

``addons.xml`` is written with the add-on entries sorted by id, and the zips carry fixed
timestamps, so two runs on the same commit produce the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_ADDON = REPO_ROOT / "scripts" / "build_addon.py"

PLUGIN_ID = "plugin.video.krstream"
PLUGIN_DIR = REPO_ROOT / "addon" / PLUGIN_ID
REPO_ADDON_ID = "repository.krstream"
REPO_ADDON_DIR = REPO_ROOT / "addon" / REPO_ADDON_ID

# The path the Pages site publishes, and the URL the repository add-on must point at.
PAGES_BASE = "https://blastbeng.github.io/krstream"
REPO_URL = f"{PAGES_BASE}/repo"

# Language of the generated index page, in the order the docs site uses for its switcher.
DOCUMENTATION = [
    ("English", "../en/install-from-repository/"),
    ("한국어", "../ko/install-from-repository/"),
    ("Italiano", "../it/install-from-repository/"),
]

FIXED_TIME = (2020, 1, 1, 0, 0, 0)
LANGS = ("en", "ko", "it")


def load_build_addon():
    """Import scripts/build_addon.py so the zip is built exactly as CI builds it."""
    spec = importlib.util.spec_from_file_location("build_addon", BUILD_ADDON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def addon_version(path: Path) -> str:
    root = ElementTree.parse(path).getroot()
    version = root.get("version")
    if not version:
        raise SystemExit(f"{path.relative_to(REPO_ROOT)} has no version")
    return version


def pretty_entry(entry: ElementTree.Element) -> str:
    """One <addon> element, indented for the two spaces inside <addons>."""
    return "\n".join(
        "  " + line
        for line in ElementTree.tostring(entry, encoding="unicode").splitlines()
        if line.strip()
    )


def render_addons(entries: list[tuple[Path, str]]) -> str:
    """The repository catalogue: every add-on's own addon.xml, inside <addons>, sorted by id."""
    rendered = []
    for path, addon_id in sorted(entries, key=lambda item: item[1]):
        if ElementTree.parse(path).getroot().get("id") != addon_id:
            raise SystemExit(f"{path.relative_to(REPO_ROOT)} is not the manifest of {addon_id}")
        rendered.append(pretty_entry(ElementTree.parse(path).getroot()))
    body = "\n".join(rendered)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<addons>\n{body}\n</addons>\n'


def zip_addon(
    source_dir: Path,
    addon_id: str,
    version: str,
    work_dir: Path,
    extra: dict[str, Path] | None = None,
) -> Path:
    """Zip one add-on folder as Kodi expects it: <addon-id>/ at the root, fixed timestamps."""
    relatives = sorted(f.relative_to(source_dir) for f in source_dir.rglob("*") if f.is_file())
    entries = [(relative, source_dir / relative) for relative in relatives]
    for name, path in sorted((extra or {}).items()):
        entries.append((Path(name), path))
    target = work_dir / f"{addon_id}-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative, path in sorted(entries, key=lambda item: item[0].as_posix()):
            info = zipfile.ZipInfo(f"{addon_id}/{relative.as_posix()}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return target


def render_index(zips: list[tuple[str, str, int]], checksum: str) -> str:
    """The page Kodi browses, because Pages has no directory listing."""
    switcher = " · ".join(f'<a href="{url}">{label}</a>' for label, url in DOCUMENTATION)
    lines = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>krstream — Kodi add-on repository</title>",
        "<style>",
        "body { font-family: system-ui, sans-serif; line-height: 1.55; margin: 3rem auto; max-width: 44rem;"
        " padding: 0 1rem; }",
        "code { background: #edf0f3; padding: 0.1em 0.35em; }",
        "</style>",
        "</head>",
        "<body>",
        f"<p>Language: {switcher}</p>",
        "<h1>krstream — Kodi add-on repository</h1>",
        f"<p>Add <code>{REPO_URL}</code> as a Kodi file manager source to install a zip from it, or"
        " install the repository add-on first and Kodi will list the add-on and check for newer"
        " versions on its own.</p>",
        "<ul>",
    ]
    for addon_id, version, size in sorted(zips):
        label = (
            "the repository entry point — install this first"
            if addon_id == REPO_ADDON_ID
            else "the add-on itself"
        )
        name = f"{addon_id}-{version}.zip"
        lines.append(f'  <li><a href="{addon_id}/{name}">{name}</a> ({size} bytes) — {label}</li>')
    lines += [
        f'  <li><a href="addons.xml">addons.xml</a> · <a href="addons.xml.md5">addons.xml.md5</a>'
        f" (md5 <code>{checksum}</code>)</li>",
        "</ul>",
        "<p>This path is rebuilt by the documentation workflow from the newest release. You are"
        " responsible for the rights to the content you access.</p>",
        "</body>",
        "</html>",
    ]
    return "\n".join(lines) + "\n"


def build(out_dir: Path) -> list[str]:
    """Write the whole repository into out_dir and return the zip paths it published."""
    builder = load_build_addon()
    repo_version = addon_version(REPO_ADDON_DIR / "addon.xml")
    if repo_version != addon_version(PLUGIN_DIR / "addon.xml"):
        raise SystemExit(
            f"{PLUGIN_ID} and {REPO_ADDON_ID} must ride the same release:"
            f" {addon_version(PLUGIN_DIR / 'addon.xml')} and {repo_version}"
        )
    with tempfile.TemporaryDirectory(prefix="krstream-repo-") as scratch:
        work = Path(scratch)
        plugin_zip = builder.build(work)
        # The repository add-on keeps no art of its own: it borrows the add-on's 512x512 icon.
        repo_zip = zip_addon(
            REPO_ADDON_DIR,
            REPO_ADDON_ID,
            repo_version,
            work,
            extra={"icon.png": PLUGIN_DIR / "icon.png"},
        )
        if plugin_zip.stat().st_size == 0 or repo_zip.stat().st_size == 0:
            raise SystemExit("an add-on zip came out empty")

        out_dir.mkdir(parents=True, exist_ok=True)
        for zip_path in (plugin_zip, repo_zip):
            addon_id = zip_path.name.split("-")[0]
            destination = out_dir / addon_id
            destination.mkdir(parents=True, exist_ok=True)
            shutil.copy2(zip_path, destination / zip_path.name)

        addons = render_addons(
            [(PLUGIN_DIR / "addon.xml", PLUGIN_ID), (REPO_ADDON_DIR / "addon.xml", REPO_ADDON_ID)]
        )
        (out_dir / "addons.xml").write_text(addons, encoding="utf-8")
        checksum = hashlib.md5(
            (out_dir / "addons.xml").read_bytes(), usedforsecurity=False
        ).hexdigest()
        (out_dir / "addons.xml.md5").write_text(checksum, encoding="utf-8")

        listed = []
        for zip_dir in sorted(p for p in out_dir.iterdir() if p.is_dir()):
            for zip_path in sorted(zip_dir.glob("*.zip")):
                version = zip_path.stem.split("-", 1)[1]
                listed.append((zip_dir.name, version, zip_path.stat().st_size))
        (out_dir / "index.html").write_text(render_index(listed, checksum), encoding="utf-8")

        return [f"{addon_id}/{addon_id}-{version}.zip" for addon_id, version, _ in listed]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish the Kodi repository onto the Pages site")
    parser.add_argument("--out", default=str(REPO_ROOT / "site" / "repo"), help="output directory")
    arguments = parser.parse_args(argv)
    out_dir = Path(arguments.out)
    built = build(out_dir)
    print(f"wrote {out_dir}")
    for name in built:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
