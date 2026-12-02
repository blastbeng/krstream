"""The Kodi repository the Pages site publishes under /krstream/repo.

Kodi only treats a path as a repository when it can read addons.xml, verify its checksum and reach
the zips the catalogue names, so the layout is the contract and these tests hold it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO_ROOT / "scripts" / "build_kodi_repo.py"
PLUGIN_ID = "plugin.video.krstream"
REPO_ADDON_ID = "repository.krstream"
PUBLISHED = "https://blastbeng.github.io/krstream/repo"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_kodi_repo", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest(addon_id: str) -> ElementTree.Element:
    return ElementTree.parse(REPO_ROOT / "addon" / addon_id / "addon.xml").getroot()


def catalogue(path: Path) -> dict[str, ElementTree.Element]:
    root = ElementTree.parse(path).getroot()
    return {entry.get("id"): entry for entry in root}


def extension(entry: ElementTree.Element, point: str) -> ElementTree.Element:
    return next(
        child for child in entry if child.tag == "extension" and child.get("point") == point
    )


def test_two_manifests_ride_the_same_release():
    assert manifest(PLUGIN_ID).get("version") == manifest(REPO_ADDON_ID).get("version")


def test_repository_layout(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    version = manifest(PLUGIN_ID).get("version")
    for name in ("addons.xml", "addons.xml.md5", "index.html"):
        assert (tmp_path / name).is_file(), f"{name} is missing"
    for addon_id in (PLUGIN_ID, REPO_ADDON_ID):
        zip_path = tmp_path / addon_id / f"{addon_id}-{version}.zip"
        assert zip_path.is_file(), f"{zip_path} is missing: Kodi looks in <addon-id>/ for the zip"
        # The manifest names <icon>icon.png</icon>, which Kodi resolves beside the zip: a missing
        # file there is a 404 in every user's log, and a blank tile in the repository listing.
        assert (tmp_path / addon_id / "icon.png").is_file(), f"{addon_id} icon is missing"
        with zipfile.ZipFile(zip_path) as archive:
            names = archive.namelist()
            assert f"{addon_id}/addon.xml" in names, f"{addon_id} zip must hold its folder"
            for element in manifest(addon_id).iter("assets"):
                for asset in element:
                    assert f"{addon_id}/{asset.text}" in names, f"{asset.text} is not in the zip"


def test_checksum_matches_the_catalogue(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    digest = hashlib.md5((tmp_path / "addons.xml").read_bytes()).hexdigest()
    assert (tmp_path / "addons.xml.md5").read_text(encoding="utf-8").strip() == digest


def test_catalogue_lists_both_addons_sorted_by_id(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    listed = [entry.get("id") for entry in ElementTree.parse(tmp_path / "addons.xml").getroot()]
    assert sorted(listed) == listed
    assert set(listed) == {PLUGIN_ID, REPO_ADDON_ID}
    for addon_id, entry in catalogue(tmp_path / "addons.xml").items():
        source = manifest(addon_id)
        assert entry.get("version") == source.get("version")
        metadata = extension(entry, "xbmc.addon.metadata")
        assert metadata.find("summary") is not None  # Kodi shows name and summary
        assert metadata.find("description") is not None


def test_repository_addon_points_at_the_published_path(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    entry = catalogue(tmp_path / "addons.xml")[REPO_ADDON_ID]
    points = extension(entry, "xbmc.addon.repository").find("dir")
    assert points.find("info").text == f"{PUBLISHED}/addons.xml"
    assert points.find("checksum").text == f"{PUBLISHED}/addons.xml.md5"
    assert points.find("datadir").text == f"{PUBLISHED}/"
    assert points.find("datadir").get("zip") == "true"


def test_index_links_point_at_files_that_exist(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    hrefs = re.findall(r'href="([^"]+)"', html)
    local = [href for href in hrefs if not href.startswith("../")]
    assert len(local) >= 4  # the two add-on folders, the catalogue and its checksum
    for href in local:
        assert (tmp_path / href).exists(), f"{href} is linked but was not built"
    for language in ("en", "ko", "it"):
        assert f"../{language}/install-from-repository/" in hrefs, f"{language} guide is not linked"


KODI_ANCHOR = re.compile(r'<a href="([^"]*)"[^>]*>\s*(.*?)\s*</a>', re.IGNORECASE | re.DOTALL)


def kodi_entries(html: str) -> list[tuple[str, bool]]:
    """What Kodi's HTTP directory reader makes of a page, on the rules of ``HTTPDirectory.cpp``.

    An anchor becomes an entry only when its text equals its target with the slashes trimmed —
    folders, whose target ends with ``/``, included. Anything else is dropped, which is how a page
    full of links can still list as an empty source. Reproduced here so the contract is tested
    without a Kodi box.
    """
    entries = []
    for match in KODI_ANCHOR.finditer(html):
        target = match.group(1).lstrip("/").split("?")[0].split("#")[0]
        text = match.group(2).strip()
        trimmed = target.rstrip("/")
        if trimmed in ("", ".."):
            continue
        if text.rstrip("/") == trimmed and (":" not in text or "./" + text.rstrip("/") == target):
            entries.append((trimmed, target.endswith("/")))
    return entries


def test_index_is_a_listing_kodi_can_browse(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    entries = kodi_entries((tmp_path / "index.html").read_text(encoding="utf-8"))
    folders = sorted(name for name, is_folder in entries if is_folder)
    files = sorted(name for name, is_folder in entries if not is_folder)
    assert folders == sorted([PLUGIN_ID, REPO_ADDON_ID]), (
        "Kodi cannot enter an add-on folder it does not list, so the source installs nothing"
    )
    assert files == ["addons.xml", "addons.xml.gz", "addons.xml.md5"]
    version = manifest(PLUGIN_ID).get("version")
    for addon_id in (PLUGIN_ID, REPO_ADDON_ID):
        folder_page = (tmp_path / addon_id / "index.html").read_text(encoding="utf-8")
        listed = kodi_entries(folder_page)
        expected = f"{addon_id}-{version}.zip"
        assert listed == [(expected, False)], (
            f"{addon_id}/index.html must offer {expected} and nothing else"
        )


def test_rebuilding_leaves_no_stale_zip(tmp_path):
    builder = load_builder()
    builder.build(tmp_path)
    builder.build(tmp_path)
    version = manifest(PLUGIN_ID).get("version")
    for addon_id in (PLUGIN_ID, REPO_ADDON_ID):
        zips = sorted(path.name for path in (tmp_path / addon_id).glob("*.zip"))
        assert zips == [f"{addon_id}-{version}.zip"], f"{addon_id}/ holds more than this release"
