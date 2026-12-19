from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pages  # noqa: E402  (after the path is set up)

# Every response is built in code (see ``tests/pages.py``): nothing here reads a file, so a test
# input can never become a fallback the runtime serves.


@pytest.fixture(scope="session")
def drama_grid() -> str:
    return pages.dotoritv_grid()


@pytest.fixture(scope="session")
def play_page() -> str:
    return pages.dotoritv_play_page()


@pytest.fixture(scope="session")
def dotoritv_nav() -> str:
    """What the primary prints as its own category navigation, read on every poll."""
    return pages.dotoritv_nav()


@pytest.fixture(scope="session")
def dotoritv_nav_after_a_rotation() -> str:
    """The same navigation on a later day: one lane renamed, one dropped, one added."""
    return pages.dotoritv_nav_after_a_rotation()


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


@pytest.fixture(scope="session")
def viki_drama() -> str:
    return pages.viki_drama()


@pytest.fixture(scope="session")
def viki_variety() -> str:
    return pages.viki_variety()


@pytest.fixture(scope="session")
def viki_movie() -> str:
    return pages.viki_movie()


@pytest.fixture(scope="session")
def viki_korean_query() -> str:
    return pages.viki_korean_query()


@pytest.fixture(scope="session")
def viki_recent() -> str:
    return pages.viki_recent()


@pytest.fixture(scope="session")
def viki_episodes() -> str:
    return pages.viki_episodes()


# -- Dramacool lane ---------------------------------------------------------


@pytest.fixture(scope="session")
def dramacool_home() -> str:
    return pages.dramacool_home()


@pytest.fixture(scope="session")
def dramacool_shell() -> str:
    return pages.dramacool_shell()


@pytest.fixture(scope="session")
def dramacool_categories() -> str:
    return pages.dramacool_categories()


@pytest.fixture(scope="session")
def dramacool_posts() -> str:
    return pages.dramacool_posts()


@pytest.fixture(scope="session")
def dramacool_search_empty() -> str:
    return pages.dramacool_search_empty()


@pytest.fixture(scope="session")
def dramacool_series_page() -> str:
    return pages.dramacool_series_page()


@pytest.fixture(scope="session")
def dramacool_movie_page() -> str:
    return pages.dramacool_movie_page()


@pytest.fixture(scope="session")
def dramacool_episode_page() -> str:
    return pages.dramacool_episode_page()


@pytest.fixture(scope="session")
def dramacool_embed_page() -> str:
    return pages.dramacool_embed_page()


@pytest.fixture(scope="session")
def dramacool_source_ok() -> str:
    return pages.dramacool_source_ok()


@pytest.fixture(scope="session")
def dramacool_source_busy() -> str:
    return pages.dramacool_source_busy()


# -- Primary B lane ---------------------------------------------------------


@pytest.fixture(scope="session")
def nunoo_nav() -> str:
    """What the mirror family prints as its own browse navigation, read on every poll."""
    return pages.nunoo_nav()


@pytest.fixture(scope="session")
def nunoo_listing() -> str:
    return pages.nunoo_listing()


@pytest.fixture(scope="session")
def nunoo_program_page() -> str:
    return pages.nunoo_program_page()


@pytest.fixture(scope="session")
def nunoo_embed_page() -> str:
    return pages.nunoo_embed_page()


@pytest.fixture(scope="session")
def nunoo_search_korean() -> str:
    return pages.nunoo_search_korean()
