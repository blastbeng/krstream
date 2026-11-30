"""Container entry point: validate the environment, migrate, schedule polls, serve /v1.

Two extra modes exist for operators and for verification: ``--migrate-only`` (what ``deploy.sh``
runs before bringing the stack up) and ``--poll-once`` (one synchronous poll, for a smoke test).
Both are idempotent.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler

from krstream import __version__, db
from krstream.adapters import AdapterError, build_adapters
from krstream.api import create_app
from krstream.config import ConfigError, Settings
from krstream.httpclient import HttpClient, make_fetcher, redact
from krstream.poller import Poller, PollResult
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


def build_runtime(settings: Settings) -> tuple[Storage, HttpClient, dict, Poller]:
    storage = Storage(settings.db_path)
    client = HttpClient(
        user_agent=settings.user_agent,
        timeout_seconds=settings.request_timeout_seconds,
        cache_seconds=settings.http_cache_seconds,
        breaker_failures=settings.breaker_failures,
        breaker_reset_seconds=settings.breaker_reset_seconds,
    )
    adapters = build_adapters(
        settings.base_urls,
        make_fetcher(client),
        enabled=settings.adapters,
    )
    for name in adapters:
        # A parked adapter is registered disabled: the registry's flag is the truth, so a lane that
        # was named on purpose still reports itself as not running in /v1/health.
        storage.ensure_adapter(name, enabled=adapters[name].enabled)
    poller = Poller(storage, adapters, client)
    return storage, client, adapters, poller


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

    storage, client, adapters, poller = build_runtime(settings)
    try:
        if args.poll_once:
            return _report(poller.poll_all())

        scheduler = BackgroundScheduler(timezone="UTC")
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
        app = create_app(settings, storage, adapters, client, poller)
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
