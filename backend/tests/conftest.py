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
