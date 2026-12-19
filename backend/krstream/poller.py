"""The poll loop: fetch every category of an adapter, parse it, upsert, and leave a trail.

One job per adapter. A page that fails is reported per category instead of aborting the whole
adapter, because one removed category is not a dead source. Nothing is read from a committed file:
each poll re-reads the live page and the parser does the rest.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from krstream.adapters.base import AdapterError, SourceAdapter, SourceGone
from krstream.db import iso, parse_iso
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
        # Once a grid has been walked to its end, its deeper pages are left alone for this long:
        # page one is read on every poll anyway, and re-reading an entire archive each cycle would
        # spend the poll budget without learning anything new.
        sweep_interval: float = 6 * 3600.0,
    ) -> None:
        self.storage = storage
        self.adapters = adapters
        self.client = client
        self._clock = clock
        self._timer = timer
        self._metadata_budget = metadata_budget
        self._sweep_interval = sweep_interval
        self._locks = {name: threading.Lock() for name in adapters}
        self.last_results: dict[str, PollResult] = {}
        # Where the walk of a paginated grid stopped, per (adapter, category): the next page to
        # read, the last page the source actually has once measured, and the rank offset that keeps
        # "popular" meaningful across pages. A restart simply begins the walk again: every page is
        # upserted by its own id, so re-reading one changes nothing but last_seen_at.
        self._cursor: dict[tuple[str, str], int] = {}
        self._last_page: dict[tuple[str, str], int] = {}
        self._rank_offset: dict[tuple[str, str], int] = {}
        self._page_failures: dict[tuple[str, str], int] = {}
        self._first_card: dict[tuple[str, str], str] = {}
        self._turn: dict[str, int] = {}
        # When a measured grid may be swept from page two again (monotonic seconds).
        self._sweep_at: dict[tuple[str, str], float] = {}
        # Adapters whose stored walk positions this process has already read from the file.
        # The positions are runtime data beside the catalogue, so a deploy resumes the archive
        # instead of walking page two of every lane again.
        self._hydrated: set[str] = set()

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
        self._hydrate(adapter.name)
        result = PollResult(adapter=adapter.name)
        # One instant for the whole walk: every page of this poll stamps its rows with it, so when
        # two rows share a date the source's own order (page one first) is the tie-break, not the
        # few seconds that separate two HTTP answers.
        moment = self._clock()
        categories = self._categories(adapter, result)
        universal_lane = getattr(adapter, "universal_category", "")
        pages_per_poll = int(getattr(adapter, "pages_per_poll", 0) or 0)
        served = []
        empty = 0
        for category in categories:
            universal = bool(universal_lane) and category.key == universal_lane
            try:
                items = adapter.fetch_listing(category)
                summary = self.storage.upsert_items(items, now=moment, universal=universal)
            except SourceGone as error:
                # The page answered but carried no cards. On its own that is an empty section, not
                # a moved front, so it is only counted: a poll where every lane came back this way
                # is what retires the address (see below).
                empty += 1
                result.categories_failed += 1
                result.errors.append(f"{category.key}: {redact(str(error))}")
                continue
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
            served.append(category)
            key = (adapter.name, category.key)
            # Page two's rank follows page one's cards, so "popular" keeps meaning "the source
            # lists it higher" across the whole lane instead of restarting on every page.
            self._rank_offset[key] = len(items)
            if items:
                self._first_card[key] = items[0].source_id

        if categories and not served and empty == len(categories):
            # Every lane answered and every lane was empty: that is a front serving a shell, not a
            # source with nothing to publish. Retire it so the next request discovers where the
            # catalogue went — one retirement per poll, never one per empty section.
            adapter.forget_host(f"all {len(categories)} lanes answered without cards")
            result.errors.append("every lane answered without cards; the front will be re-proved")

        if getattr(adapter, "paginates", False) and pages_per_poll > 0:
            self._walk_pages(adapter, served, pages_per_poll, moment, result)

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

    def _walk_pages(
        self,
        adapter: SourceAdapter,
        categories,
        budget: int,
        moment: datetime,
        result: PollResult,
    ) -> None:
        """Read the deeper pages of each paginated grid, a bounded number per poll (§15.5).

        Page one is already read and upserted by the normal walk; here the poll continues from the
        page it stopped at last time until the adapter's page budget is spent. A grid ends at a
        page that carries no cards, or at one the source clamps to its last page (the same first
        card as the page before): the lane is then measured, and later polls keep its archive
        fresh by sweeping from page two again. A lane whose deeper page fails twice is taken as
        ended at the page before it, so a source that answers 404 past its last page is probed
        once more, not forever. A failure on a deeper page never counts against the lane: page one
        already proved it serves.

        Lanes are drained in turn rather than one page each per round. With the budget sprinkled
        across every lane, a source whose archive is hundreds of pages deep advanced less than one
        page per poll, so its deeper catalogue was never reached at all; a lane now keeps the
        budget until its share ends, and the starting lane rotates so no lane starves.
        """
        remaining = budget
        start = self._turn.get(adapter.name, 0) % max(1, len(categories))
        ordered = list(categories[start:]) + list(categories[:start])
        walked = 0
        # Lanes whose archive was completed during this poll; they wait for the next sweep.
        swept: set[tuple[str, str]] = set()
        for category in ordered:
            if remaining <= 0:
                break
            remaining, pages = self._walk_lane(adapter, category, remaining, moment, result, swept)
            walked += pages
        if categories:
            self._turn[adapter.name] = (start + walked) % len(categories)
        self._persist_walk(adapter, result)

    def _walk_lane(
        self,
        adapter: SourceAdapter,
        category,
        remaining: int,
        moment: datetime,
        result: PollResult,
        swept: set[tuple[str, str]],
    ) -> tuple[int, int]:
        """One lane's deeper pages, until its own end or the poll's page budget runs out."""
        walked = 0
        while remaining > 0:
            key = (adapter.name, category.key)
            last = self._last_page.get(key)
            page = self._cursor.get(key, 2)
            if last is not None and page > last:
                # The archive was walked to its end (the cursor sits past the measured last page).
                if last < 2 or key in swept:
                    # A one-page lane has nothing deeper, and a sweep just finished.
                    break
                if self._timer() < self._sweep_at.get(key, 0.0):
                    # Measured recently: page one is already refreshed, the archive is left alone
                    # until the sweep comes due. Without this a lane that ends on an empty page
                    # would be walked again from page two on the very next poll.
                    break
                # The sweep is due: walk the archive again from page two.
                page = 2
                self._cursor[key] = page
            remaining -= 1
            walked += 1
            try:
                body = adapter.get(adapter.page_path(category, page))
                items = adapter.parse_listing(body, category.key, now=moment)
            except SourceGone:
                self._finish_lane(key, page - 1)
                self._first_card.pop(key, None)
                break
            except AdapterError as error:
                failures = self._page_failures.get(key, 0) + 1
                self._page_failures[key] = failures
                if failures >= 2:
                    self._finish_lane(key, page - 1)
                    break
                # Asked once more inside this poll: a section that answers 404 past its last page
                # is measured here instead of costing a whole cycle.
                result.errors.append(
                    f"{category.key} page {page}: {type(error).__name__}: {redact(str(error))}"
                )
                continue
            self._page_failures[key] = 0
            if not items:
                self._finish_lane(key, page - 1)
                break
            first = items[0].source_id
            if self._first_card.get(key) == first:
                # The source answered a request past its last page by repeating that page:
                # the grid ends here.
                self._finish_lane(key, page - 1)
                self._first_card[key] = first
                break
            offset = self._rank_offset.get(key, 0)
            if offset:
                items = [
                    replace(item, rank=(item.rank or 0) + offset) if item.rank is not None else item
                    for item in items
                ]
            universal_lane = getattr(adapter, "universal_category", "")
            universal = bool(universal_lane) and category.key == universal_lane
            summary = self.storage.upsert_items(items, now=moment, universal=universal)
            result.seen += summary.seen
            result.new += summary.new
            result.updated += summary.updated
            self._rank_offset[key] = offset + len(items)
            self._first_card[key] = first
            self._cursor[key] = page + 1
            if last is not None and page >= last:
                # This page was the measured end, so the sweep is complete.
                self._sweep_at[key] = self._timer() + self._sweep_interval
                swept.add(key)
                break
        return remaining, walked

    def _finish_lane(self, key: tuple[str, str], last: int) -> None:
        """Record that a grid ends at ``last``: later polls sweep it from page two."""
        self._last_page[key] = max(1, last)
        # Past the measured end, so the next poll sees a finished archive instead of resuming a
        # walk it already completed.
        self._cursor[key] = max(2, last + 1)
        self._page_failures[key] = 0
        # The archive was just walked; leave it alone until the interval has passed.
        self._sweep_at[key] = self._timer() + self._sweep_interval

    def _persist_walk(self, adapter: SourceAdapter, result: PollResult) -> None:
        """Store every lane's position, so the next process resumes the archive where this ended.

        The sweep deadline is written as the wall-clock moment it elapses: the in-process timer is
        monotonic and means nothing to a process that has not started yet.
        """
        wall = self._clock()
        monotonic_now = self._timer()
        rows = []
        for key, page in self._cursor.items():
            if key[0] != adapter.name:
                continue
            left = self._sweep_at.get(key, 0.0) - monotonic_now
            rows.append(
                {
                    "category": key[1],
                    "page": page,
                    "last_page": self._last_page.get(key),
                    "rank_offset": self._rank_offset.get(key, 0),
                    "failures": self._page_failures.get(key, 0),
                    "first_card": self._first_card.get(key),
                    "sweep_after": iso(wall + timedelta(seconds=left)) if left > 0 else None,
                }
            )
        if not rows:
            return
        try:
            self.storage.save_walk_state(adapter.name, rows, now=wall)
        except Exception as error:  # noqa: BLE001 - a file that will not take the position is not fatal
            result.errors.append(f"walk state: {type(error).__name__}: {redact(str(error))}")

    def _hydrate(self, name: str) -> None:
        """Read the walk positions this source had when the previous process stopped."""
        if name in self._hydrated:
            return
        self._hydrated.add(name)
        try:
            rows = self.storage.walk_state(name)
        except Exception:  # noqa: BLE001 - an unreadable position only means starting at page two
            return
        for row in rows:
            key = (name, str(row["category"]))
            self._cursor[key] = int(row["page"] or 2)
            if row["last_page"] is not None:
                self._last_page[key] = int(row["last_page"])
            self._rank_offset[key] = int(row["rank_offset"] or 0)
            self._page_failures[key] = int(row["failures"] or 0)
            if row["first_card"]:
                self._first_card[key] = str(row["first_card"])
            deadline = row["sweep_after"]
            if not deadline:
                continue
            try:
                left = (parse_iso(str(deadline)) - self._clock()).total_seconds()
            except ValueError:
                left = 0.0
            if left > 0:
                self._sweep_at[key] = self._timer() + left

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

        One page can answer more than the synopsis: a lane that publishes its episode list there
        returns it from the same read, so the deeper catalogue fills with the pages the metadata
        pass was going to spend anyway instead of costing a second request per programme.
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
                description, episodes = adapter.enrich(item)
            except AdapterError as error:
                result.errors.append(f"metadata {row['series_key']}: {redact(str(error))}")
                continue
            except Exception as error:  # noqa: BLE001 - one page must not kill the loop
                result.errors.append(
                    f"metadata {row['series_key']}: {type(error).__name__}: {redact(str(error))}"
                )
                continue
            try:
                poster = next(
                    (entry.thumb_url for entry in episodes if entry.thumb_url),
                    None,
                )
                self.storage.set_series_description(
                    adapter.name,
                    str(row["series_key"]),
                    description,
                    poster_url=poster,
                    now=self._clock(),
                )
                if episodes:
                    # The page named the programme's own episodes; they belong to the series the
                    # card opened, whatever title the entry printed for itself.
                    attached = [
                        replace(entry, series_title=str(row["series_title"]))
                        if str(row["series_title"])
                        else entry
                        for entry in episodes
                    ]
                    summary = self.storage.upsert_items(attached, now=self._clock())
                    result.seen += summary.seen
                    result.new += summary.new
                    result.updated += summary.updated
            except Exception as error:  # noqa: BLE001
                result.errors.append(
                    f"metadata {row['series_key']}: {type(error).__name__}: {redact(str(error))}"
                )

    def breaker_state(self, adapter: SourceAdapter) -> str:
        # Only the already-known address: health must answer immediately and never trigger a web
        # discovery cycle while the finder is still looking for a front.
        known = getattr(adapter, "known_base_url", None)
        if known is None:
            try:
                known = adapter.base_url
            except AdapterError:
                known = ""
        host = urlsplit(known or "").netloc
        for entry in self.client.breaker_snapshot():
            if entry["host"] == host:
                return str(entry["state"])
        return "closed"
