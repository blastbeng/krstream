"""Everything the service reads from its environment, validated once at boot.

The environment file lives on the Docker host, outside the repository, mode 600. This module is the
only place that knows the variable names, so a typo fails here instead of turning into a request to
nowhere.
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from krstream import __version__

# Adapters this release can boot. The default build is the two primaries plus the viki lane and the
# kiwidisk lane: viki needs no host secret (its client identifier is read from the provider's own
# public web client and proved before use, §13), and kiwidisk indexes the live catalogue while its
# playback stays gated by the source's signed-in paid tier (§0B.4, §18). dramacool stays in the
# registry but out of the default build — measured again on 2026-12-03, its public fronts answer as
# shells and the platform's domains were taken over — and registers disabled whenever it is named,
# so a menu never offers a source with nothing behind it (§18, §21.3).
KNOWN_ADAPTERS = ("dotoritv", "nunoo", "viki", "dramacool", "kiwidisk")

# What a host gets when KRSTREAM_ADAPTERS is untouched. Order is the order lanes are built in, so the
# two primaries stay first.
DEFAULT_ADAPTERS = ("dotoritv", "nunoo", "viki", "kiwidisk")

# The credential variables of the kiwidisk account lane, named here because this module is the only
# place that knows variable names. An empty value means "not set"; the adapter reports the lane as
# degraded and never invents a credential (§13).
KIWIDISK_USERNAME_ENV = "KIWIDISK_USERNAME"
KIWIDISK_PASSWORD_ENV = "KIWIDISK_PASSWORD"

# Which variables belong to which adapter, so the one module that knows names also says who uses
# them. No client identifier or secret is built into any adapter: a lane that needs one asks the
# credential provider, and the operator names it in the environment or in the secrets directory.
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

# The media router: direct first, then the proxies, until one answers. "off" leaves every request
# direct (and the operator's static proxy, when one is set, is still used).
ROUTER_MODES = ("auto", "off")

# How the media lane treats an origin certificate it cannot validate. "auto" walks the routes with
# verification and, when a rejected certificate is all that failed, walks them again without it —
# always as a second pass, never as the first attempt. "strict" never relaxes (a lane with a broken
# certificate then fails loudly), "off" never verifies.
TLS_VERIFY_MODES = ("auto", "strict", "off")

# Public, keyless lists the discovery cycle reads. They are the sources of the pool, not secrets:
# no account, no token, one GET each per cycle. An operator can replace them wholesale.
DEFAULT_PROXY_LISTS = (
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt",
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000"
    "&country=us&ssl=yes&anonymity=elite",
    "https://www.proxy-list.download/api/v1/get?type=http&country=US",
    "https://proxylist.geonode.com/api/proxy-list?limit=100&page=1&sort_by=lastChecked"
    "&sort_type=desc&protocols=http&country=US",
    # Checked live from our exit before they joined the defaults: the first answered with a full
    # plain list, the other two with JSON rows carrying an exit country per proxy.
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://proxylist.geonode.com/api/proxy-list?limit=100&page=1&sort_by=lastChecked"
    "&sort_type=desc&protocols=http&country=CA",
    "https://proxylist.geonode.com/api/proxy-list?limit=100&page=1&sort_by=lastChecked"
    "&sort_type=desc&protocols=http&country=BR",
    "https://proxylist.geonode.com/api/proxy-list?limit=100&page=1&sort_by=lastChecked"
    "&sort_type=desc&protocols=http&country=IN",
)

# Addresses carry commas of their own (query strings), so the list is separated by semicolons.
PROXY_LIST_SEPARATOR = ";"

MIN_PROXY_DISCOVERY_MINUTES = 15

# The regions the primary media edge answered during the spike. Only a hint: the router learns the
# answering set per host from its own successes, and an operator can name a different set.
DEFAULT_PROXY_COUNTRY_HINTS = ("US", "CA", "BR", "IN")

# A neutral endpoint that answers with the caller's exit country (``loc=XX``). The service uses it to
# learn where a proxy sits, never to fetch anything about the viewer.
DEFAULT_PROXY_PROBE_URL = "https://www.cloudflare.com/cdn-cgi/trace"

# Public catalogues of free VPN endpoints, read by the discovery cycle exactly like the proxy lists
# above: public, keyless, one GET each per cycle, replaceable wholesale by an operator. What they
# return — the endpoints and the client profiles they publish for them — is runtime data with a
# provenance and a TTL, never configuration (§9.2b.4, §13.2b).
DEFAULT_VPN_CATALOGUES = (
    # Checked live from our exit before it joined the defaults (twice, a day apart: 95 rows, then
    # 96): every row carried a complete client profile that asks for no account, spread over eight
    # countries — which is what makes it a worldwide pool's source and not a regional one.
    "https://www.vpngate.net/api/iphone/",
)

MIN_VPN_DISCOVERY_MINUTES = 15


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


def _optional_text(env: Mapping[str, str], key: str) -> str | None:
    """An optional setting: an empty value means "not set", it is never an error."""
    raw = env.get(key, "").strip()
    return raw or None


def _public_url(raw: str, key: str) -> str | None:
    """Our own address as clients reach it when a reverse proxy hides the real one.

    Scheme plus host plus optional port, never a path: the web pages link with root-relative
    URLs, so a proxy that mounts the service under a prefix is out of scope and is refused here
    instead of producing addresses that half work.
    """
    raw = raw.strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ConfigError(f"{key} must look like https://krstream.example.org, got {raw!r}")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ConfigError(f"{key} is scheme and host only, got {raw!r}")
    return f"{parts.scheme}://{parts.netloc}"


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


def _https_urls(raw: str, key: str) -> tuple[str, ...]:
    """A list of https addresses. Anything else is refused: a plain-http list is a rewrite waiting
    to happen, and this service will not take its pool from one."""
    values = tuple(part.strip() for part in raw.split(PROXY_LIST_SEPARATOR) if part.strip())
    if not values:
        raise ConfigError(f"{key} names no list")
    for value in values:
        parts = urlsplit(value)
        if parts.scheme.lower() != "https" or not parts.netloc:
            raise ConfigError(f"{key} must name https addresses, got {value!r}")
    return values


def _country_codes(raw: str) -> tuple[str, ...]:
    codes = tuple(part.strip().upper() for part in raw.split(",") if part.strip())
    for code in codes:
        if len(code) != 2 or not code.isalpha():
            raise ConfigError(f"country hints are two-letter codes, got {code!r}")
    return codes


def _proxy_blacklist(raw: str, key: str = "KRSTREAM_PROXY_BLACKLIST") -> tuple[str, ...]:
    """Addresses the router must never use, written by an operator.

    Two shapes, both IPv4: ``ip:port`` drops one proxy, a bare ``ip`` drops every port on that
    host — one line instead of a range when a provider turns up with a hundred bad ports. Anything
    that is not an address is refused here, because a typo in a blacklist is silent and expensive.
    """
    values: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        host, _, port = value.partition(":")
        try:
            parsed = ipaddress.ip_address(host)
        except ValueError as error:
            raise ConfigError(f"{key} takes ip or ip:port entries, got {value!r}") from error
        if parsed.version != 4:
            raise ConfigError(f"{key} takes IPv4 addresses, got {value!r}")
        if port and not (port.isdigit() and 1 <= int(port) <= 65535):
            raise ConfigError(f"{key} takes a port between 1 and 65535, got {value!r}")
        if value not in values:
            values.append(value)
    return tuple(values)


def _trusted_proxies(raw: str, key: str = "KRSTREAM_TRUSTED_PROXIES") -> tuple[str, ...]:
    """The peers whose forwarded headers are believed, as addresses or CIDRs.

    Empty means "believe none": forwarded headers are then ignored and a request that carries them
    is treated as public, which is the fail-closed reading of §16.3. A typo fails the boot here
    instead of quietly widening the LAN rule on the first request.
    """
    values: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        try:
            ipaddress.ip_network(value, strict=False)
        except ValueError as error:
            raise ConfigError(f"{key} takes addresses or CIDRs, got {value!r}") from error
        if value not in values:
            values.append(value)
    return tuple(values)


def _router_mode(raw: str) -> str:
    value = raw.strip().lower()
    if value not in ROUTER_MODES:
        raise ConfigError(f"KRSTREAM_MEDIA_ROUTER must be one of {', '.join(ROUTER_MODES)}")
    return value


def _tls_verify_mode(raw: str) -> str:
    value = raw.strip().lower()
    if value not in TLS_VERIFY_MODES:
        raise ConfigError(f"KRSTREAM_MEDIA_TLS_VERIFY must be one of {', '.join(TLS_VERIFY_MODES)}")
    return value


def _switch(env: Mapping[str, str], key: str, default: bool) -> bool:
    """A yes/no setting: unset keeps the default, anything unclear is refused, never guessed."""
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{key} must be true or false, got {raw!r}")


@dataclass(frozen=True, slots=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8080
    # The administrator the service creates on its first boot. The operator names it in the
    # on-host environment; afterwards accounts are created and approved in the web interface, so
    # these two values are a bootstrap, never a running credential store.
    admin_username: str = "admin"
    admin_password: str = "admin"
    session_hours: int = 24 * 7
    registration_open: bool = True
    # The address clients type when a reverse proxy sits in front. Empty means "derive it from the
    # request", which is what a LAN, VPN or plain LAN:port user sees anyway; a proxy that rewrites
    # Host, or answers on a public name, names the answer here.
    public_url: str | None = None
    # Peers whose X-Forwarded-* / Forwarded headers are believed (§16.3). Empty means none: a
    # forwarded request then counts as public, so a proxy that was never named cannot widen the
    # LAN rule and cannot expose the web interface.
    trusted_proxies: tuple[str, ...] = ()
    db_path: str = "/data/krstream.sqlite3"
    # Where the host keeps its secrets, one file per credential. Nothing here is required: an
    # operator may hand the same values in the environment instead.
    secrets_dir: str | None = None
    log_level: str = "INFO"
    adapters: tuple[str, ...] = DEFAULT_ADAPTERS
    poll_interval_minutes: int = 12
    http_cache_seconds: int = 600
    resolve_cache_seconds: int = 120
    request_timeout_seconds: int = 20
    breaker_failures: int = 3
    breaker_reset_seconds: int = 60
    user_agent: str = DEFAULT_USER_AGENT
    source_host_ttl_minutes: int = 6 * 60
    media_proxy_url: str | None = None
    media_router: str = "auto"
    media_tls_verify: str = "auto"
    proxy_discovery_minutes: int = 60
    proxy_list_urls: tuple[str, ...] = DEFAULT_PROXY_LISTS
    proxy_pool_max: int = 240
    proxy_verify_batch: int = 120
    proxy_probe_url: str = DEFAULT_PROXY_PROBE_URL
    proxy_probe_timeout_seconds: int = 6
    # The ladder's own patience, separate from the discovery probe's: a free proxy that carries our
    # media takes eight to ten seconds to the first byte, and a click that treats that as a dead
    # route hands the player addresses nobody has checked (§9.2b.2, §18).
    proxy_attempt_timeout_seconds: int = 12
    proxy_attempts: int = 8
    proxy_parallel: int = 3
    proxy_route_deadline_seconds: int = 20
    proxy_ban_failures: int = 4
    proxy_ban_minutes: int = 180
    proxy_country_hints: tuple[str, ...] = DEFAULT_PROXY_COUNTRY_HINTS
    proxy_blacklist: tuple[str, ...] = ()
    proxy_blacklist_minutes: int = 24 * 60
    # How long a proof is trusted before the candidate has to prove itself again, for both pools: a
    # free address dies without ever failing for us, and a success nobody has seen since is exactly
    # the route a click waits on.
    proxy_reverify_hours: int = 6
    # The relay (§9.2b): a short-lived capability per method, and the caps that keep the box safe.
    relay_token_seconds: int = 30 * 60
    # An HLS player opens the variant and several segment fetches at once; a cap of two per client
    # refused the player's own parallel reads and the demuxer failed on a stream that was healthy.
    relay_max_streams: int = 6
    relay_max_client_streams: int = 4
    relay_max_host_streams: int = 4
    relay_timeout_seconds: int = 30
    # How many distinct routes one click may be handed before the ladder moves to rung (i) and the
    # trace (§9.2b.1). A host that refuses them all refuses the thirteenth just as fast, and an
    # endless rotation of fresh addresses is not an escalation. Zero means no limit.
    ladder_depth: int = 12
    # The in-container VPN rung (§9.2b.4). Profiles are the operator's own, from the on-host secret;
    # this process never learns an endpoint from configuration. Disabled means the rung is absent,
    # not that a tunnel is invented.
    vpn_enabled: bool = True
    vpn_dir: str | None = None
    vpn_interface: str = "krstream-vpn"
    vpn_mark: int = 0x6B72
    # The pool the rung dials from: endpoints discovered from the public catalogues above, ranked by
    # the same rule as the proxy pool (§9.2b.2) — proven for this host first, then a country the host
    # answers, then fastest and least loaded. The operator's own profiles stay first (§13). A tunnel
    # is one resource, so a cycle dials a few and does them one at a time, inside the poll budget.
    vpn_catalogue_urls: tuple[str, ...] = DEFAULT_VPN_CATALOGUES
    vpn_discovery_minutes: int = 60
    vpn_pool_max: int = 24
    vpn_verify_batch: int = 3
    vpn_catalogue_timeout_seconds: int = 45
    vpn_verify_timeout_seconds: int = 15

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        source = os.environ if env is None else env
        adapters = _adapter_names(_text(source, "KRSTREAM_ADAPTERS", ",".join(DEFAULT_ADAPTERS)))
        return cls(
            host=_text(source, "KRSTREAM_HOST", "0.0.0.0"),
            port=_integer(source, "KRSTREAM_PORT", 8080, minimum=1, maximum=65535),
            admin_username=_text(source, "KRSTREAM_ADMIN_USERNAME", "admin"),
            admin_password=_text(source, "KRSTREAM_ADMIN_PASSWORD", "admin"),
            session_hours=_integer(source, "KRSTREAM_SESSION_HOURS", 24 * 7, minimum=1),
            registration_open=_switch(source, "KRSTREAM_REGISTRATION_OPEN", True),
            public_url=_public_url(source.get("KRSTREAM_PUBLIC_URL", ""), "KRSTREAM_PUBLIC_URL"),
            trusted_proxies=_trusted_proxies(source.get("KRSTREAM_TRUSTED_PROXIES", "")),
            db_path=_text(source, "KRSTREAM_DB_PATH", "/data/krstream.sqlite3"),
            secrets_dir=_optional_text(source, "KRSTREAM_SECRETS_DIR") or None,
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
            # Nothing about a source's address is configured: the service discovers it on the web
            # (see krstream.discovery). Only how long the answer is trusted is a setting.
            source_host_ttl_minutes=_integer(
                source, "KRSTREAM_SOURCE_HOST_TTL_MINUTES", 6 * 60, minimum=15
            ),
            media_proxy_url=(
                _proxy_url(proxy, "KRSTREAM_MEDIA_PROXY_URL")
                if (proxy := _optional_text(source, "KRSTREAM_MEDIA_PROXY_URL"))
                else None
            ),
            media_router=_router_mode(_text(source, "KRSTREAM_MEDIA_ROUTER", "auto")),
            media_tls_verify=_tls_verify_mode(_text(source, "KRSTREAM_MEDIA_TLS_VERIFY", "auto")),
            proxy_discovery_minutes=_integer(
                source,
                "KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES",
                60,
                minimum=MIN_PROXY_DISCOVERY_MINUTES,
            ),
            proxy_list_urls=_https_urls(
                _text(
                    source,
                    "KRSTREAM_PROXY_LIST_URLS",
                    PROXY_LIST_SEPARATOR.join(DEFAULT_PROXY_LISTS),
                ),
                "KRSTREAM_PROXY_LIST_URLS",
            ),
            proxy_pool_max=_integer(source, "KRSTREAM_PROXY_POOL_MAX", 240, minimum=20),
            proxy_verify_batch=_integer(
                source, "KRSTREAM_PROXY_VERIFY_BATCH", 120, minimum=4, maximum=400
            ),
            proxy_probe_url=_text(source, "KRSTREAM_PROXY_PROBE_URL", DEFAULT_PROXY_PROBE_URL),
            proxy_probe_timeout_seconds=_integer(
                source, "KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS", 6, minimum=2, maximum=30
            ),
            proxy_attempt_timeout_seconds=_integer(
                source, "KRSTREAM_PROXY_ATTEMPT_TIMEOUT_SECONDS", 12, minimum=4, maximum=60
            ),
            proxy_attempts=_integer(source, "KRSTREAM_PROXY_ATTEMPTS", 8, minimum=1, maximum=20),
            proxy_parallel=_integer(source, "KRSTREAM_PROXY_PARALLEL", 3, minimum=1, maximum=8),
            proxy_route_deadline_seconds=_integer(
                source, "KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS", 20, minimum=5, maximum=90
            ),
            proxy_ban_failures=_integer(source, "KRSTREAM_PROXY_BAN_FAILURES", 4, minimum=2),
            proxy_ban_minutes=_integer(source, "KRSTREAM_PROXY_BAN_MINUTES", 180, minimum=5),
            proxy_country_hints=_country_codes(
                _text(
                    source,
                    "KRSTREAM_PROXY_COUNTRY_HINTS",
                    ",".join(DEFAULT_PROXY_COUNTRY_HINTS),
                )
            ),
            proxy_blacklist=_proxy_blacklist(_text(source, "KRSTREAM_PROXY_BLACKLIST", "")),
            proxy_blacklist_minutes=_integer(
                source, "KRSTREAM_PROXY_BLACKLIST_MINUTES", 24 * 60, minimum=30
            ),
            proxy_reverify_hours=_integer(
                source, "KRSTREAM_PROXY_REVERIFY_HOURS", 6, minimum=1, maximum=24 * 7
            ),
            relay_token_seconds=_integer(
                source, "KRSTREAM_RELAY_TOKEN_SECONDS", 30 * 60, minimum=60, maximum=6 * 60 * 60
            ),
            relay_max_streams=_integer(source, "KRSTREAM_RELAY_MAX_STREAMS", 6, minimum=1),
            relay_max_client_streams=_integer(
                source, "KRSTREAM_RELAY_MAX_CLIENT_STREAMS", 4, minimum=1
            ),
            relay_max_host_streams=_integer(
                source, "KRSTREAM_RELAY_MAX_HOST_STREAMS", 4, minimum=1
            ),
            relay_timeout_seconds=_integer(
                source, "KRSTREAM_RELAY_TIMEOUT_SECONDS", 30, minimum=5, maximum=120
            ),
            ladder_depth=_integer(source, "KRSTREAM_LADDER_DEPTH", 12, minimum=0, maximum=64),
            vpn_enabled=_switch(source, "KRSTREAM_VPN_ENABLED", True),
            vpn_dir=_optional_text(source, "KRSTREAM_VPN_DIR") or None,
            vpn_interface=_text(source, "KRSTREAM_VPN_INTERFACE", "krstream-vpn"),
            vpn_mark=int(_text(source, "KRSTREAM_VPN_MARK", "0x6B72"), 16),
            vpn_catalogue_urls=_https_urls(
                _text(
                    source,
                    "KRSTREAM_VPN_CATALOGUE_URLS",
                    PROXY_LIST_SEPARATOR.join(DEFAULT_VPN_CATALOGUES),
                ),
                "KRSTREAM_VPN_CATALOGUE_URLS",
            ),
            vpn_discovery_minutes=_integer(
                source,
                "KRSTREAM_VPN_DISCOVERY_MINUTES",
                60,
                minimum=MIN_VPN_DISCOVERY_MINUTES,
            ),
            vpn_pool_max=_integer(source, "KRSTREAM_VPN_POOL_MAX", 24, minimum=1, maximum=200),
            vpn_verify_batch=_integer(
                source, "KRSTREAM_VPN_VERIFY_BATCH", 3, minimum=1, maximum=12
            ),
            vpn_catalogue_timeout_seconds=_integer(
                source, "KRSTREAM_VPN_CATALOGUE_TIMEOUT_SECONDS", 45, minimum=5, maximum=120
            ),
            vpn_verify_timeout_seconds=_integer(
                source, "KRSTREAM_VPN_VERIFY_TIMEOUT_SECONDS", 15, minimum=3, maximum=60
            ),
        )
