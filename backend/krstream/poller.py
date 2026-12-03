"""The poll loop: fetch every category of an adapter, parse it, upsert, and leave a trail.

One job per adapter. A page that fails is reported per category instead of aborting the whole
adapter, because one removed category is not a dead source. Nothing is read from a committed file:
each poll re-reads the live page and the parser does the rest.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from krstream.adapters.base import AdapterError, SourceAdapter
from krstream.httpclient import HttpClient, redact
from krstream.models import ContentItem
from krstream.storage import Storage


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class PollResult:
    adapter: str
    ok: bool = False
    categories_ok: int = 0
    categories_failed: int = 0
    seen: int = 0
    new: int = 0
    updated: int = 0
    duration_ms: int = 0
    errors: list[str] = field(default_factory=list)


class Poller:
    def __init__(
        self,
        storage: Storage,
        adapters: Mapping[str, SourceAdapter],
        client: HttpClient,
        *,
        clock: Callable[[], datetime] = utcnow,
        timer: Callable[[], float] = time.monotonic,
        # One programme page per element that has none, newest first. The cap is what keeps the
        # extra reads inside the poll budget (§15.5); a browse grid that prints no synopsis fills
        # its catalogue over the first few cycles and then asks nothing on a normal poll.
        metadata_budget: int = 120,
    ) -> None:
        self.storage = storage
        self.adapters = adapters
        self.client = client
        self._clock = clock
        self._timer = timer
        self._metadata_budget = metadata_budget
        self._locks = {name: threading.Lock() for name in adapters}
        self.last_results: dict[str, PollResult] = {}

    def poll(self, name: str) -> PollResult:
        adapter = self.adapters[name]
        lock = self._locks.setdefault(name, threading.Lock())
        with lock:
            return self._poll(adapter)

    def poll_all(self) -> list[PollResult]:
        # A parked adapter is in the registry and may be built on purpose; it is not polled.
        return [self.poll(name) for name in self.adapters if self.adapters[name].enabled]

    # -- one adapter --------------------------------------------------------

    def _poll(self, adapter: SourceAdapter) -> PollResult:
        started = self._timer()
        result = PollResult(adapter=adapter.name)
        categories = self._categories(adapter, result)
        for category in categories:
            try:
                items = adapter.fetch_listing(category)
                summary = self.storage.upsert_items(items)
            except AdapterError as error:
                result.categories_failed += 1
                result.errors.append(f"{category.key}: {redact(str(error))}")
                continue
            except Exception as error:  # noqa: BLE001 - one bad page must not kill the loop
                result.categories_failed += 1
                result.errors.append(
                    f"{category.key}: {type(error).__name__}: {redact(str(error))}"
                )
                continue
            result.categories_ok += 1
            result.seen += summary.seen
            result.new += summary.new
            result.updated += summary.updated

        result.ok = result.categories_ok > 0
        self._backfill_descriptions(adapter, result)
        result.duration_ms = int((self._timer() - started) * 1000)
        # A lane that served at least one category is serving. A category that answered empty, or
        # with an error, stays in this poll's own result and in the log, but it does not turn the
        # whole service red: health speaks for the lane, not for every page it walked. A poll where
        # nothing at all was served is the failure that gets recorded.
        self.storage.record_poll(
            adapter.name,
            ok=result.ok,
            error="; ".join(result.errors) if result.errors and not result.ok else None,
            at=self._clock(),
        )
        self.storage.set_breaker(adapter.name, self.breaker_state(adapter))
        self.last_results[adapter.name] = result
        return result

    def _categories(self, adapter: SourceAdapter, result: PollResult):
        """The source's own category list, read live; the last stored one is the fallback.

        A source that will not answer its navigation page is reported, not silently shrunk: the
        poll keeps walking the list the previous poll stored so the catalogue stays served, and the
        error names the live read that failed. A list that was never stored and never answers leaves
        the adapter with nothing to walk, which the result reports as a failed poll.
        """
        try:
            entries = list(adapter.fetch_categories())
        except AdapterError as error:
            result.errors.append(f"categories: {redact(str(error))}")
            return self.storage.categories_for(adapter.name)
        except Exception as error:  # noqa: BLE001 - a broken front must not kill the loop
            result.errors.append(f"categories: {type(error).__name__}: {redact(str(error))}")
            return self.storage.categories_for(adapter.name)
        if entries:
            self.storage.replace_categories(adapter.name, entries, now=self._clock())
        return entries

    def _backfill_descriptions(self, adapter: SourceAdapter, result: PollResult) -> None:
        """Ask the source for the synopsis of a few elements that still have none (§9.2a).

        Bounded per cycle so the extra page reads stay inside the adapter's poll budget (§15.5).
        A source whose listing already carried the text, or that publishes none at all, keeps the
        interface's default and costs nothing. Every answer — including "this page has none" — is
        recorded with a timestamp, so a programme is not asked again on every poll.
        """
        describe = getattr(adapter, "describe", None)
        if describe is None or getattr(describe, "__func__", None) is SourceAdapter.describe:
            return
        try:
            pending = self.storage.series_missing_description(
                adapter.name, limit=self._metadata_budget
            )
        except Exception as error:  # noqa: BLE001 - metadata must not break a poll
            result.errors.append(f"metadata: {type(error).__name__}: {redact(str(error))}")
            return
        for row in pending:
            item = ContentItem(
                source=str(row["source"]),
                source_id=str(row["source_id"]),
                title=str(row["title"]),
                series_title=str(row["series_title"]),
                category=str(row["category"] or ""),
                page_path=str(row["page_path"] or ""),
                data_target=str(row["data_target"] or ""),
                episode_no=row["episode_no"] if isinstance(row["episode_no"], int) else None,
                episode_label=row["episode_label"]
                if isinstance(row["episode_label"], str)
                else None,
            )
            try:
                description = adapter.describe(item)
            except AdapterError as error:
                result.errors.append(f"metadata {row['series_key']}: {redact(str(error))}")
                continue
            except Exception as error:  # noqa: BLE001 - one page must not kill the loop
                result.errors.append(
                    f"metadata {row['series_key']}: {type(error).__name__}: {redact(str(error))}"
                )
                continue
            try:
                self.storage.set_series_description(
                    adapter.name,
                    str(row["series_key"]),
                    description,
                    now=self._clock(),
                )
            except Exception as error:  # noqa: BLE001
                result.errors.append(
                    f"metadata {row['series_key']}: {type(error).__name__}: {redact(str(error))}"
                )

    def breaker_state(self, adapter: SourceAdapter) -> str:
        try:
            host = urlsplit(adapter.base_url).netloc
        except AdapterError:
            # No address means no host whose circuit could be open; the reason is the adapter's own
            # last_error. Reporting it here as a breaker state would invent a second, poorer answer.
            return "closed"
        for entry in self.client.breaker_snapshot():
            if entry["host"] == host:
                return str(entry["state"])
        return "closed"
