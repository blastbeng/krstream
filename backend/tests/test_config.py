from __future__ import annotations

import pytest

from krstream import __version__
from krstream.config import CREDENTIAL_ENV_VARS, ConfigError, Settings

TOKEN = "x" * 24
BASE = {
    "KRSTREAM_API_TOKEN": TOKEN,
    "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid",
}


def test_minimal_environment_produces_defaults() -> None:
    settings = Settings.from_env(BASE)
    assert settings.port == 8080
    assert settings.db_path == "/data/krstream.sqlite3"
    assert settings.adapters == ("primary",)
    assert settings.poll_interval_minutes == 12
    assert settings.base_urls == {"primary": "https://source.invalid"}
    assert settings.user_agent.startswith(f"krstream/{__version__} (+")


def test_token_is_required() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_API_TOKEN is required"):
        Settings.from_env({"KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid"})


def test_short_token_is_rejected() -> None:
    with pytest.raises(ConfigError, match="too short"):
        Settings.from_env({**BASE, "KRSTREAM_API_TOKEN": "short"})


@pytest.mark.parametrize("placeholder", ["replace-with-a-long-random-string", "changeme-please"])
def test_placeholder_token_is_rejected(placeholder: str) -> None:
    with pytest.raises(ConfigError, match="placeholder"):
        Settings.from_env({**BASE, "KRSTREAM_API_TOKEN": placeholder})


def test_poll_interval_below_ten_minutes_is_rejected() -> None:
    with pytest.raises(ConfigError, match="at least 10"):
        Settings.from_env({**BASE, "KRSTREAM_POLL_INTERVAL_MINUTES": "5"})


def test_poll_interval_at_the_floor_is_accepted() -> None:
    settings = Settings.from_env({**BASE, "KRSTREAM_POLL_INTERVAL_MINUTES": "10"})
    assert settings.poll_interval_minutes == 10


def test_unknown_adapter_is_rejected_not_ignored() -> None:
    with pytest.raises(ConfigError, match="unknown adapter"):
        Settings.from_env({**BASE, "KRSTREAM_ADAPTERS": "primary,nope"})


def test_the_parked_lane_is_known_by_name_and_boots_disabled() -> None:
    settings = Settings.from_env(
        {
            **BASE,
            "KRSTREAM_ADAPTERS": "primary,kiwidisk",
            "KRSTREAM_KIWIDISK_BASE_URL": "https://lane.invalid",
            "KIWIDISK_USERNAME": "operator-account",  # secret-check: allow
            "KIWIDISK_PASSWORD": "operator-password",  # secret-check: allow
        }
    )
    assert settings.adapters == ("primary", "kiwidisk")
    assert settings.base_urls["kiwidisk"] == "https://lane.invalid"


def test_naming_the_parked_lane_without_a_base_url_fails_at_boot() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_KIWIDISK_BASE_URL is required"):
        Settings.from_env({**BASE, "KRSTREAM_ADAPTERS": "primary,kiwidisk"})


def test_the_credential_variables_are_documented_knowledge() -> None:
    assert CREDENTIAL_ENV_VARS == {"kiwidisk": ("KIWIDISK_USERNAME", "KIWIDISK_PASSWORD")}


def test_the_viki_lane_is_enabled_by_name() -> None:
    settings = Settings.from_env(
        {
            **BASE,
            "KRSTREAM_ADAPTERS": "primary,viki_api",
            "KRSTREAM_VIKI_BASE_URL": "https://api.invalid",
        }
    )
    assert settings.adapters == ("primary", "viki_api")
    assert settings.base_urls == {
        "primary": "https://source.invalid",
        "viki_api": "https://api.invalid",
    }


def test_enabling_the_viki_lane_without_a_base_url_fails_at_boot() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_VIKI_BASE_URL is required"):
        Settings.from_env({**BASE, "KRSTREAM_ADAPTERS": "primary,viki_api"})


def test_the_secondary_lane_is_enabled_by_name() -> None:
    settings = Settings.from_env(
        {
            **BASE,
            "KRSTREAM_ADAPTERS": "primary,secondary",
            "KRSTREAM_SECONDARY_BASE_URL": "https://source.invalid",
        }
    )
    assert settings.adapters == ("primary", "secondary")
    assert settings.base_urls == {
        "primary": "https://source.invalid",
        "secondary": "https://source.invalid",
    }


def test_enabling_the_secondary_lane_without_a_base_url_fails_at_boot() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_SECONDARY_BASE_URL is required"):
        Settings.from_env({**BASE, "KRSTREAM_ADAPTERS": "primary,secondary"})


def test_enabled_adapter_without_a_base_url_fails_at_boot() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_PRIMARY_BASE_URL is required"):
        Settings.from_env({"KRSTREAM_API_TOKEN": TOKEN})


def test_integer_variables_are_validated() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_PORT"):
        Settings.from_env({**BASE, "KRSTREAM_PORT": "http"})
    with pytest.raises(ConfigError, match="KRSTREAM_PORT must be at most 65535"):
        Settings.from_env({**BASE, "KRSTREAM_PORT": "70000"})


def test_base_url_loses_its_trailing_slash() -> None:
    settings = Settings.from_env({**BASE, "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid/"})
    assert settings.base_urls["primary"] == "https://source.invalid"


def test_the_operator_blacklist_takes_addresses_and_bare_hosts() -> None:
    settings = Settings.from_env(
        {
            **BASE,
            "KRSTREAM_PROXY_BLACKLIST": "203.0.113.9:8080, 203.0.113.7,203.0.113.9:8080",
        }
    )
    assert settings.proxy_blacklist == ("203.0.113.9:8080", "203.0.113.7")
    assert settings.proxy_blacklist_minutes == 24 * 60


@pytest.mark.parametrize(
    "value",
    ["proxy.example", "203.0.113.9:0", "203.0.113.9:99999", "203.0.113.9:port", "2001:db8::1"],
)
def test_a_blacklist_entry_that_is_not_an_address_fails_at_boot(value: str) -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_PROXY_BLACKLIST"):
        Settings.from_env({**BASE, "KRSTREAM_PROXY_BLACKLIST": value})


def test_a_blacklist_ttl_below_the_floor_is_rejected() -> None:
    with pytest.raises(ConfigError, match="at least 30"):
        Settings.from_env({**BASE, "KRSTREAM_PROXY_BLACKLIST_MINUTES": "5"})


def test_the_media_tls_mode_defaults_to_auto() -> None:
    assert Settings.from_env(BASE).media_tls_verify == "auto"
    assert Settings.from_env({**BASE, "KRSTREAM_MEDIA_TLS_VERIFY": "STRICT"}).media_tls_verify == (
        "strict"
    )


def test_a_media_tls_mode_that_is_not_a_mode_fails_at_boot() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_MEDIA_TLS_VERIFY"):
        Settings.from_env({**BASE, "KRSTREAM_MEDIA_TLS_VERIFY": "maybe"})
