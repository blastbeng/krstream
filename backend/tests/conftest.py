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
