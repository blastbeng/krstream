from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

FIXTURES = REPO_ROOT / "fixtures" / "dotoritv" / "2026-11-29"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def drama_grid() -> str:
    return read_fixture("drama-grid.html")


@pytest.fixture(scope="session")
def play_page() -> str:
    return read_fixture("play-page.html")


@pytest.fixture(scope="session")
def video_page() -> str:
    return read_fixture("video-page.html")


@pytest.fixture(scope="session")
def media_playlist() -> str:
    return read_fixture("playlist.m3u8")


@pytest.fixture(scope="session")
def geo_matrix() -> str:
    return read_fixture("media-geo-matrix.txt")


class FixedHosts:
    """A resolver that always answers with one address, for tests about wiring, not discovery."""

    def __init__(self, address: str = "https://source.invalid") -> None:
        self.address = address
        self.forgotten: list[tuple[str, str]] = []

    def host_for(self, name: str) -> str:
        return self.address

    def invalidate(self, name: str, reason: str = "") -> None:
        self.forgotten.append((name, reason))


@pytest.fixture()
def hosts() -> FixedHosts:
    return FixedHosts()


# -- Viki lane --------------------------------------------------------------

VIKI_FIXTURES = REPO_ROOT / "fixtures" / "viki" / "2026-11-30"


def read_viki_fixture(name: str) -> str:
    return (VIKI_FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def viki_drama() -> str:
    return read_viki_fixture("search-drama.json")


@pytest.fixture(scope="session")
def viki_variety() -> str:
    return read_viki_fixture("search-variety.json")


@pytest.fixture(scope="session")
def viki_movie() -> str:
    return read_viki_fixture("search-movie.json")


@pytest.fixture(scope="session")
def viki_korean_query() -> str:
    return read_viki_fixture("search-korean-input.json")


@pytest.fixture(scope="session")
def viki_recent() -> str:
    return read_viki_fixture("videos.json")


@pytest.fixture(scope="session")
def viki_episodes() -> str:
    return read_viki_fixture("series-episodes.json")


# -- Dramacool lane ---------------------------------------------------------

DRAMACOOL_FIXTURES = REPO_ROOT / "fixtures" / "dramacool" / "2026-11-30"


def read_dramacool_fixture(name: str) -> str:
    return (DRAMACOOL_FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def dramacool_grid() -> str:
    return read_dramacool_fixture("genre-korean-drama.html")


@pytest.fixture(scope="session")
def dramacool_latest() -> str:
    return read_dramacool_fixture("latest.json")


@pytest.fixture(scope="session")
def dramacool_taxonomy() -> str:
    return read_dramacool_fixture("taxonomy.json")


@pytest.fixture(scope="session")
def dramacool_search_latin() -> str:
    return read_dramacool_fixture("search-latin.json")


@pytest.fixture(scope="session")
def dramacool_search_korean() -> str:
    return read_dramacool_fixture("search-korean-input.json")


@pytest.fixture(scope="session")
def dramacool_series_page() -> str:
    return read_dramacool_fixture("series-page.html")


@pytest.fixture(scope="session")
def dramacool_watch_page() -> str:
    return read_dramacool_fixture("watch-page.html")


# -- Primary B lane ---------------------------------------------------------

NUNOO_FIXTURES = REPO_ROOT / "fixtures" / "nunoo" / "2026-12-01"


def read_nunoo_fixture(name: str) -> str:
    return (NUNOO_FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def nunoo_listing() -> str:
    return read_nunoo_fixture("listing-latest.html")


@pytest.fixture(scope="session")
def nunoo_program_page() -> str:
    return read_nunoo_fixture("program-page.html")


@pytest.fixture(scope="session")
def nunoo_embed_page() -> str:
    return read_nunoo_fixture("embed-page.html")


@pytest.fixture(scope="session")
def nunoo_search_korean() -> str:
    return read_nunoo_fixture("search-korean-input.html")
