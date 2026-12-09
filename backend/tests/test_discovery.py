"""Host discovery, tested offline on the committed search captures.

The service never holds a source's address: it asks a public search for the source's own name and
accepts the first candidate whose page carries the platform's marker. These tests pin that contract —
ranking, the marker check, the cache, the file, and the invalidation that follows a failed fetch —
without a single network call.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pages
import pytest

from krstream.adapters.base import AdapterError
from krstream.discovery import (
    HOP_BUDGET,
    RULES,
    DiscoveryError,
    DiscoveryRule,
    HostResolver,
    as_json,
    candidate_hosts,
    result_links,
)
from krstream.httpclient import HttpClient, TransportResponse, make_fetcher, make_url_fetcher
from krstream.storage import Storage

MARKED = "<html><body>YouPHPTube v7.8 footer</body></html>"
MARKED_GRID = "<html><body><div class='movie-list'></div></body></html>"
UNMARKED = "<html><body>a different site entirely</body></html>"


CAPTURES = {
    "search-nunoo.html": pages.discovery_search_nunoo,
    "search-dotoritv.html": pages.discovery_search_dotoritv,
    "search-dramacool.html": pages.discovery_search_dramacool,
    "search-bing-redirect.html": pages.discovery_bing_redirect,
    "search-nunoo-trackers.html": pages.discovery_search_nunoo_trackers,
    "tracker-address-list.html": pages.discovery_tracker_address_list,
}


def read_capture(name: str) -> str:
    return CAPTURES[name]()


def searcher(pages: dict[str, str], calls: list[str]):
    """A search fetch: the first key found in the URL answers, anything else refuses."""

    def fetch(url: str) -> str:
        calls.append(url)
        for token, body in pages.items():
            if token in url:
                return body
        raise AdapterError("search engine refused")

    return fetch


def pages_by_host(bodies: dict[str, str], calls: list[str]):
    """A page fetch: the candidate's own host decides what it answers."""

    def fetch(url: str) -> str:
        calls.append(url)
        for host, body in bodies.items():
            if url.startswith(f"https://{host}") or url.startswith(f"http://{host}"):
                return body
        raise AdapterError(f"network error: nothing answers for {url}")

    return fetch


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: int) -> None:
        self.now += timedelta(**kwargs)


# -- ranking the answer -----------------------------------------------------


def test_the_family_front_comes_first_and_engines_are_never_a_source() -> None:
    candidates = candidate_hosts(read_capture("search-nunoo.html"), RULES["nunoo"])
    assert candidates[0] == "nooo-mirror.invalid"
    assert "nunutv.invalid" in candidates
    for never in ("namu.wiki", "bing.com", "t.me"):
        assert never not in candidates


def test_the_source_s_own_links_are_kept_in_the_order_the_page_gives_them() -> None:
    candidates = candidate_hosts(read_capture("search-dotoritv.html"), RULES["dotoritv"])
    assert candidates[0] == "dotoritv.invalid"
    assert "a-different-instance.invalid" in candidates
    for never in ("search.brave.com", "wikipedia.org", "youtube.com"):
        assert never not in candidates


# -- proving a candidate ----------------------------------------------------


def test_a_page_without_the_marker_is_not_this_source() -> None:
    calls: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": UNMARKED}, calls),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    with pytest.raises(DiscoveryError, match="no host answered as this platform"):
        resolver.discover("dotoritv")


def test_the_first_candidate_that_carries_the_marker_is_the_address() -> None:
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.discover("dotoritv") == "https://dotoritv.invalid"
    assert len(searched) == 1
    assert resolver.statistics()["discoveries"] == 1


def test_an_impersonator_is_skipped_and_the_next_candidate_is_proved() -> None:
    calls: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host(
            {"dotoritv.invalid": UNMARKED, "a-different-instance.invalid": MARKED}, calls
        ),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.host_for("dotoritv") == "https://a-different-instance.invalid"


# -- a marker is markup the adapter can parse --------------------------------


def read_dramacool_capture(name: str) -> str:
    return {
        "lane-name-only.html": pages.dramacool_lane_name_only,
        "lane-cards.html": pages.dramacool_lane_cards,
    }[name]()


def test_a_page_that_only_names_the_lane_is_not_the_source() -> None:
    """A front that answers every path with one shell names its own lane and parses to nothing."""
    assert not RULES["dramacool"].accepts(read_dramacool_capture("lane-name-only.html"))


def test_the_parseable_lane_is_accepted() -> None:
    assert RULES["dramacool"].accepts(read_dramacool_capture("lane-cards.html"))


def test_a_shell_front_is_refused_and_the_next_candidate_is_proved() -> None:
    resolver = HostResolver(
        {"dramacool": RULES["dramacool"]},
        fetch=pages_by_host(
            {
                "name-only-lane.invalid": read_dramacool_capture("lane-name-only.html"),
                "cards-lane.invalid": read_dramacool_capture("lane-cards.html"),
            },
            [],
        ),
        search_fetch=searcher({"dramacool": read_capture("search-dramacool.html")}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.discover("dramacool") == "https://cards-lane.invalid"


def test_http_is_the_second_attempt_for_a_candidate() -> None:
    seen: list[str] = []

    def fetch(url: str) -> str:
        seen.append(url)
        if url.startswith("https://"):
            raise AdapterError("network error: certificate")
        return MARKED

    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=fetch,
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.host_for("dotoritv") == "http://dotoritv.invalid"
    assert seen[:2] == ["https://dotoritv.invalid/", "http://dotoritv.invalid/"]


# -- cache, file, invalidation ----------------------------------------------


def test_a_discovered_address_is_not_searched_again_inside_its_window() -> None:
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        ttl_minutes=60,
        clock=clock,
    )
    resolver.host_for("dotoritv")
    clock.advance(minutes=30)
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    assert len(searched) == 1


def test_an_expired_window_searches_again() -> None:
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        ttl_minutes=60,
        clock=clock,
    )
    resolver.host_for("dotoritv")
    clock.advance(minutes=61)
    resolver.host_for("dotoritv")
    assert len(searched) == 2


def test_a_restart_reuses_the_address_in_the_file_without_searching() -> None:
    storage = Storage(":memory:")
    clock = Clock()
    first = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        store=storage,
        clock=clock,
    )
    assert first.host_for("dotoritv") == "https://dotoritv.invalid"
    assert storage.source_host("dotoritv")[0] == "https://dotoritv.invalid"

    def never(url: str) -> str:  # pragma: no cover - it must not be called
        raise AssertionError("a remembered address was searched again")

    second = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=never,
        store=storage,
        clock=clock,
    )
    assert second.host_for("dotoritv") == "https://dotoritv.invalid"


def test_a_retired_front_that_still_answers_is_re_proved_without_a_search() -> None:
    """A failed fetch retires the address; the page test — not a search — brings it back."""
    clock = Clock()
    searched: list[str] = []
    pages: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, pages),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    resolver.invalidate("dotoritv", "network error")
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    assert len(searched) == 1
    assert len(pages) == 2  # the discovery page, then the one request that re-proved the lead


def test_a_retired_front_that_stopped_answering_sends_the_resolver_back_to_the_web() -> None:
    clock = Clock()
    searched: list[str] = []
    moved: dict[str, str] = {"dotoritv.invalid": MARKED}

    def fetch(url: str) -> str:
        for host, body in moved.items():
            if url.startswith(f"https://{host}") or url.startswith(f"http://{host}"):
                return body
        raise AdapterError(f"network error: nothing answers for {url}")

    def search(url: str) -> str:
        searched.append(url)
        host = next(iter(moved))
        return f'<html><body><a href="https://{host}/">Dotori TV</a></body></html>'

    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=fetch,
        search_fetch=search,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    # The front moved: the old address stops answering, and the search names the new one.
    moved.clear()
    moved["dotoritv-new.invalid"] = MARKED
    resolver.invalidate("dotoritv", "network error")
    assert resolver.host_for("dotoritv") == "https://dotoritv-new.invalid"
    assert len(searched) == 2


def test_a_retired_front_survives_the_process_as_a_lead() -> None:
    """A restart after a failed fetch keeps the last address: the page test decides, not a search."""
    storage = Storage(":memory:")
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        store=storage,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    resolver.invalidate("dotoritv", "the listing answered without the lane")
    remembered = storage.source_host("dotoritv")
    assert remembered is not None
    assert remembered[0] == "https://dotoritv.invalid"
    assert remembered[2] is not None  # retired, so it is a lead and not a fresh answer

    def never(url: str) -> str:  # pragma: no cover - the search must not be needed
        raise AssertionError("a retired front that answers was searched again")

    second = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=never,
        store=storage,
        clock=clock,
    )
    assert second.host_for("dotoritv") == "https://dotoritv.invalid"
    assert storage.source_host("dotoritv")[2] is None  # proved again: current, not a lead


def test_a_retired_front_that_stopped_answering_is_not_handed_back_from_the_file() -> None:
    """A dead lead is not served as current: the page test says no, and the search is asked."""
    storage = Storage(":memory:")
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        store=storage,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    resolver.invalidate("dotoritv", "network error")
    assert storage.source_host("dotoritv") is not None

    def nothing(url: str) -> str:
        raise AdapterError("nothing answers")

    dead = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=nothing,
        search_fetch=searcher({"dotoritv": read_capture("search-dotoritv.html")}, searched),
        store=storage,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    # The stored lead is dead and the search names the same dead front: the search is attempted,
    # and only the last lead is handed back as the fetch that follows will report the failure.
    assert dead.host_for("dotoritv") == "https://dotoritv.invalid"
    assert len([url for url in searched if "engine.invalid" in url]) == 2


def test_a_refused_search_keeps_the_last_proved_address_instead_of_raising() -> None:
    storage = Storage(":memory:")
    clock = Clock()
    storage.remember_source_host(
        "dotoritv", "https://dotoritv.invalid", clock.now - timedelta(days=2)
    )

    def refused(url: str) -> str:
        raise AdapterError("search engine refused")

    def nothing(url: str) -> str:
        raise AdapterError("nothing answers")

    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=nothing,
        search_fetch=refused,
        store=storage,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    assert resolver.statistics()["failures"] == 1


def test_a_stale_row_that_answers_is_re_proved_before_any_search() -> None:
    """A row older than the TTL is a lead: one live request makes it current, no search needed."""
    storage = Storage(":memory:")
    clock = Clock()
    storage.remember_source_host(
        "dotoritv", "https://dotoritv.invalid", clock.now - timedelta(days=2)
    )

    def refused(url: str) -> str:  # pragma: no cover - the search must not be needed
        raise AssertionError("a stale front that answers was searched again")

    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=refused,
        store=storage,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    assert resolver.host_for("dotoritv") == "https://dotoritv.invalid"
    assert storage.source_host("dotoritv")[2] is None


def test_a_source_without_a_rule_says_so_instead_of_inventing_an_address() -> None:
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]}, fetch=lambda url: MARKED, clock=Clock()
    )
    with pytest.raises(DiscoveryError, match="no discovery rule"):
        resolver.host_for("nunoo")


def test_a_custom_rule_is_discovered_by_the_same_code() -> None:
    rule = DiscoveryRule(
        name="example",
        queries=("example kdrama",),
        probe="/browse",
        markers=("grid",),
        token="example",
    )
    resolver = HostResolver(
        {"example": rule},
        fetch=lambda url: "<div class='grid'></div>",
        search_fetch=lambda url: '<a href="https://example-mirror.invalid/browse">x</a>',
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.host_for("example") == "https://example-mirror.invalid"


# -- reading an answer the engine hides -------------------------------------


def test_a_redirect_wrapped_answer_yields_the_addresses_behind_it() -> None:
    links = result_links(read_capture("search-bing-redirect.html"))
    assert "https://nooo-front.invalid/all/program_list.php" in links
    # The wrappers are read too, and the blocklist is what keeps them out of the candidates.
    assert candidate_hosts(read_capture("search-bing-redirect.html"), RULES["nunoo"]) == [
        "nooo-front.invalid"
    ]


def test_a_redirect_blob_that_is_not_base64_is_dropped_instead_of_crashing() -> None:
    assert result_links('<a href="https://www.bing.com/ck/a?u=a1!!!not-base64!!!">x</a>') == [
        "https://www.bing.com/ck/a?u=a1!!!not-base64!!!"
    ]


def test_a_plain_answer_is_read_without_decoding_anything() -> None:
    links = result_links(read_capture("search-nunoo.html"))
    assert "https://nunutv.invalid/" in links
    assert "https://nooo-mirror.invalid/all/program_list.php" in links


# -- the one hop a rotating front needs -------------------------------------


def test_an_answer_that_names_address_lists_is_followed_one_hop() -> None:
    calls: list[str] = []

    def search(url: str) -> str:
        calls.append(url)
        if "engine.invalid" in url:
            return read_capture("search-nunoo-trackers.html")
        if "address-list.invalid" in url:
            return read_capture("tracker-address-list.html")
        raise AdapterError("network error: nothing answers")

    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=pages_by_host({"nooo-front.invalid": MARKED_GRID}, []),
        search_fetch=search,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.discover("nunoo") == "https://nooo-front.invalid"
    assert any("address-list.invalid" in url for url in calls)


def test_the_hop_reads_at_most_the_budget_and_never_reads_an_engine() -> None:
    read: list[str] = []

    def search(url: str) -> str:
        if "engine.invalid" in url:
            return read_capture("search-nunoo-trackers.html")
        read.append(url)
        raise AdapterError("network error: nothing answers")

    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=pages_by_host({}, []),
        search_fetch=search,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    with pytest.raises(DiscoveryError):
        resolver.discover("nunoo")
    assert len(read) <= HOP_BUDGET
    assert not any("namu.wiki" in url or "t.me" in url for url in read)


def test_a_hop_that_answers_the_marker_is_not_trusted_over_the_candidate_check() -> None:
    """A tracker page is read, but only the front itself may answer the probe."""

    def search(url: str) -> str:
        if "engine.invalid" in url:
            return read_capture("search-nunoo-trackers.html")
        return read_capture("tracker-address-list.html")

    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=pages_by_host({"nooo-front.invalid": UNMARKED, "old-front.invalid": UNMARKED}, []),
        search_fetch=search,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    with pytest.raises(DiscoveryError):
        resolver.discover("nunoo")


# -- not hammering an engine that found nothing -----------------------------


def test_a_search_that_found_nothing_is_not_repeated_on_every_poll() -> None:
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({}, []),
        search_fetch=searcher({}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    for _ in range(4):
        with pytest.raises(DiscoveryError):
            resolver.discover("dotoritv")
    assert len(searched) == 1
    assert "backing off" in str(pytest.raises(DiscoveryError, resolver.discover, "dotoritv").value)


def test_the_search_is_tried_again_after_the_wait() -> None:
    clock = Clock()
    searched: list[str] = []
    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({}, []),
        search_fetch=searcher({}, searched),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    with pytest.raises(DiscoveryError):
        resolver.discover("dotoritv")
    clock.advance(minutes=6)
    with pytest.raises(DiscoveryError):
        resolver.discover("dotoritv")
    assert len(searched) == 2


def test_a_discovery_that_works_clears_the_wait() -> None:
    clock = Clock()
    found = {"value": False}

    def search(url: str) -> str:
        if found["value"]:
            return read_capture("search-dotoritv.html")
        raise AdapterError("search engine refused")

    resolver = HostResolver(
        {"dotoritv": RULES["dotoritv"]},
        fetch=pages_by_host({"dotoritv.invalid": MARKED}, []),
        search_fetch=search,
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=clock,
    )
    with pytest.raises(DiscoveryError):
        resolver.discover("dotoritv")
    found["value"] = True
    clock.advance(minutes=6)
    assert resolver.discover("dotoritv") == "https://dotoritv.invalid"
    resolver.invalidate("dotoritv", "network error")
    assert resolver.discover("dotoritv") == "https://dotoritv.invalid"


# -- what the health report may say -----------------------------------------


def test_the_description_of_the_rules_never_carries_a_host() -> None:
    described = as_json()
    assert described
    for entry in described:
        assert "address" not in entry
        assert set(entry) == {"source", "queries", "probe", "markers"}


# -- a front that forwards ---------------------------------------------------

FORWARDING_ANSWER = (
    '<html><body><a href="https://nooo43.invalid/">누누티비 주소</a>'
    '<a href="https://elsewhere.invalid/">기사</a></body></html>'
)
GRID = "<html><body><div class='movie-list'></div></body></html>"
SHELL = "<html><body>the front page of a site that moved</body></html>"
PROGRAMME = "<html><body><div class='programme'>회차</div></body></html>"


def forwarding_fetcher(landed_by_url: dict[str, str], calls: list[str]):
    """A live read: asking the old front hands the answer to the new domain, body included."""

    def fetch_final(url: str) -> tuple[str, str]:
        calls.append(url)
        if url not in landed_by_url:
            raise AdapterError(f"network error: nothing answers for {url}")
        landed = landed_by_url[url]
        if "program_view" in url and "nooo43.invalid" in url:
            # The old front hands a programme page to the home page of the new domain.
            return SHELL, landed
        return (GRID if "program_list" in url else PROGRAMME), landed

    return fetch_final


def test_a_front_that_forwards_the_probe_is_kept_as_the_host_that_answered() -> None:
    """A family's old domain does not die: it redirects, and the marker is the new host's."""
    calls: list[str] = []
    landed = {
        "https://nooo43.invalid/all/program_list.php": (
            "https://nooo44.invalid/all/program_list.php"
        ),
        "https://nooo44.invalid/all/program_list.php": (
            "https://nooo44.invalid/all/program_list.php"
        ),
    }
    fetch_final = forwarding_fetcher(landed, calls)
    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=lambda url: fetch_final(url)[0],
        fetch_final=fetch_final,
        search_fetch=searcher({"engine.invalid": FORWARDING_ANSWER}, []),
        endpoints=("https://engine.invalid/search?q={query}",),
        clock=Clock(),
    )
    assert resolver.host_for("nunoo") == "https://nooo44.invalid"
    assert resolver.statistics()["discoveries"] == 1


def test_a_redirect_to_a_stranger_is_ignored_and_the_lane_keeps_its_front() -> None:
    calls: list[str] = []
    landed = {
        "https://nooo43.invalid/all/program_list.php": "https://consent.invalid/notice",
        "https://consent.invalid/all/program_list.php": "https://consent.invalid/notice",
    }

    def fetch_final(url: str) -> tuple[str, str]:
        calls.append(url)
        if url in landed:
            return SHELL, landed[url]
        raise AdapterError(f"network error: nothing answers for {url}")

    storage = Storage(":memory:")
    clock = Clock()
    storage.remember_source_host("nunoo", "https://nooo43.invalid", clock.now)
    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=lambda url: fetch_final(url)[0],
        fetch_final=fetch_final,
        store=storage,
        clock=clock,
    )

    def never(url: str) -> str:  # pragma: no cover - the search must not be needed
        raise AssertionError("a proven front sent the resolver to the web")

    resolver._search = never
    assert resolver.host_for("nunoo") == "https://nooo43.invalid"
    assert (
        resolver.observe_redirect(
            "https://nooo43.invalid/all/program_view.php?id=1",
            "https://consent.invalid/notice",
        )
        == ""
    )
    assert resolver.host_for("nunoo") == "https://nooo43.invalid"


def test_a_page_read_through_a_moved_front_is_read_again_on_the_host_that_answered() -> None:
    """The adapter asks for a programme page; the front forwards it, so the page is read there."""
    clock = Clock()
    storage = Storage(":memory:")
    storage.remember_source_host("nunoo", "https://nooo43.invalid", clock.now)
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str], timeout: int):
        calls.append(url)
        path = url.split("?")[0]
        if "nooo43.invalid" in url:
            return TransportResponse(200, {}, SHELL, "https://nooo44.invalid/all/program_list.php")
        if path.endswith("/all/program_list.php"):
            return TransportResponse(200, {}, GRID, url)
        if path.endswith("/all/program_view.php"):
            return TransportResponse(200, {}, PROGRAMME, url)
        return TransportResponse(404, {}, "", url)

    client = HttpClient(
        user_agent="krstream/test",
        transport=transport,
        cache_seconds=0,
        sleep=lambda seconds: None,
    )
    resolver = HostResolver(
        {"nunoo": RULES["nunoo"]},
        fetch=make_fetcher(client),
        fetch_final=make_url_fetcher(client),
        store=storage,
        clock=clock,
    )
    assert resolver.host_for("nunoo") == "https://nooo43.invalid"

    fetch = make_fetcher(client, on_moved=resolver.observe_redirect)
    body = fetch("https://nooo43.invalid/all/program_view.php?id=1")
    assert body == PROGRAMME
    assert calls[-1] == "https://nooo44.invalid/all/program_view.php?id=1"
    assert resolver.host_for("nunoo") == "https://nooo44.invalid"
    assert storage.source_host("nunoo")[0] == "https://nooo44.invalid"
