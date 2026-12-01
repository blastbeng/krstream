from __future__ import annotations

import pytest

from krstream.adapters import ADAPTERS, AdapterError, AdapterUnsupported, build_adapters
from krstream.adapters.kiwidisk import KiwidiskAdapter
from krstream.config import CREDENTIAL_ENV_VARS, Settings
from krstream.httpclient import HttpClient
from krstream.models import ContentItem
from krstream.poller import Poller
from krstream.storage import Storage

USERNAME = "operator-account"  # secret-check: allow
PASSWORD = "operator-password"  # secret-check: allow
ENV = {"KIWIDISK_USERNAME": USERNAME, "KIWIDISK_PASSWORD": PASSWORD}


def item() -> ContentItem:
    return ContentItem(
        source="kiwidisk",
        source_id="x1",
        title="어떤 작품",
        series_title="어떤 작품",
        category="drama",
        page_path="/video/x1",
    )


def adapter(credentials: dict[str, str] | None = None, fetch=None) -> KiwidiskAdapter:
    return KiwidiskAdapter("https://lane.invalid", fetch=fetch, credentials=credentials)


# -- the interface ----------------------------------------------------------


def test_the_stub_implements_the_whole_adapter_interface() -> None:
    """The registry's contract: every method the poll loop and the API can reach is implemented."""
    instance = adapter()
    for method in (
        "categories",
        "listing_path",
        "parse_listing",
        "parse_play_page",
        "play_path",
        "resolve",
        "search",
    ):
        assert callable(getattr(instance, method)), method


def test_the_registry_lists_the_parked_lane_and_boots_it_disabled() -> None:
    assert ADAPTERS["kiwidisk"] is KiwidiskAdapter
    assert KiwidiskAdapter.enabled is False


def test_the_registry_builds_the_parked_lane_only_when_it_is_named() -> None:
    built = build_adapters({"kiwidisk": "https://lane.invalid"}, None, enabled=["kiwidisk"])
    assert isinstance(built["kiwidisk"], KiwidiskAdapter)
    # The address is carried, never used: this module sends nothing anywhere.
    assert built["kiwidisk"].base_url == "https://lane.invalid"

    # The default set is what an operator gets when KRSTREAM_ADAPTERS is untouched: the live
    # lanes, and this one stays out of it.
    default = build_adapters(
        {
            "primary": "https://source.invalid",
            "primary_b": "https://source.invalid",
            "viki_api": "https://api.invalid",
            "secondary": "https://source.invalid",
            "kiwidisk": "https://lane.invalid",
        },
        None,
    )
    assert set(default) == {"primary", "primary_b", "viki_api", "secondary"}


# -- refusals: nothing is sold as working -----------------------------------


def test_every_capability_refuses_with_the_same_plain_reason() -> None:
    instance = adapter()
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.listing_path("drama")
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.parse_listing("<html></html>", "drama")
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.parse_play_page("<html></html>")
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.play_path(item())
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.resolve(item())
    with pytest.raises(AdapterUnsupported, match="paid tier"):
        instance.search("테이블")


def test_categories_answer_empty_so_a_poll_never_reaches_the_network() -> None:
    """The one method that answers: an empty category list, so the poll loop asks for nothing."""
    seen: list[str] = []

    def fetch(url: str) -> str:  # pragma: no cover - must never be called
        seen.append(url)
        return ""

    storage = Storage(":memory:")
    lane = adapter(fetch=fetch)
    storage.ensure_adapter(lane.name, enabled=lane.enabled)
    poller = Poller(storage, {lane.name: lane}, HttpClient(user_agent="krstream/test"))

    result = poller.poll(lane.name)
    assert list(lane.categories()) == []
    assert seen == []
    assert result.errors == []
    assert result.seen == 0
    row = {entry["name"]: entry for entry in storage.stats()["adapters"]}[lane.name]
    assert row["enabled"] == 0


# -- credentials: the one thing it reads ------------------------------------


def test_it_reads_the_credentials_the_config_names() -> None:
    assert CREDENTIAL_ENV_VARS["kiwidisk"] == ("KIWIDISK_USERNAME", "KIWIDISK_PASSWORD")
    settings = Settings.from_env(
        {
            "KRSTREAM_API_TOKEN": "x" * 24,
            "KRSTREAM_ADAPTERS": "primary,kiwidisk",
            "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid",
            "KRSTREAM_KIWIDISK_BASE_URL": "https://lane.invalid",
            **ENV,
        }
    )
    assert settings.adapters == ("primary", "kiwidisk")
    assert settings.base_urls["kiwidisk"] == "https://lane.invalid"

    assert settings is not None
    instance = adapter(credentials=ENV)
    report = instance.read_credentials()
    assert report["username"] == USERNAME
    assert report["password_set"] is True
    assert report["enabled"] is False
    assert report["env_vars"] == ["KIWIDISK_USERNAME", "KIWIDISK_PASSWORD"]


def test_the_environment_it_reads_is_the_one_the_config_names(monkeypatch) -> None:
    """The real read, with no credentials handed in: the two variables of the config, nothing else."""
    monkeypatch.setenv("KIWIDISK_USERNAME", USERNAME)
    monkeypatch.setenv("KIWIDISK_PASSWORD", PASSWORD)
    monkeypatch.setenv("KIWIDISK_SOMETHING_ELSE", "ignored")

    report = adapter().read_credentials()
    assert report["username"] == USERNAME
    assert report["password_set"] is True
    assert report["env_vars"] == ["KIWIDISK_USERNAME", "KIWIDISK_PASSWORD"]
    assert PASSWORD not in str(report)
    assert "ignored" not in str(report)


def test_it_never_prints_the_password() -> None:
    report = adapter(credentials=ENV).read_credentials()
    assert PASSWORD not in str(report)
    assert PASSWORD not in repr(report)
    assert report["password_set"] is True


def test_an_empty_environment_is_not_an_error_until_the_lane_is_used() -> None:
    settings = Settings.from_env(
        {
            "KRSTREAM_API_TOKEN": "x" * 24,
            "KRSTREAM_ADAPTERS": "primary,kiwidisk",
            "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid",
            "KRSTREAM_KIWIDISK_BASE_URL": "https://lane.invalid",
        }
    )
    assert settings.adapters == ("primary", "kiwidisk")

    lane = adapter(credentials={})
    assert lane.read_credentials()["password_set"] is False
    with pytest.raises(AdapterError, match="KIWIDISK_PASSWORD is empty"):
        lane.require_credentials({})
    with pytest.raises(AdapterError, match="KIWIDISK_USERNAME"):
        lane.require_credentials({"KIWIDISK_PASSWORD": PASSWORD})
    assert lane.require_credentials(ENV) == {
        "KIWIDISK_USERNAME": USERNAME,
        "KIWIDISK_PASSWORD": PASSWORD,
    }
