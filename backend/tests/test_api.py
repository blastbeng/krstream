from __future__ import annotations

import base64
import io
import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from krstream import __version__
from krstream.adapters.base import AdapterUnsupported
from krstream.api import LadderDiagnostics, _address_in_label, create_app
from krstream.config import Settings
from krstream.credentials import CredentialProvider
from krstream.discovery import DiscoveryError
from krstream.httpclient import HttpClient
from krstream.mediaproxy import MediaResponse
from krstream.models import Category, ContentItem, ResolvedStream, match_key, series_key
from krstream.poller import Poller
from krstream.proxypool import ProxyCandidate, ProxyPool
from krstream.proxyrouter import ProxyRouter, Route
from krstream.relay import RelayEngine
from krstream.storage import Storage

TOKEN = "x" * 24
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


class StubAdapter:
    name = "stub"
    enabled = True
    base_url = "https://source.invalid"

    def __init__(self) -> None:
        self.play_calls = 0

    def fetch_categories(self) -> Sequence[Category]:
        return [Category("drama", "드라마", "/cat/drama")]

    def listing_path(self, category: Category) -> str:
        return category.path

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return [
            ContentItem(
                source=self.name,
                source_id="v1",
                title="테이블의 주인",
                series_title="테이블의 주인",
                category=category.key,
                page_path="/video/token-1",
                data_target="token-1",
                episode_no=1,
                episode_label="1",
                published_hint="1 시간 전",
                published_at=NOW - timedelta(minutes=3),
                description="한 남자가 테이블 하나로 세상을 바꾼다.",
                thumb_url="https://images.invalid/poster-1.jpg",
            ),
            ContentItem(
                source=self.name,
                source_id="v2",
                title="서울의 봄",
                series_title="서울의 봄",
                category=category.key,
                page_path="/video/token-2",
                data_target="token-2",
                published_hint="어제",
                published_at=NOW - timedelta(days=2),
            ),
        ]

    def parse_listing(self, html: str, category: str, *, now=None) -> list[ContentItem]:
        return self.fetch_listing(Category(category, category))

    def play_path(self, item: ContentItem) -> str:
        return f"/view/PLAY.php?v={item.source_id}"

    def parse_play_page(self, html: str, item=None) -> ResolvedStream:
        self.play_calls += 1
        return ResolvedStream(
            url="https://media.invalid/a/b/playlist.m3u8",
            headers={"Referer": "https://source.invalid/"},
            expires_at=NOW + timedelta(minutes=2),
            is_direct=True,
            drm=None,
        )

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return self.parse_play_page("", item)

    def search(self, query: str) -> list[ContentItem]:
        raise AdapterUnsupported("stub: search is not implemented")


@pytest.fixture()
def client() -> TestClient:
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller)
    app.state.adapter = adapter
    return TestClient(app)


def auth(username: str = "admin", password: str = "admin") -> dict[str, str]:
    pair = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": "Basic " + pair}


def client_from(peer: tuple[str, int] | None, **overrides) -> TestClient:
    """A client whose calls arrive from a chosen address, so the token rule can be exercised."""
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    settings = Settings(adapters=(adapter.name,), **overrides)
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller)
    return TestClient(app, client=peer)


def test_health_requires_credentials_and_reports_adapter_state(client: TestClient) -> None:
    assert client.get("/v1/health").status_code == 401
    response = client.get("/v1/health", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["items"] == 2
    assert body["adapters"][0]["name"] == "stub"
    assert body["adapters"][0]["breaker_state"] == "closed"


class _Rule:
    queries = ("some source name",)
    probe = "/"


class _Hosts:
    """The bit of the resolver the health report reads. No search is ever triggered by a health call."""

    def __init__(self, known: dict[str, str]) -> None:
        self._known = known
        self.rules = {"stub": _Rule()}

    def known(self) -> dict[str, str]:
        return self._known

    def statistics(self) -> dict:
        return {"searches": 0, "hits": 0}


def test_health_names_the_address_each_source_answers_on() -> None:
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, hosts=_Hosts({}))
    body = TestClient(app).get("/v1/health", headers=auth()).json()
    assert body["sources"]["sources"] == [
        {
            "name": "stub",
            "display_name": "stub",
            "origin": "research",
            "enabled": True,
            "address": None,
            "address_from": None,
            "last_proved_at": None,
            "queries": ["some source name"],
            "probe": "/",
        }
    ]
    assert body["sources"]["discovery"] == {"searches": 0, "hits": 0}


def test_health_shows_the_discovered_address_without_naming_it_in_the_code() -> None:
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(adapters=(adapter.name,))
    hosts = _Hosts({"stub": "https://proved.invalid"})
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, hosts=hosts)
    body = TestClient(app).get("/v1/health", headers=auth()).json()
    entry = body["sources"]["sources"][0]
    assert entry["address"] == "https://proved.invalid"
    assert entry["address_from"] == "discovery"


def test_health_answers_when_a_lane_proved_its_own_client_id() -> None:
    """A proved credential has no error to report, and health must not trip over its absence.

    The lane that ships on by default (``viki``) proves an identifier at runtime, so this is the
    ordinary path: the report carries ``present: true`` and no ``error`` key, and the answer stays
    green. Before 0.29.8 this call raised because it read the missing key directly.
    """
    storage = Storage(":memory:")

    class _NeedsCredential(StubAdapter):
        credential_names = ("app_id",)

    adapter = _NeedsCredential()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    settings = Settings(adapters=(adapter.name,))
    credentials = CredentialProvider(storage, env={})
    credentials.get(
        "stub",
        "app_id",
        verify=lambda candidate: True,
        discover=lambda: ["proved"],
    )
    app = create_app(
        settings,
        storage,
        {adapter.name: adapter},
        http,
        poller,
        credentials=credentials,
    )
    response = TestClient(app).get("/v1/health", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["credentials"][0]["present"] is True
    assert body["credentials"][0]["provenance"] == "public-client"


def test_health_still_answers_when_a_source_has_no_address_yet() -> None:
    """Discovery that found nothing is a state to report, not a reason to fail the health check."""
    storage = Storage(":memory:")
    storage.ensure_adapter("stub")
    storage.record_poll("stub", ok=False, error="stub: discovery is backing off", at=NOW)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {"stub": StubAdapter()}, http)
    settings = Settings(adapters=("stub",))

    class _Unaddressable(StubAdapter):
        @property
        def base_url(self) -> str:
            raise DiscoveryError("stub: no host answered as this platform")

    app = create_app(settings, storage, {"stub": _Unaddressable()}, http, poller, hosts=_Hosts({}))
    response = TestClient(app).get("/v1/health", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["adapters"][0]["breaker_state"] == "closed"
    assert body["adapters"][0]["last_error"].startswith("stub: discovery")
    assert body["sources"]["sources"][0]["address"] is None


def test_health_falls_back_to_the_address_the_file_remembers() -> None:
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    storage.remember_source_host(adapter.name, "https://remembered.invalid", at=NOW)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, hosts=_Hosts({}))
    entry = TestClient(app).get("/v1/health", headers=auth()).json()["sources"]["sources"][0]
    assert entry["address"] == "https://remembered.invalid"
    assert entry["address_from"] == "database"
    assert entry["last_proved_at"].startswith("2026-11-29T12:00")


def test_health_reports_a_retired_address_as_a_lead_not_as_current() -> None:
    """A fetch that failed leaves the row as a lead: it is reported, but never as the live address."""
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    storage.remember_source_host(adapter.name, "https://retired.invalid", at=NOW)
    storage.mark_source_host_stale(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, hosts=_Hosts({}))
    entry = TestClient(app).get("/v1/health", headers=auth()).json()["sources"]["sources"][0]
    assert entry["address"] == "https://retired.invalid"
    assert entry["address_from"] == "lead"


def test_every_endpoint_requires_a_valid_credential(client: TestClient) -> None:
    for path in ("/v1/categories", "/v1/stats", "/v1/new", "/v1/search?q=a"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"X-Api-Key": "wrong"}).status_code == 401
        assert client.get(path, headers=auth()).status_code == 200
        assert client.get(path, headers=auth()).status_code == 200


def test_resolve_requires_the_token_too(client: TestClient) -> None:
    body = {"source": "stub", "id": "v1"}
    assert client.post("/v1/resolve", json=body).status_code == 401
    assert client.post("/v1/resolve", json=body, headers=auth()).status_code == 200


def test_a_lan_address_is_no_longer_a_credential() -> None:
    """Every client authenticates: a private address buys nothing on its own."""
    household = client_from(("fd00::20", 51234))
    assert household.get("/v1/categories").status_code == 401
    assert household.post("/v1/resolve", json={"source": "stub", "id": "v1"}).status_code == 401
    assert household.get("/v1/categories", headers=auth()).status_code == 200


def test_a_local_caller_is_not_exempt_either() -> None:
    """The stack's own healthcheck presents the administrator too; loopback is not a bypass."""
    local = client_from(("127.0.0.1", 51234))
    assert local.get("/v1/categories").status_code == 401
    assert local.get("/v1/categories", headers=auth()).status_code == 200


def test_a_caller_that_came_through_a_proxy_still_needs_credentials() -> None:
    forwarded = client_from(("fd00::20", 51234))
    assert (
        forwarded.get("/v1/categories", headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 401
    )
    assert forwarded.get("/v1/categories", headers=auth()).status_code == 200


def test_a_caller_from_outside_needs_an_api_key_not_a_password(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Over the public entry the only credential is an API key (§16.2)."""
    outside = client_from(("8.8.8.8", 51234))
    assert outside.get("/v1/categories").status_code == 401
    with caplog.at_level(logging.INFO, logger="krstream.api"):
        refused = outside.get("/v1/categories", headers=auth())
    assert refused.status_code == 403
    assert "X-Api-Key" in refused.json()["detail"]
    # The refusal is logged, redacted: the route and the reason, never the secret (§16.2).
    lines = [
        record.getMessage()
        for record in caplog.records
        if "refused a username" in record.getMessage()
    ]
    assert len(lines) == 1
    assert "/v1/categories" in lines[0]
    assert "admin" not in lines[0]
    key = outside.app.state.auth.create_api_key(1)
    assert outside.get("/v1/categories", headers={"X-Api-Key": key}).status_code == 200
    # The refusal is counted for health, and the account is not locked out by it.
    report = outside.get("/v1/health", headers={"X-Api-Key": key}).json()
    assert report["access"]["password_refused_public"] == 1
    assert outside.get("/v1/categories", headers=auth()).status_code == 403


def test_an_api_key_is_the_second_way_to_authenticate() -> None:
    client = client_from(("8.8.8.8", 51234))
    key = client.app.state.auth.create_api_key(1)
    assert client.get("/v1/categories", headers={"X-Api-Key": key}).status_code == 200
    assert (
        client.get("/v1/categories", headers={"Authorization": "Bearer " + key}).status_code == 200
    )
    assert client.get("/v1/categories", headers={"X-Api-Key": "wrong"}).status_code == 401


def test_categories_are_grouped_per_source(client: TestClient) -> None:
    body = client.get("/v1/categories", headers=auth()).json()
    assert body == {
        "sources": [
            {
                "source": "stub",
                "display_name": "stub",
                "categories": [{"key": "drama", "title": "드라마", "kind": "other", "position": 0}],
            }
        ]
    }


def test_series_and_episodes_are_linked(client: TestClient) -> None:
    series = client.get("/v1/series", headers=auth()).json()["series"]
    assert len(series) == 2
    first = series[0]
    assert first["episodes"] == 1

    episodes = client.get(f"/v1/series/{first['source_id']}/episodes", headers=auth())
    assert episodes.status_code == 200
    assert episodes.json()["episodes"][0]["source_id"] in {"v1", "v2"}


def test_unknown_series_is_a_404(client: TestClient) -> None:
    assert client.get("/v1/series/nope/episodes", headers=auth()).status_code == 404


def test_new_feed_accepts_an_iso_cursor(client: TestClient) -> None:
    # one item was published an hour ago, the other yesterday: a cursor five minutes ago
    # keeps only the recent one, and the two order newest first.
    since = (NOW - timedelta(minutes=5)).isoformat()
    body = client.get("/v1/new", params={"since": since}, headers=auth()).json()
    assert body["since"] == since
    assert [row["source_id"] for row in body["items"]] == ["v1"]
    assert body["count"] == 1

    older = client.get(
        "/v1/new", params={"since": "2000-01-01T00:00:00+00:00"}, headers=auth()
    ).json()
    assert [row["source_id"] for row in older["items"]] == ["v1", "v2"]


def test_new_feed_rejects_a_bad_cursor(client: TestClient) -> None:
    assert client.get("/v1/new", params={"since": "yesterday"}, headers=auth()).status_code == 422


def test_news_walks_the_catalogue_newest_first_and_groups_by_source(client: TestClient) -> None:
    first = client.get("/v1/news", params={"limit": 1, "offset": 0}, headers=auth()).json()
    assert first["total"] == 2
    assert first["count"] == 1
    assert [row["source_id"] for row in first["items"]] == ["v1"]
    assert [group["source"] for group in first["sources"]] == ["stub"]

    second = client.get("/v1/news", params={"limit": 1, "offset": 1}, headers=auth()).json()
    assert [row["source_id"] for row in second["items"]] == ["v2"]


def test_every_element_carries_its_description_and_poster(client: TestClient) -> None:
    """§9.2a: the source's own text and its own image URL, passed through untouched."""
    body = client.get("/v1/news", headers=auth()).json()
    with_text = next(row for row in body["items"] if row["source_id"] == "v1")
    assert with_text["description"] == "한 남자가 테이블 하나로 세상을 바꾼다."
    assert with_text["poster"] == "https://images.invalid/poster-1.jpg"
    # The source published neither for the second element: the fields say so, and nothing is made up.
    without = next(row for row in body["items"] if row["source_id"] == "v2")
    assert without["description"] == ""
    assert without["poster"] is None


def test_series_and_episodes_carry_the_same_metadata(client: TestClient) -> None:
    rows = client.get("/v1/series", headers=auth()).json()["series"]
    series = next(row for row in rows if row["title"] == "테이블의 주인")
    assert series["description"] == "한 남자가 테이블 하나로 세상을 바꾼다."
    assert series["poster"] == "https://images.invalid/poster-1.jpg"
    episodes = client.get(
        f"/v1/series/{series['source_id']}/episodes", params={"source": "stub"}, headers=auth()
    ).json()["episodes"]
    assert episodes[0]["description"] == "한 남자가 테이블 하나로 세상을 바꾼다."
    assert episodes[0]["poster"] == "https://images.invalid/poster-1.jpg"


def test_news_takes_a_cursor_and_rejects_a_bad_one(client: TestClient) -> None:
    since = (NOW - timedelta(minutes=5)).isoformat()
    body = client.get("/v1/news", params={"since": since}, headers=auth()).json()
    assert [row["source_id"] for row in body["items"]] == ["v1"]
    assert body["since"] == since
    assert client.get("/v1/news", params={"since": "soon"}, headers=auth()).status_code == 422


def test_sources_are_named_by_what_they_are(client: TestClient) -> None:
    body = client.get("/v1/sources", headers=auth()).json()
    entry = body["sources"][0]
    assert entry["name"] == "stub"
    assert entry["display_name"] == "stub"
    assert entry["origin"] == "research"
    assert entry["enabled"] is True


def test_search_accepts_korean_input(client: TestClient) -> None:
    body = client.get("/v1/search", params={"q": "테이블"}, headers=auth()).json()
    assert body["query"] == "테이블"
    assert [row["source_id"] for row in body["items"]] == ["v1"]
    assert body["live"] == []


def test_resolve_returns_a_live_url_and_caches_it(client: TestClient) -> None:
    for _ in range(2):
        response = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
        assert response.status_code == 200
        body = response.json()
        assert body["url"].endswith("playlist.m3u8")
        assert body["is_direct"] is True
        assert body["drm"] is None
        assert body["expires_at"].startswith("2026-11-29T12:02")

    assert client.app.state.adapter.play_calls == 1


def test_resolve_answers_with_a_trace_of_the_attempts(client: TestClient) -> None:
    """§9.3: the resolve answer carries ``trace.attempts`` — empty on a fresh click."""
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert body["trace"] == {"attempts": []}


def test_the_trace_names_the_rungs_tried_without_an_address() -> None:
    """§9.3, §9.2b.8: after a dead route is reported, resolve and playback/failed name its rung.

    The attempt's own address is runtime data and never survives in the trace; a tunnel attempt
    keeps the egress country §9.2b.9 asks for and drops the endpoint's digest.
    """
    client = deep_pool_client(depth=0)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    via = next(method["via"] for method in body["methods"] if method["kind"] == "relay-proxy")
    assert "203.0.113." in via  # the method label itself carries the route the player echoes back

    answer = client.post(
        "/v1/playback/failed",
        json={
            "source": "stub",
            "id": "v1",
            "tried": ["direct", via, "relay-vpn:KR:9fe041cc"],
        },
        headers=auth(),
    ).json()
    assert answer["trace"] == {
        "attempts": [
            {"rung": "direct", "outcome": "failed"},
            {"rung": "relay-proxy:sticky", "outcome": "failed"},
            {"rung": "relay-vpn", "country": "KR", "outcome": "failed"},
        ]
    }
    assert "203.0.113." not in str(answer["trace"])

    again = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert again["trace"]["attempts"] == answer["trace"]["attempts"]


def test_resolve_names_a_proved_route_and_drops_a_refused_direct() -> None:
    # The box's media edge answers this network with 403 on a direct fetch: that is an answer, so
    # the probe learns it before the ways are named, and direct is not offered again for the host.
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    pool = ProxyPool(limit=10)
    pool.add_many([ProxyCandidate(address="203.0.113.9:3128", source="list")])

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            if proxy is None:
                return MediaResponse(403, {}, io.BytesIO(b"no"))
            return MediaResponse(206, {}, io.BytesIO(b"#EXTM3U\n"))

        return transport

    router = ProxyRouter(pool, attempts=4, transport_for=transport_for)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, router=router)
    body = (
        TestClient(app)
        .post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
        .json()
    )
    ways = body["methods"]
    first = ways[0]["proxy"]
    assert (first["host"], first["port"], first["type"]) == ("203.0.113.9", 3128, "http")
    assert all(way["via"] != "direct" for way in ways)
    assert len({(way.get("proxy") or {}).get("host") for way in ways}) == len(ways)


def test_a_host_that_refused_this_network_is_not_offered_our_own_relay() -> None:
    # The probe proved the media host refuses this network directly. The relay on our own egress
    # would answer exactly the same 403, so it must not be the first way the player is handed:
    # spending the start window on a refusal is the "unable to play, then it starts" delay.
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    pool = ProxyPool(limit=10)
    pool.add_many([ProxyCandidate(address="203.0.113.9:3128", source="list")])

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            if proxy is None:
                return MediaResponse(403, {}, io.BytesIO(b"no"))
            return MediaResponse(206, {}, io.BytesIO(b"#EXTM3U\n"))

        return transport

    def relay_fetch(proxy: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body: bytes | None, timeout: int):
            return MediaResponse(403, {}, io.BytesIO(b"no"))

        return fetch

    router = ProxyRouter(pool, attempts=4, transport_for=transport_for)
    relay = RelayEngine(fetch_for=relay_fetch)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(
        settings, storage, {adapter.name: adapter}, http, poller, router=router, relay=relay
    )
    body = (
        TestClient(app)
        .post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
        .json()
    )
    kinds = [way["kind"] for way in body["methods"]]
    assert "relay" not in kinds
    assert "relay-proxy" in kinds


def test_a_route_label_names_its_address_in_both_shapes() -> None:
    assert _address_in_label("proxy:203.0.113.9:3128") == "203.0.113.9:3128"
    assert _address_in_label("relay-proxy:pool 203.0.113.9:3128") == "203.0.113.9:3128"
    assert _address_in_label("relay") == ""
    assert _address_in_label("direct") == ""


def test_resolve_refuses_instead_of_naming_routes_it_could_not_prove() -> None:
    # Observed on the test box: the source refused this network directly and every pool proxy the
    # answer named was already dead, so the player paid eight timeouts before the error. A route
    # that cannot be proved is not a way to play: the click is answered with a refusal instead.
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    pool = ProxyPool(limit=10)
    pool.add_many([ProxyCandidate(address="203.0.113.9:3128", source="list")])

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            page = b"<html><body>Domain suspended or not configured</body></html>"
            return MediaResponse(403, {}, io.BytesIO(page))

        return transport

    router = ProxyRouter(pool, attempts=4, transport_for=transport_for)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, router=router)
    response = TestClient(app).post(
        "/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()
    )
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert "route" in response.json()["detail"]
    # §9.2b.8: the source's answer is named, but the route address that carried it is not.
    assert "the source's own CDN says" in response.json()["detail"]
    assert "203.0.113.9" not in response.json()["detail"]


def test_an_exhausted_click_asks_the_source_for_another_player_once() -> None:
    """A source that picks one of several players may name one that no longer exists.

    Rung (h) of the ladder: when the address at hand has no route left, the item is asked of the
    source once more, and the new media address is probed like any other. Observed live on
    2026-12-04: two loads of the same program page named two players, and the first one's pull zone
    had been suspended.
    """

    class Rotating(StubAdapter):
        def resolve(self, item: ContentItem) -> ResolvedStream:
            self.play_calls += 1
            host = "dead.invalid" if self.play_calls == 1 else "live.invalid"
            return ResolvedStream(
                url=f"https://{host}/a/b/playlist.m3u8",
                headers={"Referer": "https://source.invalid/"},
                is_direct=True,
            )

    storage = Storage(":memory:")
    adapter = Rotating()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    pool = ProxyPool(limit=10)
    seen: list[str] = []

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            seen.append(url)
            return MediaResponse(403, {}, io.BytesIO(b"no"))

        return transport

    router = ProxyRouter(pool, attempts=2, transport_for=transport_for)
    settings = Settings(adapters=(adapter.name,))
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, router=router)
    response = TestClient(app).post(
        "/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()
    )
    # The click is refused only after the source was asked for a second player…
    assert adapter.play_calls == 2
    assert response.status_code == 503
    # …and that player's address was probed like any other way to play.
    assert any("live.invalid" in url for url in seen)


class AlternativeAdapter(StubAdapter):
    """A source that publishes several equivalent media addresses for one item."""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        base = ResolvedStream(
            url="https://cdn-a.invalid/v/master.m3u8",
            headers={"Referer": "https://source.invalid/"},
            is_direct=True,
        )
        alternatives = tuple(
            ResolvedStream(
                url=url,
                headers={"Referer": "https://source.invalid/"},
                is_direct=True,
                via=f"alternative:{kind}",
            )
            for kind, url in (
                ("manifest", "https://cdn-a.invalid/v/master.mpd"),
                ("rendition", "https://cdn-a.invalid/v/720/index.m3u8"),
                ("mirror", "https://cdn-b.invalid/v/master.m3u8"),
                ("player", "https://player.invalid/embed.m3u8"),
                ("ipv6", "https://[2001:db8::1]/v/master.m3u8"),
                ("tls", "https://cdn-a.invalid/v/tls.m3u8"),
            )
        )
        return replace(base, alternatives=alternatives)


def test_rung_h_offers_every_source_alternative_in_order_through_one_path() -> None:
    storage = Storage(":memory:")
    adapter = AlternativeAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    relay = RelayEngine(
        fetch_for=lambda proxy, verify: (
            lambda url, headers, method, body, timeout: MediaResponse(403, {}, io.BytesIO(b"no"))
        )
    )
    app = create_app(
        Settings(adapters=(adapter.name,)),
        storage,
        {adapter.name: adapter},
        http,
        poller,
        relay=relay,
    )
    client = TestClient(app)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    methods = body["methods"]
    direct_alts = [m for m in methods if str(m["label"]).startswith("alt:")]
    relay_alts = [m for m in methods if m["kind"] == "relay-alt"]
    kinds = [str(m["label"]).split(":")[1] for m in direct_alts]
    assert kinds == ["manifest", "rendition", "mirror", "player", "ipv6", "tls"]
    assert [str(m["label"]).split(":")[1] for m in relay_alts] == kinds
    assert all(m["url"] != body["url"] for m in direct_alts)
    assert "relay-alt:mirror:" in " ".join(m["label"] for m in relay_alts)

    dead = direct_alts[0]["label"]
    failed = client.post(
        "/v1/playback/failed",
        json={"source": "stub", "id": "v1", "tried": [dead]},
        headers=auth(),
    ).json()
    remaining = [m["label"] for m in failed["methods"] if str(m["label"]).startswith("alt:")]
    assert dead not in remaining
    assert failed["trace"]["attempts"][0] == {"rung": "alt:manifest", "outcome": "failed"}


class SwitchedOffAdapter(StubAdapter):
    """A source whose own media account is off: every address it names reads the same refusal."""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return ResolvedStream(
            url="https://dead.invalid/a/b/playlist.m3u8",
            headers={"Referer": "https://source.invalid/"},
            is_direct=True,
        )


class CarryingAdapter(StubAdapter):
    """Another enabled source carrying the same shows, on a media host that answers."""

    name = "twin"

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return [
            replace(item, source=self.name, source_id="t" + item.source_id)
            for item in super().fetch_listing(category)
        ]

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return ResolvedStream(
            url="https://live.invalid/t/playlist.m3u8",
            headers={},
            is_direct=True,
        )


def switched_off_client() -> TestClient:
    storage = Storage(":memory:")
    adapters = {"stub": SwitchedOffAdapter(), "twin": CarryingAdapter()}
    for adapter in adapters.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, adapters, http)
    for name in adapters:
        poller.poll(name)

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            if "live.invalid" in url:
                body = b"#EXTM3U\n#EXT-X-VERSION:3\n"
                return MediaResponse(
                    200, {"Content-Type": "application/vnd.apple.mpegurl"}, io.BytesIO(body)
                )
            return MediaResponse(403, {}, io.BytesIO(b"no"))

        return transport

    router = ProxyRouter(ProxyPool(limit=10), attempts=2, transport_for=transport_for)
    settings = Settings(adapters=tuple(adapters))
    app = create_app(settings, storage, adapters, http, poller, router=router)
    return TestClient(app)


def test_the_last_rung_plays_the_same_title_from_another_source() -> None:
    """Rung (i): a source whose own lanes are spent is answered with the same title elsewhere.

    The counterpart episode is picked by number (both catalogues number it), the carrier's own
    ladder answers the click, and the answer names the source that plays so the client can say so.
    """
    client = switched_off_client()
    answer = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
    assert answer.status_code == 200
    body = answer.json()
    assert body["source"] == "twin"
    assert body["id"] == "tv1"
    assert body["source_name"] == "twin"
    assert body["methods"][0]["kind"] == "direct"
    assert body["methods"][0]["url"].startswith("https://live.invalid/")


class SuspendedAdapter(StubAdapter):
    """A source whose media account is off: its CDN answers every address with the same page."""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return ResolvedStream(
            url="https://suspended.invalid/a/b/playlist.m3u8",
            headers={"Referer": "https://source.invalid/"},
            is_direct=True,
        )


def suspended_client() -> TestClient:
    storage = Storage(":memory:")
    adapters = {"stub": SuspendedAdapter(), "twin": CarryingAdapter()}
    for adapter in adapters.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, adapters, http)
    for name in adapters:
        poller.poll(name)
    pool = ProxyPool(limit=10)
    pool.add_many([ProxyCandidate(address="203.0.113.9:3128", source="list")])
    pool.note_success("203.0.113.9:3128", "suspended.invalid")

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            if "live.invalid" in url:
                body = b"#EXTM3U\n#EXT-X-VERSION:3\n"
                return MediaResponse(
                    200, {"Content-Type": "application/vnd.apple.mpegurl"}, io.BytesIO(body)
                )
            page = b"<html><body>Domain suspended or not configured</body></html>"
            return MediaResponse(403, {}, io.BytesIO(page))

        return transport

    def relay_fetch(proxy: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body: bytes | None, timeout: int):
            return MediaResponse(403, {}, io.BytesIO(b"no"))

        return fetch

    router = ProxyRouter(pool, attempts=2, transport_for=transport_for)
    relay = RelayEngine(fetch_for=relay_fetch)
    settings = Settings(adapters=tuple(adapters))
    app = create_app(settings, storage, adapters, http, poller, router=router, relay=relay)
    return TestClient(app)


def test_a_suspended_page_does_not_take_the_carrier_rung_first() -> None:
    """A CDN page saying the domain is off is named, never a verdict on its own (§9.2b.9, §18).

    The same page is not served everywhere, so the click still walks the source's own ladder first —
    here the pool route the router knows — and the last-resort carrier is asked only once those
    rungs are spent.
    """
    client = suspended_client()
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert body["source"] == "stub"
    assert body["methods"], "the source's own ladder must be offered before the last resort"
    tried: list[str] = []
    for method in body["methods"]:
        tried.append(method["via"] if method.get("via") else method["kind"])
    answer = client.post(
        "/v1/playback/failed",
        json={"source": "stub", "id": "v1", "tried": tried},
        headers=auth(),
    ).json()
    assert answer["source"] == "twin"
    assert answer["source_name"] == "twin"
    assert answer["methods"][0]["kind"] == "direct"
    assert answer["methods"][0]["url"].startswith("https://live.invalid/")


class PoolVpn:
    """A tunnel pool that can name endpoints without touching a socket."""

    enabled = True
    up = False

    def __init__(self, proposals: list[dict]) -> None:
        self._proposals = proposals

    def proposals(self, host: str | None = None) -> list[dict]:
        return list(self._proposals)


def deep_pool_client(depth: int | None = None, *, vpn: object | None = None) -> TestClient:
    """The suspended lane with a pool deep enough that the ladder could rotate for ever."""
    storage = Storage(":memory:")
    adapters = {"stub": SuspendedAdapter(), "twin": CarryingAdapter()}
    for adapter in adapters.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, adapters, http)
    for name in adapters:
        poller.poll(name)
    pool = ProxyPool(limit=20)
    pool.add_many(
        [ProxyCandidate(address=f"203.0.113.{index}:3128", source="list") for index in range(9, 19)]
    )
    # Handed routes require a recent proof for this exact host (§9.2b.1): seed one per candidate
    # so the depth tests still exercise a full proved ladder.
    for index in range(9, 19):
        pool.note_success(f"203.0.113.{index}:3128", "suspended.invalid")

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            if "live.invalid" in url or proxy is not None:
                body = b"#EXTM3U\n#EXT-X-VERSION:3\n"
                return MediaResponse(
                    200, {"Content-Type": "application/vnd.apple.mpegurl"}, io.BytesIO(body)
                )
            return MediaResponse(403, {}, io.BytesIO(b"<html><body>Domain suspended</body></html>"))

        return transport

    def relay_fetch(proxy: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body: bytes | None, timeout: int):
            return MediaResponse(403, {}, io.BytesIO(b"no"))

        return fetch

    router = ProxyRouter(pool, attempts=10, transport_for=transport_for)
    relay = RelayEngine(fetch_for=relay_fetch)
    settings = (
        Settings(adapters=tuple(adapters))
        if depth is None
        else Settings(adapters=tuple(adapters), ladder_depth=depth)
    )
    app = create_app(settings, storage, adapters, http, poller, router=router, relay=relay, vpn=vpn)
    return TestClient(app)


def test_a_click_is_handed_no_more_routes_than_its_depth() -> None:
    """§9.2b.1: the ladder escalates, but one click cannot be rotated through the pool for ever.

    A host that refuses every address answers the next one just as fast. Past the configured depth
    the answer stops naming fresh addresses and moves to the rung that is left — another source
    carrying the same title — with the trace of what was tried.
    """
    client = deep_pool_client(depth=3)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert len(body["methods"]) == 3
    tried = [method["via"] for method in body["methods"]]
    answer = client.post(
        "/v1/playback/failed",
        json={"source": "stub", "id": "v1", "tried": tried},
        headers=auth(),
    ).json()
    assert answer["source"] == "twin"
    assert answer["methods"][0]["url"].startswith("https://live.invalid/")


def test_a_click_with_no_depth_is_never_cut_short() -> None:
    """Depth zero is the operator's own choice: the whole ordered ladder is offered."""
    client = deep_pool_client(depth=0)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert len(body["methods"]) > 3


def test_the_default_depth_still_reaches_the_relay_vpn_ways() -> None:
    """A full proxy plan must not truncate the VPN rung that comes after it (§9.2b.1, §9.2b.4)."""
    vpn = PoolVpn(
        [
            {"endpoint": "198.51.100.20:443", "country": "JP"},
            {"endpoint": "198.51.100.21:443", "country": "NL"},
            {"endpoint": "198.51.100.22:443", "country": "US"},
        ]
    )
    client = deep_pool_client(vpn=vpn)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    kinds = [method["kind"] for method in body["methods"]]
    assert kinds.count("relay-proxy") == 10
    assert kinds.count("relay-vpn") == 3
    assert len(body["methods"]) == 15


def test_a_rescued_click_is_never_handed_back_to_the_source_that_failed() -> None:
    """Two dead lanes cannot ping-pong: the origin named by the client is refused as a carrier."""
    client = switched_off_client()
    rescued = client.post(
        "/v1/playback/failed",
        json={"source": "stub", "id": "v1", "method_tried": "direct"},
        headers=auth(),
    ).json()
    assert rescued["source"] == "twin"
    again = client.post(
        "/v1/playback/failed",
        json={
            "source": "twin",
            "id": "tv1",
            "method_tried": "direct",
            "origin_source": "stub",
        },
        headers=auth(),
    ).json()
    assert again["exhausted"] is True


def test_a_spent_ladder_leaves_a_diagnostic_without_an_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """§9.2b.9: the exhausted click is diagnosed — host, rungs, the source's answer — and §9.2b.8
    keeps the route addresses out of it, in the counters as well as in the log line."""
    storage = Storage(":memory:")
    adapters = {"stub": StubAdapter()}
    for adapter in adapters.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, adapters, http)
    poller.poll("stub")

    def transport_for(proxy: str | None, verify_tls: bool):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            page = b"<html><body>Domain suspended or not configured</body></html>"
            return MediaResponse(403, {}, io.BytesIO(page))

        return transport

    pool = ProxyPool(limit=20)
    pool.admit(
        [ProxyCandidate("203.0.113.9:8080", "test"), ProxyCandidate("198.51.100.4:1080", "test")]
    )
    router = ProxyRouter(pool, attempts=2, transport_for=transport_for)
    # Our own egress already refused this host, so the plan starts at the pool: the verdict it
    # records carries the pool route's address until the answer is scrubbed below.
    router.note_direct_refusal("media.invalid")
    settings = Settings(adapters=tuple(adapters))
    app = create_app(settings, storage, adapters, http, poller, router=router)
    client = TestClient(app)

    # The click's own methods are reported dead, one of them a pool route with its address in it.
    tried = ["direct", "relay", "relay-proxy:pool 203.0.113.9:8080"]
    with caplog.at_level(logging.INFO, logger="krstream.api"):
        answer = client.post(
            "/v1/playback/failed",
            json={"source": "stub", "id": "v1", "tried": tried},
            headers=auth(),
        ).json()
    assert answer["exhausted"] is True
    # §9.2b.1, §9.3: the exhausted click answers with the complete attempt trace, no address in it.
    assert answer["trace"] == {
        "attempts": [
            {"rung": "direct", "outcome": "failed"},
            {"rung": "relay", "outcome": "failed"},
            {"rung": "relay-proxy:pool", "outcome": "failed"},
        ]
    }
    # §9.2b.8: the refusal answer names the source's own verdict, never the route address.
    assert "the source's own CDN says" in answer["reason"]
    assert "<route>" in answer["reason"]
    assert "203.0.113.9" not in answer["reason"]
    assert "198.51.100.4" not in answer["reason"]

    stats = client.get("/v1/stats", headers=auth()).json()
    report = stats["exhausted"]
    assert report["count"] == 1
    assert report["last"]["host"] == "media.invalid"
    assert report["last"]["tried"] == 3
    assert set(report["last"]["rungs"]) == {"direct", "relay", "relay-proxy:pool"}
    assert "203.0.113.9" not in str(stats)
    assert "198.51.100.4" not in str(stats)
    spent = [
        record.getMessage() for record in caplog.records if "ladder spent" in record.getMessage()
    ]
    assert spent, "an exhausted ladder must say so in the log"
    assert "media.invalid" in spent[-1]
    assert "203.0.113.9" not in spent[-1]


def test_the_sources_answer_keeps_its_words_and_loses_its_address() -> None:
    """§9.2b.8: the rung's verdict may say "pool: HTTP 403 domain suspended" — never which address.

    The router names the route that answered while a click is decided, and that name carries the
    proxy's address. The diagnostic is not that place: it keeps the source's own answer, redacted of
    every address, because `/v1/stats` may never carry an endpoint.
    """
    entry = LadderDiagnostics().record(
        source="stub",
        item="v1",
        host="media.invalid",
        tried=["relay-proxy:pool 203.0.113.9:8080", "relay-vpn:KR:9fe041cc"],
        reason="pool 203.0.113.9:8080: HTTP 403 the source's own CDN says its domain is suspended",
    )
    assert "<route>" in str(entry["reason"])
    assert "203.0.113.9" not in str(entry)
    assert "the source's own CDN says its domain is suspended" in str(entry["reason"])
    assert set(entry["rungs"]) == {"relay-proxy:pool", "relay-vpn:KR"}  # classes, no digest
    named = LadderDiagnostics().record(
        source="stub",
        item="v1",
        host="media.invalid",
        tried=["relay-proxy:pool pool.example.net:8080"],
        reason="pool pool.example.net:8080: HTTP 403 refused",
    )
    assert "pool.example.net" not in str(named)
    assert "HTTP 403 refused" in str(named["reason"])


def test_resolve_unknown_item_is_a_404(client: TestClient) -> None:
    response = client.post("/v1/resolve", json={"source": "stub", "id": "missing"}, headers=auth())
    assert response.status_code == 404


def test_resolve_unknown_source_is_a_404(client: TestClient) -> None:
    response = client.post("/v1/resolve", json={"source": "nope", "id": "v1"}, headers=auth())
    assert response.status_code == 404


def test_stats_reports_the_last_poll(client: TestClient) -> None:
    body = client.get("/v1/stats", headers=auth()).json()
    assert body["items"] == 2
    assert body["polls"]["stub"]["new"] == 2
    assert body["db_bytes"] >= 0


class TwinAdapter(StubAdapter):
    """A second source carrying the same shows under its own ids."""

    name = "twin"

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return [
            replace(item, source=self.name, source_id="t" + item.source_id)
            for item in super().fetch_listing(category)
        ]


def two_source_client(twin: type[StubAdapter] = TwinAdapter) -> TestClient:
    storage = Storage(":memory:")
    adapters = {StubAdapter().name: StubAdapter(), twin().name: twin()}
    for adapter in adapters.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, adapters, http)
    for name in adapters:
        poller.poll(name)
    settings = Settings(adapters=tuple(adapters))
    app = create_app(settings, storage, adapters, http, poller)
    return TestClient(app)


def test_a_row_from_a_mixed_screen_names_the_other_sources_that_carry_it() -> None:
    """The chooser asks one question per row: where else is this? The answer travels with the row."""
    client = two_source_client()
    body = client.get("/v1/news", headers=auth()).json()
    by_source = {row["source"]: row for row in body["items"] if row["title"] == "테이블의 주인"}
    assert by_source["stub"]["also_on"] == [
        {
            "source": "twin",
            "display_name": "twin",
            "series_id": series_key("twin", "테이블의 주인"),
        }
    ]
    assert by_source["twin"]["also_on"] == [
        {
            "source": "stub",
            "display_name": "stub",
            "series_id": series_key("stub", "테이블의 주인"),
        }
    ]


def test_a_series_page_carries_the_same_answer_per_row() -> None:
    client = two_source_client()
    rows = client.get("/v1/series", headers=auth()).json()["series"]
    stub = next(row for row in rows if row["source"] == "stub" and row["title"] == "테이블의 주인")
    assert stub["also_on"] == [
        {
            "source": "twin",
            "display_name": "twin",
            "series_id": series_key("twin", "테이블의 주인"),
        }
    ]


class YearSuffixedTwinAdapter(TwinAdapter):
    """A source that spells each title with the year it appends to it."""

    name = "yeartwin"

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return [
            replace(
                item,
                title=f"{item.title} (2026)",
                series_title=f"{item.series_title} (2026)",
            )
            for item in super().fetch_listing(category)
        ]


def test_a_trailing_year_does_not_hide_the_other_source() -> None:
    """One show, two spellings that differ only by the year: the chooser must still name both."""
    client = two_source_client(YearSuffixedTwinAdapter)
    rows = client.get("/v1/news", headers=auth()).json()["items"]
    stub = next(row for row in rows if row["source"] == "stub" and row["title"] == "테이블의 주인")
    assert [entry["source"] for entry in stub["also_on"]] == ["yeartwin"]


def test_match_key_folds_case_spacing_and_a_trailing_year() -> None:
    assert match_key("파이널 테이블 (2026)") == match_key("파이널 테이블")
    assert match_key("Dark Moon [2024]") == match_key("  dark   moon ")
    assert match_key("파이널 테이블 2026") == match_key("파이널 테이블")
    # Korean spacing is optional: the two spellings name one show, and so does one series row.
    assert match_key("아는 형님") == match_key("아는형님")
    assert series_key("dotoritv", "아는 형님") == series_key("dotoritv", "아는형님")
    # A year that is the whole name stays; a different season is a different show.
    assert match_key("1987") == "1987"
    assert match_key("아케인 시즌 2") != match_key("아케인 시즌 3")


def test_search_hits_carry_where_else_the_title_is_found() -> None:
    client = two_source_client()
    hits = client.get("/v1/search", params={"q": "테이블"}, headers=auth()).json()["items"]
    assert hits
    stub = next(row for row in hits if row["source"] == "stub")
    assert [entry["source"] for entry in stub["also_on"]] == ["twin"]


def test_a_source_the_service_no_longer_feeds_is_not_offered_in_a_menu() -> None:
    """Rows from a retired adapter stay in the catalogue; they must not become a dead menu entry."""
    storage = Storage(":memory:")
    kept, retired = StubAdapter(), TwinAdapter()
    polled = {kept.name: kept, retired.name: retired}
    for adapter in polled.values():
        storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, polled, http)
    for name in polled:
        poller.poll(name)
    app = create_app(Settings(adapters=(kept.name,)), storage, {kept.name: kept}, http, poller)
    client = TestClient(app)

    news = client.get("/v1/news", headers=auth()).json()
    assert {row["source"] for row in news["items"]} == {kept.name}
    stub = next(row for row in news["items"] if row["title"] == "테이블의 주인")
    assert stub["also_on"] == []

    series = client.get("/v1/series", headers=auth()).json()["series"]
    assert {row["source"] for row in series} == {kept.name}

    hits = client.get("/v1/search", params={"q": "테이블"}, headers=auth()).json()["items"]
    assert {row["source"] for row in hits} == {kept.name}
    stub_hit = next(row for row in hits if row["source"] == kept.name)
    assert [entry["source"] for entry in stub_hit["sources"]] == [kept.name]


def test_the_web_interface_is_hidden_from_the_public_entry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """§16.4: `/web` answers 404 through the public entry, and normally on the LAN."""
    outside = client_from(("8.8.8.8", 51234))
    with caplog.at_level(logging.INFO, logger="krstream.api"):
        hidden = outside.get("/web/login")
    assert hidden.status_code == 404
    assert "Sign in" not in hidden.text
    assert "set-cookie" not in {key.lower() for key in hidden.headers}
    # The refusal is logged, redacted (§16.4): the route we answered 404 on, nothing else.
    lines = [
        record.getMessage()
        for record in caplog.records
        if "refused a web-interface" in record.getMessage()
    ]
    assert lines == ["public entry: refused a web-interface request for /web/login with 404"]

    lan = client_from(("fd00::21", 51234))
    page = lan.get("/web/login")
    assert page.status_code == 200
    assert "Sign in" in page.text


def test_a_trusted_proxy_that_forgets_the_client_header_buys_no_lan_rights() -> None:
    """§16.2: an unknown origin behind the named proxy is public, never LAN (fail closed)."""
    behind_proxy = client_from(("fd00::5", 40000), trusted_proxies=("fd00::5/128",))
    # The proxy terminates TLS and says nothing about who its client was.
    assert behind_proxy.get("/web/login").status_code == 404
    assert behind_proxy.get("/v1/categories", headers=auth()).status_code == 403


def test_a_trusted_proxy_relays_the_real_caller_and_the_rule_still_holds() -> None:
    """Forwarded values count from the named proxy; a public caller behind it stays public."""
    behind_proxy = client_from(("fd00::5", 40000), trusted_proxies=("fd00::5/128",))
    proxied = {"X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": "https"}
    assert behind_proxy.get("/v1/categories", headers=proxied).status_code == 401
    assert behind_proxy.get("/v1/categories", headers={**proxied, **auth()}).status_code == 403
    assert behind_proxy.get("/web/login", headers=proxied).status_code == 404
    report = behind_proxy.get(
        "/v1/health",
        headers={**proxied, "X-Api-Key": behind_proxy.app.state.auth.create_api_key(1)},
    ).json()
    assert report["entry_point"]["proxied"] is True
    assert report["entry_point"]["public"] is True


class _DirectOnlyRouter:
    """A router that proved our own egress answers this host, with no proxy in the plan."""

    enabled = False

    def plan(self, host: str) -> list[Route]:
        return [Route("direct")]

    def handoff(self, host: str, url: str, headers: dict) -> Route:
        return Route("direct")

    def tls_relaxed(self, host: str) -> bool:
        return False

    def refusal(self, host: str) -> str | None:
        return None

    def note_outcome(self, host: str, address: str | None, *, ok: bool) -> None:
        return None


def test_a_starved_direct_route_still_falls_through_to_the_relay() -> None:
    """A direct route the player reported starving is a ladder input, not a dead end (§9.2b.1).

    The finder's plan still holds our own egress (direct answered the probe), so the relay on that
    egress must remain the next rung even though the direct label is filtered out by the failure.
    """
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    relay = RelayEngine(fetch_for=lambda proxy, verify: None)  # type: ignore[arg-type]
    app = create_app(
        Settings(adapters=(adapter.name,)),
        storage,
        {adapter.name: adapter},
        http,
        poller,
        router=_DirectOnlyRouter(),  # type: ignore[arg-type]
        relay=relay,
    )
    client = TestClient(app)
    first = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    assert [method["kind"] for method in first["methods"][:2]] == ["direct", "relay"]

    answer = client.post(
        "/v1/playback/failed",
        json={
            "source": "stub",
            "id": "v1",
            "method_tried": "direct",
            "error": "route stopped carrying the stream",
        },
        headers=auth(),
    ).json()

    kinds = [method["kind"] for method in answer["methods"]]
    assert answer["exhausted"] is False
    assert "direct" not in kinds, "the player already reported direct dead for this item"
    assert kinds and kinds[0] == "relay", "our own egress is still the next rung"
