from __future__ import annotations

import threading
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pages

from krstream.adapters.base import SourceAdapter, SourceGone
from krstream.adapters.dotoritv import DotoritvAdapter
from krstream.discovery import DiscoveryError
from krstream.httpclient import FetchError, HttpClient
from krstream.models import Category, ContentItem
from krstream.poller import Poller
from krstream.storage import Storage


class Probe:
    """Counts requests so a repeated poll can be proven to hit the source again.

    The front page carries the source's own navigation and is served on every poll; only drama
    answers with a grid, so the walk of the live list is exercised with the other lanes failing.
    """

    def __init__(self, body: str | None) -> None:
        self.body = body
        self.calls = 0
        self.lock = threading.Lock()

    def __call__(self, url: str) -> str:
        with self.lock:
            self.calls += 1
        parts = urlsplit(url)
        path = parts.path or "/"
        if path == "/":
            return pages.dotoritv_nav()
        # The one lane that answers is a single page here: a deeper page is a 404, as the source
        # answers past the end of an archive section that never grew a second one.
        if self.body is None or path != "/cat/drama" or parts.query:
            raise FetchError("HTTP 404")
        return self.body


def build(body: str | None) -> tuple[Poller, Storage, Probe]:
    probe = Probe(body)
    storage = Storage(":memory:")
    adapter = DotoritvAdapter("https://source.invalid", fetch=probe)
    storage.ensure_adapter(adapter.name)
    client = HttpClient(user_agent="krstream/test")
    return Poller(storage, {adapter.name: adapter}, client), storage, probe


def test_one_page_fills_the_catalogue_and_a_second_poll_changes_nothing() -> None:
    poller, storage, probe = build(pages.dotoritv_grid())

    first = poller.poll("dotoritv")
    assert first.ok is True
    assert first.categories_ok == 1
    assert first.categories_failed == 4
    assert first.new == first.seen > 0
    # The navigation page, the five lanes it prints, and two attempts at a second page: a lone
    # page that answers 404 there is measured as a one-page lane instead of being retried forever.
    assert probe.calls == 8
    assert storage.stats()["items"] == first.new

    second = poller.poll("dotoritv")
    assert second.new == 0
    assert second.updated == 0
    # The measured lane is one page long, so the second poll asks nothing deeper.
    assert probe.calls == 14
    assert storage.stats()["items"] == first.new


class Gone:
    """A resolver that has no address at all: discovery found nothing, and is backing off."""

    def host_for(self, name: str) -> str:
        raise DiscoveryError(f"{name}: no host answered as this platform")

    def invalidate(self, name: str, reason: str = "") -> None:
        pass


def test_a_poll_of_an_unaddressable_source_is_reported_not_raised() -> None:
    storage = Storage(":memory:")
    adapter = DotoritvAdapter(Gone(), fetch=lambda url: "")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    result = poller.poll(adapter.name)
    assert result.ok is False
    assert result.categories_ok == 0
    assert result.errors and all("no host answered" in error for error in result.errors)

    row = {entry["name"]: entry for entry in storage.stats()["adapters"]}[adapter.name]
    assert "no host answered" in row["last_error"]
    assert row["breaker_state"] == "closed"


def test_a_partial_failure_is_reported_without_losing_the_good_page() -> None:
    """A page that failed is named in the poll result; health speaks for the lane that served."""
    poller, storage, _ = build(pages.dotoritv_grid())
    result = poller.poll("dotoritv")

    assert result.ok is True
    assert result.categories_ok == 1
    assert result.categories_failed == 4
    assert any(error.startswith("variety:") for error in result.errors)

    row = {entry["name"]: entry for entry in storage.stats()["adapters"]}["dotoritv"]
    assert row["last_ok_at"] is not None
    assert row["last_error"] is None
    assert row["breaker_state"] == "closed"


def test_a_dead_source_is_not_recorded_as_a_successful_poll() -> None:
    poller, storage, probe = build(None)

    result = poller.poll("dotoritv")
    assert result.ok is False
    assert result.categories_failed == 5
    assert probe.calls == 6
    row = {entry["name"]: entry for entry in storage.stats()["adapters"]}["dotoritv"]
    assert row["last_ok_at"] is None
    assert row["last_poll_at"] is not None
    assert "HTTP 404" in row["last_error"]


def test_concurrent_polls_of_one_adapter_do_not_duplicate_rows() -> None:
    body = pages.dotoritv_grid()
    poller, storage, _ = build(body)
    results = []

    def worker() -> None:
        results.append(poller.poll("dotoritv"))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(result.new for result in results) == [0, results[0].new + results[1].new]
    assert storage.stats()["items"] == max(result.new for result in results)


def test_an_adapter_that_raises_a_plain_exception_is_contained() -> None:
    class Exploding:
        name = "dotoritv"
        base_url = "https://source.invalid"

        def fetch_categories(self):
            return [Category("drama", "드라마")]

        def fetch_listing(self, category: Category):
            raise RuntimeError("parser bug")

    storage = Storage(":memory:")
    storage.ensure_adapter("dotoritv")
    poller = Poller(
        storage,
        {"dotoritv": Exploding()},
        HttpClient(user_agent="krstream/test"),
    )

    result = poller.poll("dotoritv")
    assert result.ok is False
    assert "RuntimeError: parser bug" in result.errors[0]
    assert "parser bug" in storage.stats()["adapters"][0]["last_error"]


def test_breaker_state_never_triggers_a_discovery_search() -> None:
    class Silent:
        def __init__(self) -> None:
            self.asked = 0

        def host_for(self, name: str) -> str:
            self.asked += 1
            raise AssertionError("health must not discover")

        def invalidate(self, name: str, reason: str = "") -> None:
            pass

        def known(self) -> dict[str, str]:
            return {}

    hosts = Silent()
    adapter = DotoritvAdapter(hosts, fetch=lambda url: "")
    poller = Poller(Storage(":memory:"), {"dotoritv": adapter}, HttpClient(user_agent="t"))

    assert poller.breaker_state(adapter) == "closed"
    assert hosts.asked == 0


def test_breaker_state_is_mirrored_from_the_client() -> None:
    storage = Storage(":memory:")
    storage.ensure_adapter("dotoritv")
    client = HttpClient(user_agent="krstream/test", transport=lambda *_: None)  # type: ignore[arg-type]
    client._breaker("source.invalid").open_until = 1.0  # noqa: SLF001 - asserting a mirror
    adapter = DotoritvAdapter("https://source.invalid", fetch=lambda url: "")
    poller = Poller(storage, {"dotoritv": adapter}, client)

    result = poller.poll("dotoritv")
    assert result.ok is False
    assert storage.stats()["adapters"][0]["breaker_state"] == "open"


def test_a_lane_that_served_nothing_records_the_failure() -> None:
    poller, storage, _ = build(None)  # the navigation answers, every listing 404s

    result = poller.poll("dotoritv")
    assert result.ok is False
    row = {entry["name"]: entry for entry in storage.stats()["adapters"]}["dotoritv"]
    assert row["last_error"]
    assert "drama" in row["last_error"]


class MetaAdapter(SourceAdapter):
    """A lane whose listing has no synopsis and whose page does: what the backfill is for."""

    name = "meta"
    enabled = True

    def fetch_categories(self) -> list[Category]:
        return [Category("drama", "드라마", "/drama")]

    def parse_listing(self, html: str, category: str, *, now=None):
        return [
            ContentItem(
                source=self.name,
                source_id="9",
                title="테이블",
                series_title="테이블",
                category=category,
                page_path="/p/9",
            )
        ]

    def play_path(self, item) -> str:
        return item.page_path

    def parse_play_page(self, html: str, item=None):
        raise AssertionError("not used")

    def describe(self, item) -> str:
        return "테이블 위의 마지막 승부."


def test_the_poll_fills_a_missing_description_from_the_source_once() -> None:
    storage = Storage(":memory:")
    adapter = MetaAdapter("https://source.invalid", fetch=lambda url: "<html></html>")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll("meta")
    assert first.ok is True
    series = storage.list_series(source="meta")[0]
    assert series["description"] == "테이블 위의 마지막 승부."
    assert storage.episodes("meta", series["source_id"])[0]["description"] == (
        "테이블 위의 마지막 승부."
    )

    # The look is recorded, so a second poll asks the source's page no more.
    calls = []
    adapter._fetch = lambda url: calls.append(url) or "<html></html>"
    second = poller.poll("meta")
    assert second.ok is True
    assert not [url for url in calls if url.endswith("/p/9")]


# -- paginated grids --------------------------------------------------------


class PagedAdapter(SourceAdapter):
    """A source whose browse grid is three pages long and says so past the end."""

    name = "paged"
    display_name = "paged"
    paginates = True
    pages_per_poll = 10

    def __init__(self) -> None:
        self.requested: list[str] = []
        super().__init__("https://source.invalid", self._answered)

    def _answered(self, url: str) -> str:
        self.requested.append(url)
        query = parse_qs(urlsplit(url).query)
        section = query.get("section", ["drama"])[0]
        page = int(query.get("page", ["1"])[0])
        if page > 3:
            return ""
        return f"{section}:{page}"

    def fetch_categories(self):
        return [
            Category("drama", "드라마", "/list"),
            Category("all", "전체보기", "/list?section=all"),
        ]

    def parse_listing(self, html: str, category: str, *, now=None):
        if not html:
            raise SourceGone(f"{self.name}: no cards")
        section, page = html.split(":")
        return [
            ContentItem(
                source=self.name,
                source_id=f"{section}-{page}-{index}",
                title=f"{section} show {page}-{index}",
                series_title=f"{section} show {page}-{index}",
                category=category,
                page_path=f"/p/{section}/{page}/{index}",
                rank=index,
            )
            for index in range(2)
        ]

    def play_path(self, item) -> str:
        return item.page_path

    def parse_play_page(self, html: str, item=None):
        raise AssertionError("not used")


def test_a_paginated_grid_is_walked_across_polls_and_ends_when_the_source_says_so() -> None:
    storage = Storage(":memory:")
    adapter = PagedAdapter()
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll("paged")
    assert first.ok is True
    assert first.new == 12  # two lanes, three pages of two cards each
    assert storage.stats()["items"] == 12
    # Each grid was measured: the page past its end was asked exactly once.
    assert sorted(url for url in adapter.requested if "page=4" in url) == [
        "https://source.invalid/list?page=4",
        "https://source.invalid/list?section=all&page=4",
    ]
    assert poller._last_page[("paged", "drama")] == 3

    adapter.requested.clear()
    second = poller.poll("paged")
    assert second.new == 0
    assert second.updated == 0
    assert storage.stats()["items"] == 12
    # A measured grid is not walked again inside the sweep interval, and its end is never
    # probed twice.
    assert not [url for url in adapter.requested if "page=" in url]


def test_a_measured_grid_is_swept_again_only_after_the_interval() -> None:
    storage = Storage(":memory:")
    adapter = PagedAdapter()
    storage.ensure_adapter(adapter.name)
    now = [1000.0]
    poller = Poller(
        storage,
        {adapter.name: adapter},
        HttpClient(user_agent="krstream/test"),
        timer=lambda: now[0],
    )

    poller.poll("paged")
    adapter.requested.clear()
    poller.poll("paged")
    assert not [url for url in adapter.requested if "page=2" in url]

    # Past the sweep interval the archive is walked again from page two, page one always apart.
    now[0] += 7 * 3600
    adapter.requested.clear()
    poller.poll("paged")
    assert sorted(url for url in adapter.requested if "page=2" in url) == [
        "https://source.invalid/list?page=2",
        "https://source.invalid/list?section=all&page=2",
    ]
    assert storage.stats()["items"] == 12


def test_the_page_budget_bounds_one_poll_and_the_next_one_continues() -> None:
    storage = Storage(":memory:")
    adapter = PagedAdapter()
    adapter.pages_per_poll = 1  # one deeper page per poll, across both lanes
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll("paged")
    assert first.new == 6  # two page ones plus one deeper page
    poller.poll("paged")
    poller.poll("paged")
    poller.poll("paged")
    assert storage.stats()["items"] == 12


class LaneAdapter(SourceAdapter):
    """A source whose lanes answer with a grid or, as the live one does, with nothing."""

    name = "lanes"
    display_name = "lanes"

    def __init__(self, answers: dict[str, str]) -> None:
        self._answers = answers
        self.retired: list[str] = []
        super().__init__("https://source.invalid", self._answered)

    def _answered(self, url: str) -> str:
        return self._answers.get(url.rsplit("/", 1)[-1], "")

    def fetch_categories(self):
        return [Category(key, key, f"/{key}") for key in self._answers]

    def parse_listing(self, html: str, category: str, *, now=None):
        if not html:
            raise SourceGone(f"{self.name}: no cards on the {category} listing")
        return [
            ContentItem(
                source=self.name,
                source_id=f"{category}-1",
                title=f"{category} one",
                series_title=f"{category} one",
                category=category,
                page_path=f"/p/{category}/1",
            )
        ]

    def play_path(self, item) -> str:
        return item.page_path

    def parse_play_page(self, html: str, item=None):
        raise AssertionError("not used")

    def forget_host(self, reason: str = "") -> None:
        self.retired.append(reason)


def test_an_empty_section_does_not_retire_the_front() -> None:
    storage = Storage(":memory:")
    adapter = LaneAdapter({"drama": "grid", "auto": ""})
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    result = poller.poll("lanes")

    assert result.ok is True
    assert result.categories_ok == 1
    assert result.categories_failed == 1
    # The empty section is recorded as this poll's own failure, not as a moved front.
    assert adapter.retired == []


def test_a_front_whose_every_lane_is_empty_is_retired_once_per_poll() -> None:
    storage = Storage(":memory:")
    adapter = LaneAdapter({"auto": "", "kids": "", "etc": ""})
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    result = poller.poll("lanes")

    assert result.ok is False
    assert result.categories_failed == 3
    assert adapter.retired == ["all 3 lanes answered without cards"]


def test_one_lane_keeps_the_budget_until_its_share_ends() -> None:
    """Lanes are drained in turn: the budget is spent on a lane, not sprinkled a page each.

    Measured live on 2026-12-06: nuunuu's archive is 288 pages deep in one lane and its budget is
    40 pages per poll. Spreading the budget across every lane advanced that lane by less than one
    page per poll, so the deeper catalogue was never reached; draining it reaches the archive.
    """
    storage = Storage(":memory:")
    adapter = PagedAdapter()
    adapter.pages_per_poll = 2
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll("paged")

    assert first.new == 8  # two page ones plus two deeper pages of one lane
    assert sorted(url for url in adapter.requested if "page=" in url) == [
        "https://source.invalid/list?page=2",
        "https://source.invalid/list?page=3",
    ]


def test_a_new_process_resumes_each_grid_where_the_previous_one_stopped() -> None:
    """The walk position is runtime data beside the catalogue: a deploy resumes, never restarts."""
    storage = Storage(":memory:")
    adapter = PagedAdapter()
    adapter.pages_per_poll = 1
    storage.ensure_adapter(adapter.name)
    first_poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first_poller.poll("paged")
    assert [url for url in adapter.requested if "page=" in url] == [
        "https://source.invalid/list?page=2"
    ]
    # Only the lane that was walked has a position; a lane never deepened starts at page two.
    assert {row["category"]: row["page"] for row in storage.walk_state("paged")} == {"drama": 3}

    # A restarted service builds a fresh poller: it reads the position back and continues.
    adapter.requested.clear()
    second_poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))
    second_poller.poll("paged")
    assert "https://source.invalid/list?page=3" in adapter.requested
    assert "https://source.invalid/list?page=2" not in adapter.requested


class RichAdapter(MetaAdapter):
    """A lane whose page carries both the synopsis and the run's own episodes."""

    name = "rich"

    def enrich(self, item):
        entry = replace(
            item,
            source_id="9-1",
            title="테이블 제1회",
            series_title="",
            episode_no=1,
            episode_label="1회",
            published_at=datetime(2026, 11, 30, tzinfo=UTC),
        )
        return "테이블 위의 마지막 승부.", [entry]


def test_the_metadata_pass_stores_the_episodes_its_page_carried() -> None:
    """One read of the programme page fills the synopsis and the episode list (§9.2a, §15.5)."""
    storage = Storage(":memory:")
    adapter = RichAdapter("https://source.invalid", fetch=lambda url: "<html></html>")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    result = poller.poll("rich")

    assert result.ok is True
    series = storage.list_series(source="rich")[0]
    assert series["title"] == "테이블"
    rows = storage.episodes("rich", series["source_id"])
    # The episode is filed under the card's series, whatever title the entry printed for itself —
    # and its own date puts it first, because the card printed none.
    assert [row["source_id"] for row in rows] == ["9-1", "9"]
    assert rows[0]["episode_no"] == 1
    assert result.new == 2
