from __future__ import annotations

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from publish_installer_dir import INSTALLER, main  # noqa: E402

ASSETS = {
    INSTALLER: b"the one Kodi artifact",
    f"{INSTALLER}.sha256": None,  # filled with the real digest below
    "version.txt": b"1.2.3\n",
}


def release(tmp_path: Path, *, checksum: str | None = None) -> Path:
    assets = tmp_path / "assets"
    assets.mkdir()
    for name, payload in ASSETS.items():
        data = payload if payload is not None else b""
        (assets / name).write_bytes(data)
    digest = hashlib.sha256(ASSETS[INSTALLER]).hexdigest()
    (assets / f"{INSTALLER}.sha256").write_text(
        f"{checksum or digest}  {INSTALLER}\n", encoding="utf-8"
    )
    return assets


def test_the_directory_holds_the_two_files_and_the_listing_only(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    assert sorted(path.name for path in (site / "repo").iterdir()) == [
        "index.html",
        INSTALLER,
        f"{INSTALLER}.sha256",
    ]
    assert not (site / "repo" / "version.txt").exists()


def test_every_language_has_a_listing_that_prints_version_checksum_and_url(tmp_path):
    assets = release(tmp_path)
    site = tmp_path / "site"
    digest = hashlib.sha256(ASSETS[INSTALLER]).hexdigest()

    assert main(["--assets", str(assets), "--site", str(site)]) == 0

    for page in (
        site / "repo" / "index.html",
        site / "ko" / "repo" / "index.html",
        site / "it" / "repo" / "index.html",
    ):
        text = page.read_text(encoding="utf-8")
        assert "1.2.3" in text
        assert digest in text
        assert "https://blastbeng.github.io/krstream/repo/krstream-installer.zip" in text
        assert INSTALLER in text

    korean = (site / "ko" / "repo" / "index.html").read_text(encoding="utf-8")
    italian = (site / "it" / "repo" / "index.html").read_text(encoding="utf-8")
    assert "설치 프로그램" in korean
    assert "installer krstream" in italian
    # The localized pages sit outside /repo, so their file links must climb back to it.
    assert f'href="../../repo/{INSTALLER}"' in korean
    assert f'href="../../repo/{INSTALLER}.sha256"' in italian


def test_a_checksum_that_does_not_match_publishes_nothing(tmp_path):
    assets = release(tmp_path, checksum="0" * 64)
    site = tmp_path / "site"

    assert main(["--assets", str(assets), "--site", str(site)]) == 1
    assert not (site / "repo").exists()


def test_a_missing_version_asset_is_refused(tmp_path):
    assets = release(tmp_path)
    (assets / "version.txt").unlink()

    assert main(["--assets", str(assets), "--site", str(tmp_path / "site")]) == 1
