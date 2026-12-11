"""Container entry point: validate the environment, migrate, schedule polls, serve /v1.

Two extra modes exist for operators and for verification: ``--migrate-only`` (what ``deploy.sh``
runs before bringing the stack up) and ``--poll-once`` (one synchronous poll, for a smoke test).
Both are idempotent.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler

from krstream import __version__, db
from krstream.adapters import ADAPTERS, AdapterError, SourceAdapter, build_adapters
from krstream.api import create_app
from krstream.config import ConfigError, Settings
from krstream.credentials import CredentialProvider
from krstream.discovery import HostResolver
from krstream.httpclient import (
    HONEST_HEADERS,
    HttpClient,
    make_fetcher,
    make_url_fetcher,
    redact,
)
from krstream.mediaproxy import _default_transport
from krstream.poller import Poller, PollResult
from krstream.proxypool import ProxyPool
from krstream.proxyrouter import ProxyRouter
from krstream.proxysources import ProxyDiscovery
from krstream.relay import RelayEngine
from krstream.storage import Storage
from krstream.vpn import TunnelProfile, VpnEgress, marked_opener
from krstream.vpnsources import VpnDiscovery, VpnPool

LOGGER = logging.getLogger("krstream")
_URL = re.compile(r"(?:https?://|//)\S+")


class RedactUrls(logging.Filter):
    """Logs are stdout and operators paste them into issues: keep URLs out."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never break logging
            return True
        cleaned = _URL.sub("<url>", message)
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        return True


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(RedactUrls())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


@dataclass(frozen=True, slots=True)
class Runtime:
    """Everything one process needs, built once at boot and handed to the API."""

    storage: Storage
    client: HttpClient
    adapters: dict[str, SourceAdapter]
    poller: Poller
    hosts: HostResolver
    credentials: CredentialProvider


def build_runtime(settings: Settings) -> Runtime:
    storage = Storage(settings.db_path)
    client = HttpClient(
        user_agent=settings.user_agent,
        timeout_seconds=settings.request_timeout_seconds,
        cache_seconds=settings.http_cache_seconds,
        breaker_failures=settings.breaker_failures,
        breaker_reset_seconds=settings.breaker_reset_seconds,
    )
    # No source's address is configured: the resolver asks a public search for the source's own
    # name and proves the host against the platform's marker. Search pages are read uncached, so a
    # rotation is picked up on the next cycle; a failed fetch forgets the front and forces a fresh
    # discovery (see SourceAdapter.get).
    hosts = HostResolver(
        fetch=make_fetcher(client),
        fetch_final=make_url_fetcher(client),
        search_fetch=lambda url: client.get(url, cache_seconds=0),
        store=storage,
        ttl_minutes=settings.source_host_ttl_minutes,
        log=LOGGER.info,
    )
    # Client credentials a lane needs are never in the repository: the host names them, the
    # provider proves them with a real request, and the SQLite file remembers only what was proved.
    credentials = CredentialProvider(
        storage,
        env=os.environ,
        secrets_dir=settings.secrets_dir,
    )
    adapters = build_adapters(
        settings.adapters,
        # Every adapter page is also a report on where the source lives: a front that forwards
        # its own paths to another host (a family that moved) teaches the finder, and the asked
        # path is read on the host that answered instead of handing back a landing page.
        make_fetcher(client, on_moved=hosts.observe_redirect),
        hosts,
        credentials=credentials,
        probe=_media_answers,
    )
    for name, factory in ADAPTERS.items():
        # A parked adapter is registered disabled: the registry's flag is the truth, so a lane that
        # was named on purpose still reports itself as not running in /v1/health. Shipped adapters
        # are stamped too, so a row left over from a run where the lane ran cannot read as enabled.
        adapter = adapters.get(name) or factory
        storage.ensure_adapter(name, enabled=adapter.enabled)
    poller = Poller(storage, adapters, client)
    return Runtime(storage, client, adapters, poller, hosts, credentials)


def _media_answers(url: str, headers: Mapping[str, str], timeout: int) -> bool:
    """Does the media address a source just named answer at all, asked directly and briefly?

    A source that hands its media out from a pool of equivalent edges can name one that is down for
    this network; the adapter asks the source again instead of declaring the item unplayable. This is
    the small, budgeted probe the contract allows: no media is relayed, nothing is cached.
    """
    try:
        status, read = _media_probe_via("", url, headers, timeout)
    except Exception:  # noqa: BLE001 - a probe that cannot run proves nothing
        return False
    return status < 400 and read > 0


def _probe_via(proxy_url: str, url: str, timeout: int) -> tuple[int, str]:
    """One request through one proxy, for the discovery cycle's checks. Raises on a dead proxy."""
    transport = _default_transport(proxy_url)
    response = transport(url, dict(HONEST_HEADERS), timeout)
    try:
        return response.status, response.read(4096).decode("utf-8", "replace")
    finally:
        response.close()


def _media_probe_via(proxy_url: str, url: str, headers: Mapping[str, str], timeout: int):
    """Our content through one proxy, along the hops a player asks for: status, bytes read.

    One range request is what a dead proxy and a working one both answer; the difference shows on
    the second and third request, when a playlist has to be followed to a variant and a segment. The
    proof walks those hops through the same route, so a proxy that accepts one connection and drops
    the next is never recorded as working for that host.
    """
    from urllib.parse import urljoin

    from krstream.proxysources import MEDIA_PROOF_BYTES, MEDIA_PROOF_RANGE

    transport = _default_transport(proxy_url)

    def fetch(target: str) -> tuple[int, bytes]:
        request_headers = dict(HONEST_HEADERS, **dict(headers))
        request_headers["Range"] = MEDIA_PROOF_RANGE
        response = transport(target, request_headers, timeout)
        try:
            if response.status >= 400:
                return response.status, b""
            return response.status, response.read(MEDIA_PROOF_BYTES)
        finally:
            response.close()

    status, body = fetch(url)
    if status >= 400 or not body:
        return status, 0
    read = len(body)
    current = url
    for _hop in range(2):
        if not body.startswith(b"#EXTM3U"):
            break
        target = ""
        for line in body.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                target = urljoin(current, line)
                break
        if not target:
            break
        status, body = fetch(target)
        if status >= 400 or not body:
            return status, 0
        read += len(body)
        current = target
    return status, read


def _stream_samples(
    adapters: Mapping[str, SourceAdapter], storage: Storage
) -> Callable[[], list[tuple[str, str, Mapping[str, str]]]]:
    """A callable that names one live media address per enabled source, cached for a few minutes.

    This is what the pool proves a candidate against, so it is asked of the sources themselves: the
    newest row, resolved at proof time, exactly as a click would. A source that cannot answer this
    cycle is left out instead of failing the cycle, and the cache keeps a discovery run from paying
    one resolve per candidate.
    """
    from urllib.parse import urlsplit

    from krstream.api import _content_item

    cache: dict[str, object] = {"at": 0.0, "samples": []}
    ttl_seconds = 600

    def samples() -> list[tuple[str, str, Mapping[str, str]]]:
        now = time.monotonic()
        if now - float(cache["at"]) < ttl_seconds:
            return list(cache["samples"])  # type: ignore[arg-type]
        found: list[tuple[str, str, Mapping[str, str]]] = []
        for name in sorted(adapters):
            adapter = adapters[name]
            if not adapter.enabled:
                continue
            row = storage.newest_item(name)
            if row is None:
                continue
            try:
                stream = adapter.resolve(_content_item(row))
            except Exception as error:  # noqa: BLE001 - a lane that cannot resolve is skipped
                LOGGER.info(
                    "media proof: %s did not resolve a sample (%s)", name, type(error).__name__
                )
                continue
            if not stream.is_direct:
                # An address the source already answered with somebody else's route cannot prove
                # which exit carried it, so it says nothing about a candidate.
                continue
            found.append((urlsplit(stream.url).netloc, stream.url, dict(stream.headers)))
        cache["at"], cache["samples"] = now, found
        return list(found)

    return samples


def build_media_router(
    settings: Settings,
    storage: Storage,
    client: HttpClient,
    adapters: Mapping[str, SourceAdapter] | None = None,
) -> tuple[ProxyRouter | None, ProxyDiscovery | None]:
    """The route ladder the clients are handed, and the pool that feeds it.

    The router exists unless it is switched off: which lane needs a proxy is decided by probes, not
    by configuration, so there is no per-source switch to name here. The static proxy, when set, is
    simply the first proxy in the ladder.
    """
    pool: ProxyPool | None = None
    router: ProxyRouter | None = None
    discovery: ProxyDiscovery | None = None
    if settings.media_router == "auto":
        pool = ProxyPool(
            limit=settings.proxy_pool_max,
            ban_failures=settings.proxy_ban_failures,
            ban_minutes=settings.proxy_ban_minutes,
            country_hints=settings.proxy_country_hints,
            blacklist=settings.proxy_blacklist,
            blacklist_minutes=settings.proxy_blacklist_minutes,
            reverify_hours=settings.proxy_reverify_hours,
            store=storage,
        )
        loaded = pool.load()
        discovery = ProxyDiscovery(
            pool,
            lists=settings.proxy_list_urls,
            probe_url=settings.proxy_probe_url,
            probe_timeout_seconds=settings.proxy_probe_timeout_seconds,
            verify_batch=settings.proxy_verify_batch,
            fetch=lambda url: client.get(url, cache_seconds=0),
            probe=_probe_via,
            store=storage,
            targets=_stream_samples(adapters, storage) if adapters else None,
            media_probe=_media_probe_via,
        )
        router = ProxyRouter(
            pool,
            static_proxy=settings.media_proxy_url,
            attempts=settings.proxy_attempts,
            parallel=settings.proxy_parallel,
            direct_timeout_seconds=settings.request_timeout_seconds,
            attempt_timeout_seconds=settings.proxy_attempt_timeout_seconds,
            deadline_seconds=settings.proxy_route_deadline_seconds,
            tls_verify=settings.media_tls_verify,
            fresh=discovery.fresh_candidates,
        )
        LOGGER.info("media router: %s proxy(ies) remembered", loaded)
    return router, discovery


def build_vpn_pool(settings: Settings, storage: Storage) -> VpnPool:
    """The pool of discovered endpoints — one pool, read from the runtime database.

    It is built once and handed to both the egress and the discovery cycle: a pool the cycle filled
    and the egress could not see until the next boot would be two memories of one thing, and the
    ladder would dial the older one.
    """
    pool = VpnPool(
        limit=settings.vpn_pool_max,
        country_hints=settings.proxy_country_hints,
        reverify_hours=settings.proxy_reverify_hours,
        store=storage,
    )
    LOGGER.info("vpn pool: %s endpoint(s) remembered", pool.load())
    return pool


def build_vpn(settings: Settings, pool: VpnPool | None = None) -> VpnEgress:
    """The in-container VPN rung: the operator's profiles first, then the pool the service filled.

    Nothing about an endpoint is configuration. Without a profile and without a pool the rung reports
    degraded and the ladder simply has one fewer way (§9.2b.4, §13); a pool read from the runtime
    database means a fresh boot dials what the last cycle proved, not what somebody typed.
    """
    directory = settings.vpn_dir
    if directory is None and settings.secrets_dir:
        directory = os.path.join(settings.secrets_dir, "vpn")
    return VpnEgress(
        directory,
        enabled=settings.vpn_enabled,
        interface=settings.vpn_interface,
        mark=settings.vpn_mark,
        pool=pool,
    )


def _marked_media_probe(mark: int, verify_tls: bool = True):
    """Our content through the tunnel, along the hop a player asks for: status, bytes read.

    The same small range request the proxy cycle uses, so both pools are judged by one yardstick
    (§9.2b.3), and it goes out over the marked sockets only: the tunnel belongs to this container and
    carries the proof and nothing else (§9.2b.4).
    """
    import urllib.request

    from krstream.proxysources import MEDIA_PROOF_BYTES, MEDIA_PROOF_RANGE

    opener = marked_opener(mark, verify_tls=verify_tls)

    def probe(
        _profile: object, url: str, headers: Mapping[str, str], timeout: int
    ) -> tuple[int, int]:
        request_headers = dict(HONEST_HEADERS, **dict(headers))
        request_headers["Range"] = MEDIA_PROOF_RANGE
        response = opener.open(
            urllib.request.Request(url, headers=request_headers), timeout=timeout
        )
        try:
            if response.status >= 400:
                return response.status, 0
            return response.status, len(response.read(MEDIA_PROOF_BYTES))
        finally:
            response.close()

    return probe


def build_vpn_discovery(
    settings: Settings,
    vpn: VpnEgress,
    pool: VpnPool,
    storage: Storage,
    adapters: Mapping[str, SourceAdapter] | None = None,
    relay: RelayEngine | None = None,
) -> VpnDiscovery | None:
    """The cycle that fills the VPN pool, when there is a pool for it to fill.

    The catalogue is one GET per cycle and it is slow on purpose, so the read gets its own timeout;
    the dial is serial and small, because a tunnel is one resource and the whole loop lives inside the
    poll budget (§15.5). With the relay in hand the cycle also knows whether a click is using the
    tunnel: a probe never tears one down from under a player (§9.2b.6).
    """
    if not settings.vpn_enabled or not settings.vpn_catalogue_urls:
        return None
    # The catalogue is one GET per cycle and it takes its time, so the read gets its own client with
    # a timeout that fits it; the dials are serial and few, because a tunnel is one resource.
    catalogues = HttpClient(
        user_agent=settings.user_agent,
        timeout_seconds=settings.vpn_catalogue_timeout_seconds,
    )
    return VpnDiscovery(
        pool,
        catalogues=settings.vpn_catalogue_urls,
        fetch=lambda url: catalogues.get(url, cache_seconds=0),
        start=lambda profile: vpn.dial(
            TunnelProfile(name=profile.address, kind=profile.kind, text=profile.config)
        ),
        settle=vpn.settle,
        probe=_marked_media_probe(settings.vpn_mark, verify_tls=settings.media_tls_verify != "off"),
        verify_batch=settings.vpn_verify_batch,
        verify_timeout_seconds=settings.vpn_verify_timeout_seconds,
        targets=_stream_samples(adapters, storage) if adapters else None,
        # A relayed stream holds a slot while its body is arriving; a slot in use means a tunnel may
        # be carrying it, and a probe waits rather than pulling the egress out from under the player.
        busy=(lambda: relay.stats()["streams"]["active"] > 0) if relay is not None else None,
    )


def build_relay(
    settings: Settings,
    vpn: VpnEgress | None = None,
    router: ProxyRouter | None = None,
) -> RelayEngine:
    """The relay the ladder's non-direct rungs run on. Always present: it carries no media by
    itself, it only makes a route when a client asks for one with a capability.

    It shares the router with the click: a route that dies between two segments of one playback
    is replaced without handing the player an error, because the ladder keeps escalating inside
    the stream too (§9.2b.1).
    """
    reroute = None
    outcome = None
    if router is not None:

        def reroute(host: str, current: str | None) -> list[str]:
            return [route.proxy for route in router.plan(host) if route.address]

        def outcome(host: str, address: str | None, ok: bool) -> None:
            if address is None:
                if not ok:
                    router.note_direct_refusal(host)
                return
            router.note_outcome(host, address, ok=ok)

    return RelayEngine(
        token_seconds=settings.relay_token_seconds,
        max_streams=settings.relay_max_streams,
        max_client_streams=settings.relay_max_client_streams,
        max_host_streams=settings.relay_max_host_streams,
        timeout_seconds=settings.relay_timeout_seconds,
        vpn=vpn,
        reroute=reroute,
        outcome=outcome,
    )


def _report(results: list[PollResult]) -> int:
    for result in results:
        payload = {
            "adapter": result.adapter,
            "ok": result.ok,
            "categories_ok": result.categories_ok,
            "categories_failed": result.categories_failed,
            "seen": result.seen,
            "new": result.new,
            "updated": result.updated,
            "duration_ms": result.duration_ms,
            "errors": result.errors,
        }
        print(json.dumps(payload, ensure_ascii=False))
    return 0 if all(result.ok for result in results) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="krstream", description=__doc__)
    parser.add_argument(
        "--migrate-only",
        action="store_true",
        help="apply pending migrations and exit",
    )
    parser.add_argument(
        "--poll-once",
        action="store_true",
        help="poll every enabled adapter once, print a JSON line per adapter and exit",
    )
    parser.add_argument(
        "--discover-once",
        action="store_true",
        help="run one proxy discovery cycle, print what it did and exit",
    )
    parser.add_argument(
        "--vpn-discover-once",
        action="store_true",
        help="run one VPN discovery cycle, print what it did and exit",
    )
    parser.add_argument("--version", action="version", version=f"krstream {__version__}")
    args = parser.parse_args(argv)

    try:
        settings = Settings.from_env()
    except ConfigError as error:
        print(f"krstream: configuration error: {error}", file=sys.stderr)
        return 2
    configure_logging(settings.log_level)

    if args.migrate_only:
        path = Path(settings.db_path)
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        connection = db.connect(path)
        applied = db.migrate(connection)
        connection.close()
        print(f"migrations applied: {applied or 'none (already up to date)'}")
        return 0

    runtime = build_runtime(settings)
    storage, client, adapters, poller = (
        runtime.storage,
        runtime.client,
        runtime.adapters,
        runtime.poller,
    )
    router, discovery = build_media_router(settings, storage, client, runtime.adapters)
    vpn_pool = build_vpn_pool(settings, storage)
    vpn = build_vpn(settings, vpn_pool)
    relay = build_relay(settings, vpn, router)
    vpn_discovery = build_vpn_discovery(settings, vpn, vpn_pool, storage, runtime.adapters, relay)
    try:
        if args.poll_once:
            return _report(poller.poll_all())
        if args.discover_once:
            if discovery is None:
                print("proxy discovery is not configured for this environment")
                return 0
            print(json.dumps(discovery.run(), ensure_ascii=False))
            return 0
        if args.vpn_discover_once:
            if vpn_discovery is None:
                print("vpn discovery is not configured for this environment")
                return 0
            print(json.dumps(vpn_discovery.run(), ensure_ascii=False))
            return 0

        scheduler = BackgroundScheduler(timezone="UTC")
        if discovery is not None:
            scheduler.add_job(
                discovery.run,
                "interval",
                minutes=settings.proxy_discovery_minutes,
                jitter=120,
                next_run_time=datetime.now(UTC) + timedelta(seconds=45),
                id="proxy-discovery",
                max_instances=1,
                coalesce=True,
                misfire_grace_time=600,
            )
        if vpn_discovery is not None:
            # One endpoint at a time, inside the same budget as the polls (§15.5), and staggered from
            # the proxy cycle so the two discovery jobs never ask the network in the same minute.
            scheduler.add_job(
                vpn_discovery.run,
                "interval",
                minutes=settings.vpn_discovery_minutes,
                jitter=120,
                next_run_time=datetime.now(UTC) + timedelta(seconds=105),
                id="vpn-discovery",
                max_instances=1,
                coalesce=True,
                misfire_grace_time=600,
            )
        for name in sorted(adapters):
            if not adapters[name].enabled:
                continue  # a parked lane is registered, it is not scheduled
            scheduler.add_job(
                poller.poll,
                "interval",
                args=(name,),
                minutes=settings.poll_interval_minutes,
                jitter=60,
                next_run_time=datetime.now(UTC),
                id=f"poll:{name}",
                max_instances=1,
                coalesce=True,
                misfire_grace_time=120,
            )
        scheduler.start()
        LOGGER.info(
            "krstream %s: %s adapter(s) on a %s min cadence",
            __version__,
            ", ".join(sorted(adapters)),
            settings.poll_interval_minutes,
        )
        app = create_app(
            settings,
            storage,
            adapters,
            client,
            poller,
            router,
            relay,
            vpn,
            hosts=runtime.hosts,
            credentials=runtime.credentials,
        )
        try:
            uvicorn.run(
                app,
                host=settings.host,
                port=settings.port,
                log_config=None,
                access_log=False,
            )
        finally:
            scheduler.shutdown(wait=False)
            # The host must be exactly as before this process started (§9.2b.4, §21.30).
            vpn.stop()
            storage.close()
    except AdapterError as error:
        print(f"krstream: adapter error: {redact(str(error))}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
