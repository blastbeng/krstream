from __future__ import annotations

import threading
from urllib.parse import urlsplit

import pages

from krstream.adapters.base import SourceAdapter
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
        path = urlsplit(url).path or "/"
        if path == "/":
            return pages.dotoritv_nav()
        if self.body is None or path != "/cat/drama":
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
    assert probe.calls == 6  # the navigation page plus the five lanes it prints
    assert storage.stats()["items"] == first.new

    second = poller.poll("dotoritv")
    assert second.new == 0
    assert second.updated == 0
    assert probe.calls == 12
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
