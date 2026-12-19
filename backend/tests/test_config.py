from __future__ import annotations

import pytest

from krstream import __version__
from krstream.config import CREDENTIAL_ENV_VARS, ConfigError, Settings

BASE = {}


def test_minimal_environment_produces_defaults() -> None:
    settings = Settings.from_env(BASE)
    assert settings.port == 8080
    assert settings.db_path == "/data/krstream.sqlite3"
    assert settings.adapters == ("dotoritv", "nunoo", "dramacool", "viki", "kiwidisk")
    assert settings.poll_interval_minutes == 12
    assert settings.user_agent.startswith(f"krstream/{__version__} (+")


def test_no_source_address_is_configurable() -> None:
    """The addresses are discovered on the web: the settings carry no base URL at all."""
    fields = tuple(Settings.__dataclass_fields__)
    assert not [name for name in fields if name.endswith("_base_url")]
    settings = Settings.from_env(
        {
            **BASE,
            # spec-lint: allow - set on purpose to prove the settings ignore it
            "KRSTREAM_DOTORITV_BASE_URL": "https://source.invalid",
        }  # ignored on purpose
    )
    assert not hasattr(settings, "base_urls")


def test_the_discovered_address_is_trusted_for_a_transfer_window_by_default() -> None:
    assert Settings.from_env(BASE).source_host_ttl_minutes == 6 * 60
    settings = Settings.from_env({**BASE, "KRSTREAM_SOURCE_HOST_TTL_MINUTES": "90"})
    assert settings.source_host_ttl_minutes == 90


def test_a_source_host_ttl_below_the_floor_is_rejected() -> None:
    with pytest.raises(ConfigError, match="at least 15"):
        Settings.from_env({**BASE, "KRSTREAM_SOURCE_HOST_TTL_MINUTES": "5"})


def test_no_shared_api_token_is_configured() -> None:
    """The credential store is the account table, not an environment variable."""
    fields = tuple(Settings.__dataclass_fields__)
    assert "api_token" not in fields
    assert "lan_open_access" not in fields


def test_the_bootstrap_administrator_defaults_to_admin() -> None:
    settings = Settings.from_env(BASE)
    assert settings.admin_username == "admin"
    assert settings.admin_password == "admin"
    assert settings.registration_open is True


def test_the_bootstrap_administrator_is_named_by_the_operator() -> None:
    settings = Settings.from_env(
        {**BASE, "KRSTREAM_ADMIN_USERNAME": "operator", "KRSTREAM_ADMIN_PASSWORD": "on-host"}
    )
    assert settings.admin_username == "operator"
    assert settings.admin_password == "on-host"


def test_registration_can_be_closed() -> None:
    assert (
        Settings.from_env({**BASE, "KRSTREAM_REGISTRATION_OPEN": "false"}).registration_open
        is False
    )


def test_a_public_url_names_the_address_a_reverse_proxy_answers_on() -> None:
    assert Settings.from_env(BASE).public_url is None
    pinned = Settings.from_env({**BASE, "KRSTREAM_PUBLIC_URL": "https://krstream.example.org/"})
    assert pinned.public_url == "https://krstream.example.org"


def test_a_public_url_is_scheme_and_host_only() -> None:
    for value in ("krstream.example.org", "ftp://krstream.example.org", "https://x/krstream"):
        with pytest.raises(ConfigError, match="KRSTREAM_PUBLIC_URL"):
            Settings.from_env({**BASE, "KRSTREAM_PUBLIC_URL": value})


def test_poll_interval_below_ten_minutes_is_rejected() -> None:
    with pytest.raises(ConfigError, match="at least 10"):
        Settings.from_env({**BASE, "KRSTREAM_POLL_INTERVAL_MINUTES": "5"})


def test_poll_interval_at_the_floor_is_accepted() -> None:
    settings = Settings.from_env({**BASE, "KRSTREAM_POLL_INTERVAL_MINUTES": "10"})
    assert settings.poll_interval_minutes == 10


def test_unknown_adapter_is_rejected_not_ignored() -> None:
    with pytest.raises(ConfigError, match="unknown adapter"):
        Settings.from_env({**BASE, "KRSTREAM_ADAPTERS": "dotoritv,nope"})


def test_the_kiwidisk_lane_is_known_by_name_and_takes_its_account_from_the_host() -> None:
    settings = Settings.from_env(
        {
            **BASE,
            "KRSTREAM_ADAPTERS": "dotoritv,kiwidisk",
            "KIWIDISK_USERNAME": "operator-account",  # secret-check: allow
            "KIWIDISK_PASSWORD": "operator-password",  # secret-check: allow
        }
    )
    assert settings.adapters == ("dotoritv", "kiwidisk")


def test_every_lane_boots_from_its_name_alone() -> None:
    settings = Settings.from_env(
        {**BASE, "KRSTREAM_ADAPTERS": "dotoritv,nunoo,viki,dramacool,kiwidisk"}
    )
    assert settings.adapters == ("dotoritv", "nunoo", "viki", "dramacool", "kiwidisk")


def test_the_credential_variables_are_documented_knowledge() -> None:
    assert CREDENTIAL_ENV_VARS == {"kiwidisk": ("KIWIDISK_USERNAME", "KIWIDISK_PASSWORD")}


def test_integer_variables_are_validated() -> None:
    with pytest.raises(ConfigError, match="KRSTREAM_PORT"):
        Settings.from_env({**BASE, "KRSTREAM_PORT": "http"})
    with pytest.raises(ConfigError, match="KRSTREAM_PORT must be at most 65535"):
        Settings.from_env({**BASE, "KRSTREAM_PORT": "70000"})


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


def test_the_default_proxy_lists_are_the_ones_that_answered_live() -> None:
    lists = Settings.from_env(BASE).proxy_list_urls
    assert any("TheSpeedX/PROXY-List" in url for url in lists)
    countries = {url.split("country=")[-1] for url in lists if "geonode" in url}
    assert {"US", "CA", "BR", "IN"} <= countries
