"""Everything the service reads from its environment, validated once at boot.

The environment file lives on the Docker host, outside the repository, mode 600. This module is the
only place that knows the variable names, so a typo fails here instead of turning into a request to
nowhere.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from krstream import __version__

# Adapters this release can boot: the three live lanes, plus the parked kiwidisk stub, which is
# listed because the registry has a module for it and boots it disabled. Naming it is an explicit
# operator decision; nothing about it is polled by default.
KNOWN_ADAPTERS = ("primary", "viki_api", "secondary", "kiwidisk")

# The credential variables of the parked kiwidisk lane, named here because this module is the only
# place that knows variable names. An empty value means "not set"; only the stub uses them, it reads
# them, and it sends them nowhere.
KIWIDISK_USERNAME_ENV = "KIWIDISK_USERNAME"
KIWIDISK_PASSWORD_ENV = "KIWIDISK_PASSWORD"

# Which variables belong to which adapter, so the one module that knows names also says who uses
# them. The parked lane is the only one with user credentials: the Viki lane's client values are
# public and built into its adapter.
CREDENTIAL_ENV_VARS: dict[str, tuple[str, str]] = {
    "kiwidisk": (KIWIDISK_USERNAME_ENV, KIWIDISK_PASSWORD_ENV)
}

# Values that must never reach the service: an operator who skipped the secrets step gets an error,
# not a running service guarded by the example token.
PLACEHOLDER_PREFIXES = ("replace-with", "changeme", "change-me", "your-", "<")

DEFAULT_USER_AGENT = f"krstream/{__version__} (+https://github.com/blastbeng/krstream)"

MIN_POLL_INTERVAL_MINUTES = 10

# A proxy for media traffic only, when the source's media host refuses our network. Standard proxy
# URLs are http(s); a SOCKS proxy would need a dependency, so this release speaks http(s) only.
MEDIA_PROXY_SCHEMES = ("http", "https")


class ConfigError(RuntimeError):
    """The environment cannot produce a runnable service."""


def _text(env: Mapping[str, str], key: str, default: str | None = None) -> str:
    raw = env.get(key)
    if raw is None or not raw.strip():
        if default is None:
            raise ConfigError(f"{key} is required")
        return default
    return raw.strip()


def _integer(
    env: Mapping[str, str],
    key: str,
    default: int,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ConfigError(f"{key} must be an integer, got {raw!r}") from error
    if minimum is not None and value < minimum:
        raise ConfigError(f"{key} must be at least {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{key} must be at most {maximum}, got {value}")
    return value


def _adapter_names(raw: str) -> tuple[str, ...]:
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not names:
        raise ConfigError("KRSTREAM_ADAPTERS is empty")
    unknown = [name for name in names if name not in KNOWN_ADAPTERS]
    if unknown:
        known = ", ".join(KNOWN_ADAPTERS)
        raise ConfigError(f"unknown adapter(s) {', '.join(unknown)}; this release has: {known}")
    return names


def _token(raw: str) -> str:
    value = raw.strip()
    if value.lower().startswith(PLACEHOLDER_PREFIXES):
        raise ConfigError("KRSTREAM_API_TOKEN still carries the example placeholder")
    if len(value) < 16:
        raise ConfigError("KRSTREAM_API_TOKEN is too short; use at least 16 characters")
    return value


def _optional_text(env: Mapping[str, str], key: str) -> str | None:
    """An optional setting: an empty value means "not set", it is never an error."""
    raw = env.get(key, "").strip()
    return raw or None


def _proxy_url(raw: str, key: str) -> str:
    """A proxy is an address, not a path: scheme plus host plus optional port, nothing else."""
    value = raw.strip().rstrip("/")
    if value.lower().startswith(PLACEHOLDER_PREFIXES):
        raise ConfigError(f"{key} still carries the example placeholder")
    parts = urlsplit(value)
    if parts.scheme.lower() not in MEDIA_PROXY_SCHEMES:
        allowed = ", ".join(MEDIA_PROXY_SCHEMES)
        raise ConfigError(f"{key} must be an {allowed} proxy URL, got the scheme {parts.scheme!r}")
    if not parts.netloc:
        raise ConfigError(f"{key} must name a host, got {value!r}")
    return value


def _proxy_sources(raw: str | None, adapters: tuple[str, ...]) -> tuple[str, ...]:
    """Which lanes' media goes through the proxy. Only lanes that are actually enabled count."""
    if not raw:
        return ()
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not names:
        raise ConfigError("KRSTREAM_MEDIA_PROXY_SOURCES is set but names no adapter")
    unknown = [name for name in names if name not in adapters]
    if unknown:
        enabled = ", ".join(adapters)
        raise ConfigError(
            f"KRSTREAM_MEDIA_PROXY_SOURCES names {', '.join(unknown)}; enabled: {enabled}"
        )
    return names


@dataclass(frozen=True, slots=True)
class Settings:
    api_token: str
    host: str = "0.0.0.0"
    port: int = 8080
    db_path: str = "/data/krstream.sqlite3"
    log_level: str = "INFO"
    adapters: tuple[str, ...] = ("primary",)
    poll_interval_minutes: int = 12
    http_cache_seconds: int = 600
    resolve_cache_seconds: int = 120
    request_timeout_seconds: int = 20
    breaker_failures: int = 3
    breaker_reset_seconds: int = 60
    user_agent: str = DEFAULT_USER_AGENT
    base_urls: dict[str, str] = field(default_factory=dict)
    media_proxy_url: str | None = None
    media_proxy_sources: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env
        adapters = _adapter_names(_text(source, "KRSTREAM_ADAPTERS", "primary"))
        base_urls: dict[str, str] = {}
        if "primary" in adapters:
            base_urls["primary"] = _text(source, "KRSTREAM_PRIMARY_BASE_URL").rstrip("/")
        if "viki_api" in adapters:
            base_urls["viki_api"] = _text(source, "KRSTREAM_VIKI_BASE_URL").rstrip("/")
        if "secondary" in adapters:
            base_urls["secondary"] = _text(source, "KRSTREAM_SECONDARY_BASE_URL").rstrip("/")
        if "kiwidisk" in adapters:
            base_urls["kiwidisk"] = _text(source, "KRSTREAM_KIWIDISK_BASE_URL").rstrip("/")
        return cls(
            api_token=_token(_text(source, "KRSTREAM_API_TOKEN")),
            host=_text(source, "KRSTREAM_HOST", "0.0.0.0"),
            port=_integer(source, "KRSTREAM_PORT", 8080, minimum=1, maximum=65535),
            db_path=_text(source, "KRSTREAM_DB_PATH", "/data/krstream.sqlite3"),
            log_level=_text(source, "KRSTREAM_LOG_LEVEL", "INFO").upper(),
            adapters=adapters,
            poll_interval_minutes=_integer(
                source,
                "KRSTREAM_POLL_INTERVAL_MINUTES",
                12,
                minimum=MIN_POLL_INTERVAL_MINUTES,
            ),
            http_cache_seconds=_integer(source, "KRSTREAM_HTTP_CACHE_SECONDS", 600, minimum=0),
            resolve_cache_seconds=_integer(
                source, "KRSTREAM_RESOLVE_CACHE_SECONDS", 120, minimum=0
            ),
            request_timeout_seconds=_integer(
                source, "KRSTREAM_REQUEST_TIMEOUT_SECONDS", 20, minimum=5, maximum=120
            ),
            breaker_failures=_integer(source, "KRSTREAM_BREAKER_FAILURES", 3, minimum=1),
            breaker_reset_seconds=_integer(
                source, "KRSTREAM_BREAKER_RESET_SECONDS", 60, minimum=10
            ),
            user_agent=_text(source, "KRSTREAM_USER_AGENT", DEFAULT_USER_AGENT),
            base_urls=base_urls,
            media_proxy_url=(
                _proxy_url(proxy, "KRSTREAM_MEDIA_PROXY_URL")
                if (proxy := _optional_text(source, "KRSTREAM_MEDIA_PROXY_URL"))
                else None
            ),
            media_proxy_sources=_proxy_sources(
                _optional_text(source, "KRSTREAM_MEDIA_PROXY_SOURCES"), adapters
            ),
        )
