from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

FIXTURES = REPO_ROOT / "fixtures" / "primary" / "2026-11-29"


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


# -- Secondary lane ---------------------------------------------------------

SECONDARY_FIXTURES = REPO_ROOT / "fixtures" / "secondary" / "2026-11-30"


def read_secondary_fixture(name: str) -> str:
    return (SECONDARY_FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def secondary_grid() -> str:
    return read_secondary_fixture("genre-korean-drama.html")


@pytest.fixture(scope="session")
def secondary_latest() -> str:
    return read_secondary_fixture("latest.json")


@pytest.fixture(scope="session")
def secondary_taxonomy() -> str:
    return read_secondary_fixture("taxonomy.json")


@pytest.fixture(scope="session")
def secondary_search_latin() -> str:
    return read_secondary_fixture("search-latin.json")


@pytest.fixture(scope="session")
def secondary_search_korean() -> str:
    return read_secondary_fixture("search-korean-input.json")


@pytest.fixture(scope="session")
def secondary_series_page() -> str:
    return read_secondary_fixture("series-page.html")


@pytest.fixture(scope="session")
def secondary_watch_page() -> str:
    return read_secondary_fixture("watch-page.html")


# -- Primary B lane ---------------------------------------------------------

PRIMARY_B_FIXTURES = REPO_ROOT / "fixtures" / "primary_b" / "2026-12-01"


def read_primary_b_fixture(name: str) -> str:
    return (PRIMARY_B_FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def primary_b_listing() -> str:
    return read_primary_b_fixture("listing-latest.html")


@pytest.fixture(scope="session")
def primary_b_program_page() -> str:
    return read_primary_b_fixture("program-page.html")


@pytest.fixture(scope="session")
def primary_b_embed_page() -> str:
    return read_primary_b_fixture("embed-page.html")


@pytest.fixture(scope="session")
def primary_b_search_korean() -> str:
    return read_primary_b_fixture("search-korean-input.html")
