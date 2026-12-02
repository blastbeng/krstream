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
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler

from krstream import __version__, db
from krstream.adapters import AdapterError, SourceAdapter, build_adapters
from krstream.api import create_app
from krstream.config import ConfigError, Settings
from krstream.credentials import CredentialProvider
from krstream.discovery import HostResolver
from krstream.httpclient import HONEST_HEADERS, HttpClient, make_fetcher, redact
from krstream.mediaproxy import _default_transport
from krstream.poller import Poller, PollResult
from krstream.proxypool import ProxyPool
from krstream.proxyrouter import ProxyRouter
from krstream.proxysources import ProxyDiscovery
from krstream.storage import Storage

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
        settings.adapters, make_fetcher(client), hosts, credentials=credentials
    )
    for name in adapters:
        # A parked adapter is registered disabled: the registry's flag is the truth, so a lane that
        # was named on purpose still reports itself as not running in /v1/health.
        storage.ensure_adapter(name, enabled=adapters[name].enabled)
    poller = Poller(storage, adapters, client)
    return Runtime(storage, client, adapters, poller, hosts, credentials)


def _probe_via(proxy_url: str, url: str, timeout: int) -> tuple[int, str]:
    """One request through one proxy, for the discovery cycle's checks. Raises on a dead proxy."""
    transport = _default_transport(proxy_url)
    response = transport(url, dict(HONEST_HEADERS), timeout)
    try:
        return response.status, response.read(4096).decode("utf-8", "replace")
    finally:
        response.close()


def build_media_router(
    settings: Settings, storage: Storage, client: HttpClient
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
            store=storage,
        )
        loaded = pool.load()
        router = ProxyRouter(
            pool,
            static_proxy=settings.media_proxy_url,
            attempts=settings.proxy_attempts,
            parallel=settings.proxy_parallel,
            direct_timeout_seconds=settings.request_timeout_seconds,
            attempt_timeout_seconds=settings.proxy_probe_timeout_seconds,
            deadline_seconds=settings.proxy_route_deadline_seconds,
            tls_verify=settings.media_tls_verify,
        )
        discovery = ProxyDiscovery(
            pool,
            lists=settings.proxy_list_urls,
            probe_url=settings.proxy_probe_url,
            probe_timeout_seconds=settings.proxy_probe_timeout_seconds,
            verify_batch=settings.proxy_verify_batch,
            fetch=lambda url: client.get(url, cache_seconds=0),
            probe=_probe_via,
            store=storage,
        )
        LOGGER.info("media router: %s proxy(ies) remembered", loaded)
    return router, discovery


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
    router, discovery = build_media_router(settings, storage, client)
    try:
        if args.poll_once:
            return _report(poller.poll_all())
        if args.discover_once:
            if discovery is None:
                print("proxy discovery is not configured for this environment")
                return 0
            print(json.dumps(discovery.run(), ensure_ascii=False))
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
            storage.close()
    except AdapterError as error:
        print(f"krstream: adapter error: {redact(str(error))}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
