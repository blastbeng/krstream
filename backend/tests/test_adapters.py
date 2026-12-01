from __future__ import annotations

from pathlib import Path

import pytest

import krstream
from krstream.adapters import ADAPTERS, AdapterError, AdapterUnsupported, build_adapters
from krstream.adapters.primary import PrimaryAdapter
from krstream.adapters.secondary import SecondaryAdapter
from krstream.adapters.viki import VikiAdapter


def test_runtime_package_never_reads_the_committed_fixtures() -> None:
    """Fixtures are test inputs only: renaming one must not change what the service serves."""
    package = Path(krstream.__file__).parent
    for module in package.rglob("*.py"):
        assert "fixtures" not in module.read_text(encoding="utf-8"), module


def test_registry_knows_the_shipped_adapters() -> None:
    assert set(ADAPTERS) == {"primary", "primary_b", "viki_api", "secondary", "kiwidisk"}


def test_the_parked_lane_is_in_the_registry_without_joining_the_default_set() -> None:
    """Registry membership is the interface; the default build is what ships enabled."""

    def fetch(url: str) -> str:  # pragma: no cover - never called here
        return ""

    built = build_adapters(
        {
            "primary": "https://source.invalid",
            "primary_b": "https://source.invalid",
            "viki_api": "https://api.invalid",
            "secondary": "https://source.invalid",
            "kiwidisk": "https://lane.invalid",
        },
        fetch,
    )
    assert set(built) == {"primary", "primary_b", "viki_api", "secondary"}

    named = build_adapters({"kiwidisk": "https://lane.invalid"}, fetch, enabled=["kiwidisk"])
    assert named["kiwidisk"].enabled is False


def test_the_viki_lane_is_buildable_from_the_registry() -> None:
    def fetch(url: str) -> str:  # pragma: no cover - never called here
        return ""

    built = build_adapters({"viki_api": "https://api.invalid/"}, fetch, enabled=["viki_api"])
    adapter = built["viki_api"]
    assert isinstance(adapter, VikiAdapter)
    assert adapter.base_url == "https://api.invalid"
    assert adapter.enabled


def test_the_secondary_lane_is_buildable_from_the_registry() -> None:
    def fetch(url: str) -> str:  # pragma: no cover - never called here
        return ""

    built = build_adapters({"secondary": "https://source.invalid/"}, fetch, enabled=["secondary"])
    adapter = built["secondary"]
    assert isinstance(adapter, SecondaryAdapter)
    assert adapter.base_url == "https://source.invalid"
    assert adapter.enabled


def test_build_adapters_wires_base_url_and_fetcher() -> None:
    def fetch(url: str) -> str:  # pragma: no cover - never called here
        return ""

    built = build_adapters({"primary": "https://source.invalid/"}, fetch, enabled=["primary"])
    adapter = built["primary"]
    assert isinstance(adapter, PrimaryAdapter)
    assert adapter.base_url == "https://source.invalid"
    assert (
        adapter.absolute_url("//source.invalid/thumbs/a.jpg")
        == "https://source.invalid/thumbs/a.jpg"
    )


def test_enabling_an_adapter_without_a_base_url_fails_loudly() -> None:
    with pytest.raises(AdapterError):
        build_adapters({}, None, enabled=["primary"])


def test_unknown_adapter_name_fails_loudly() -> None:
    with pytest.raises(AdapterError):
        build_adapters({"nope": "https://example.invalid"}, None, enabled=["nope"])


def test_categories_and_listing_paths() -> None:
    adapter = PrimaryAdapter("https://source.invalid")
    assert [category.key for category in adapter.categories()] == [
        "drama",
        "variety",
        "news",
        "movie",
        "golf",
    ]
    assert adapter.listing_path("movie") == "/cat/movie"


def test_search_is_unsupported_until_its_step() -> None:
    adapter = PrimaryAdapter("https://source.invalid")
    with pytest.raises(AdapterUnsupported):
        adapter.search("테이블")
