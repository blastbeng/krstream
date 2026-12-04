from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from publish_installer_dir import INSTALLER, main  # noqa: E402

VERSION = "9.8.7"
MANIFEST = (
    f'<addon id="plugin.video.krstream" name="krstream" version="{VERSION}" '
    'provider-name="krstream">'
    '<extension point="xbmc.python.pluginsource" library="default.py" />'
    "</addon>"
)


def release(
    tmp_path: Path, *, checksum: str | None = None, manifest: str | None = MANIFEST
) -> Path:
    assets = tmp_path / "assets"
    assets.mkdir()
    with zipfile.ZipFile(assets / INSTALLER, "w") as archive:
        archive.writestr("plugin.video.krstream/", b"")
        if manifest is not None:
            archive.writestr("plugin.video.krstream/addon.xml", manifest)
    payload = (assets / INSTALLER).read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    (assets / f"{INSTALLER}.sha256").write_text(
        f"{checksum or digest}  {INSTALLER}\n", encoding="utf-8"
    )
    return assets


def test_the_directory_holds_the_zip_its_checksum_and_the_listing(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    assert sorted(path.name for path in (site / "repo").iterdir()) == [
        "index.html",
        INSTALLER,
        f"{INSTALLER}.sha256",
    ]
    assert not (site / "repo" / "version.txt").exists()
    # The file lands there, so a directory browsed over HTTP can be installed from directly.
    assert (site / "repo" / INSTALLER).read_bytes() == (assets / INSTALLER).read_bytes()


def test_the_listing_prints_version_checksum_and_direct_url(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    page = (site / "repo" / "index.html").read_text(encoding="utf-8")
    assert VERSION in page
    assert hashlib.sha256((assets / INSTALLER).read_bytes()).hexdigest() in page
    assert f'<a href="{INSTALLER}">{INSTALLER}</a>' in page
    assert f'<a href="{INSTALLER}.sha256">' in page
    assert (
        '<a href="https://blastbeng.github.io/krstream/repo/krstream-installer.zip">'
        "https://blastbeng.github.io/krstream/repo/krstream-installer.zip</a>" in page
    )
    assert 'href="ko/repo/"' in page
    assert 'href="it/repo/"' in page


def test_each_language_has_a_listing_that_links_the_same_zip(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    for lang in ("ko", "it"):
        directory = site / lang / "repo"
        assert sorted(path.name for path in directory.iterdir()) == ["index.html"]
        page = (directory / "index.html").read_text(encoding="utf-8")
        assert VERSION in page
        assert hashlib.sha256((assets / INSTALLER).read_bytes()).hexdigest() in page
        assert f'href="../../repo/{INSTALLER}"' in page
        assert f"https://blastbeng.github.io/krstream/repo/{INSTALLER}" in page
        assert 'href="../../repo/"' in page  # back to the English listing


def test_the_localized_pages_speak_their_language(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    assert "직접 링크" in (site / "ko" / "repo" / "index.html").read_text(encoding="utf-8")
    assert "Link diretto" in (site / "it" / "repo" / "index.html").read_text(encoding="utf-8")


def test_a_checksum_that_does_not_match_publishes_nothing(tmp_path):
    assets = release(tmp_path, checksum="0" * 64)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 1
    assert not (site / "repo").exists()


def test_a_missing_checksum_asset_is_refused(tmp_path):
    assets = release(tmp_path)
    (assets / f"{INSTALLER}.sha256").unlink()

    assert main(["--assets", str(assets), "--site", str(tmp_path / "site")]) == 1


def test_a_zip_without_a_manifest_is_refused(tmp_path):
    assets = release(tmp_path, manifest=None)

    assert main(["--assets", str(assets), "--site", str(tmp_path / "site")]) == 1


def test_stale_pages_and_older_versions_are_removed(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"
    (site / "repo").mkdir(parents=True)
    (site / "repo" / "krstream-installer-old.zip").write_bytes(b"an older version")
    (site / "repo" / "addons.xml").write_text("<addons/>", encoding="utf-8")
    (site / "ko" / "repo").mkdir(parents=True)
    (site / "ko" / "repo" / "old.zip").write_bytes(b"an older version")

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    assert sorted(path.name for path in (site / "repo").iterdir()) == [
        "index.html",
        INSTALLER,
        f"{INSTALLER}.sha256",
    ]
    assert sorted(path.name for path in (site / "ko" / "repo").iterdir()) == ["index.html"]
    assert not list(site.rglob("addons.xml"))
