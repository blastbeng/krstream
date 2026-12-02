from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from publish_installer_dir import INSTALLER, main  # noqa: E402

PAYLOAD = b"the one Kodi artifact"


def release(tmp_path: Path, *, checksum: str | None = None) -> Path:
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / INSTALLER).write_bytes(PAYLOAD)
    digest = hashlib.sha256(PAYLOAD).hexdigest()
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


def test_the_listing_is_a_plain_directory_index(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    page = (site / "repo" / "index.html").read_text(encoding="utf-8")
    # The file name is the link: no prose, no separate "direct link", no localized copies.
    assert '<a href="../">../</a>' in page
    assert f'<a href="{INSTALLER}">{INSTALLER}</a>' in page
    assert f'<a href="{INSTALLER}.sha256">{INSTALLER}.sha256</a>' in page
    assert "Direct link" not in page
    assert "https://" not in page
    assert hashlib.sha256(PAYLOAD).hexdigest() not in page
    assert not (site / "ko").exists()
    assert not (site / "it").exists()


def test_a_checksum_that_does_not_match_publishes_nothing(tmp_path):
    assets = release(tmp_path, checksum="0" * 64)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 1
    assert not (site / "repo").exists()


def test_a_missing_checksum_asset_is_refused(tmp_path):
    assets = release(tmp_path)
    (assets / f"{INSTALLER}.sha256").unlink()

    assert main(["--assets", str(assets), "--site", str(tmp_path / "site")]) == 1


def test_stale_pages_and_older_versions_are_removed(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"
    (site / "repo").mkdir(parents=True)
    (site / "repo" / "krstream-installer-old.zip").write_bytes(b"an older version")
    (site / "repo" / "addons.xml").write_text("<addons/>", encoding="utf-8")
    (site / "ko" / "repo").mkdir(parents=True)
    (site / "ko" / "repo" / "index.html").write_text("old", encoding="utf-8")

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    assert sorted(path.name for path in (site / "repo").iterdir()) == [
        "index.html",
        INSTALLER,
        f"{INSTALLER}.sha256",
    ]
    assert not (site / "ko" / "repo").exists()
