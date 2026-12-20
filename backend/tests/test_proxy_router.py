"""The router: the ladder, the fallback that follows a failure, and what the API shows of it.

Offline throughout: every transport is a stub and every address is a documentation address.
"""

from __future__ import annotations

import base64
import io
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from krstream.adapters.base import SourceAdapter
from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.mediaproxy import MediaProxyError, MediaResponse
from krstream.models import Category, ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.proxypool import ProxyCandidate, ProxyPool
from krstream.proxyrouter import ProxyRouter, Route
from krstream.storage import Storage

TOKEN = "x" * 24
HOST = "e8.source.invalid"
MEDIA_URL = f"https://{HOST}/A/20261130/TITLE_91.mp4/playlist.m3u8"
PROXY_A = "203.0.113.7:8080"
PROXY_B = "203.0.113.8:3128"
STATIC = "http://proxy.invalid:3128"


class Wire:
    """Every transport the router may ask for, and what each route answers."""

    def __init__(self) -> None:
        self.routes: dict[str | None, object] = {}
        # An answer for one (route, verification) pair, when the certificate is what decides.
        self.tls_routes: dict[tuple[str | None, bool], object] = {}
        self.calls: list[str | None] = []
        self.verified: list[bool] = []
        # Every body handed to the router, so a test can check which answers were let go.
        self.served: list[tuple[str | None, io.BytesIO]] = []

    def transport_for(self, proxy: str | None, verify_tls: bool = True):
        def transport(url: str, headers: dict, timeout: int) -> MediaResponse:
            self.calls.append(proxy)
            self.verified.append(verify_tls)
            answer = self.tls_routes.get((proxy, verify_tls), self.routes.get(proxy))
            if isinstance(answer, list):  # a sequence of answers, one per call
                answer = answer.pop(0) if len(answer) > 1 else answer[0]
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, MediaResponse):
                return answer
            status, headers_out, body = answer if answer is not None else (403, {}, b"")
            buffer = io.BytesIO(body)
            if status < 400:
                self.served.append((proxy, buffer))
            return MediaResponse(status, headers_out, buffer)

        return transport


class StallingBody:
    """A refusal whose body never arrives: the socket times out while the reader waits."""

    def __init__(self) -> None:
        self.closed = False

    def read(self, limit: int = -1) -> bytes:
        raise TimeoutError("The read operation timed out")

    def close(self) -> None:
        self.closed = True


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def build(
    *addresses: str,
    static: str | None = None,
    attempts: int = 6,
    tls_verify: str = "auto",
    parallel: int = 3,
):
    clock = Clock()
    pool = ProxyPool(limit=50, ban_failures=3, clock=clock)
    pool.add_many(ProxyCandidate(address=address, source="list") for address in addresses)
    wire = Wire()
    router = ProxyRouter(
        pool,
        static_proxy=static,
        attempts=attempts,
        tls_verify=tls_verify,
        parallel=parallel,
        transport_for=wire.transport_for,
        clock=clock,
    )
    return router, pool, wire, clock


# What a media edge with an expired certificate says when it is verified, verbatim from the wire.
CERTIFICATE_REJECTED = MediaProxyError(
    "media fetch failed: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
    "certificate has expired (_ssl.c:1011)"
)


# -- the plan ---------------------------------------------------------------


def test_the_ladder_starts_direct_then_the_static_proxy_then_the_sticky_then_the_pool() -> None:
    router, pool, _, _ = build(PROXY_A, PROXY_B, static=STATIC)
    pool.note_success(PROXY_B, HOST, 90)
    plan = [route.describe() for route in router.plan(HOST)]
    assert plan[0] == "direct"
    assert plan[1] == "static proxy.invalid:3128"
    assert plan[2] == f"sticky {PROXY_B}"
    assert f"pool {PROXY_A}" in plan
    assert len(plan) == len(set(plan))


def test_handed_names_only_the_explicit_and_recently_proved_routes() -> None:
    """A ranked pool candidate nobody proved is not handed to a client (§9.2b.1)."""
    router, pool, _, _ = build(PROXY_A, PROXY_B, static=STATIC)
    pool.note_success(PROXY_B, HOST, 90)
    handed = [route.describe() for route in router.handed(HOST)]
    assert handed == ["static proxy.invalid:3128", f"sticky {PROXY_B}"]
    assert f"pool {PROXY_A}" not in handed


def test_a_socks_candidate_is_dialled_in_its_own_scheme_and_never_handed_to_the_player() -> None:
    """Most free exits speak SOCKS, and a player's proxy settings speak HTTP: the relay dials it."""
    router, pool, wire, _ = build(parallel=1)
    pool.add_many([ProxyCandidate(address=PROXY_A, source="list", scheme="socks5")])
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"socks5://{PROXY_A}"] = (200, {}, b"playlist")

    response = router.fetch(MEDIA_URL, {})

    assert response.read() == b"playlist"
    assert wire.calls == [None, f"socks5://{PROXY_A}"]
    route = next(route for route in router.plan(HOST) if route.address == PROXY_A)
    assert route.scheme == "socks5"
    assert route.proxy == f"socks5://{PROXY_A}"
    assert route.hint() is None  # a player cannot be told to run a SOCKS proxy


def test_a_route_identity_includes_its_protocol() -> None:
    assert Route("pool", PROXY_A, "socks5").key != Route("pool", PROXY_A).key
    assert Route("pool", PROXY_A).proxy == f"http://{PROXY_A}"


def test_a_refused_direct_request_is_skipped_for_that_host_afterwards() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"ok")
    router.fetch(MEDIA_URL, {})
    assert [route.label for route in router.plan(HOST)][0] != "direct"
    assert HOST in router.stats()["direct_refused"]


def test_a_refusal_whose_body_stalls_is_a_failed_route_not_a_dead_click() -> None:
    """A proxy that answers ``503`` and then never sends the body must not abort the request."""
    router, pool, wire, _ = build(PROXY_A, parallel=1)
    stalled = StallingBody()
    wire.routes[None] = MediaResponse(503, {}, stalled)
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"media")

    response = router.fetch(MEDIA_URL, {})

    assert response.read() == b"media"
    assert stalled.closed  # the route that stalled was let go, not left open
    assert pool.host_memory(PROXY_A, HOST).successes == 1


# -- the fallback -----------------------------------------------------------


def test_the_same_request_moves_to_the_next_route_until_one_answers() -> None:
    # one at a time, so the ladder is the observed order; hedging has its own tests below
    router, pool, wire, _ = build(PROXY_A, PROXY_B, parallel=1)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (502, {}, b"")
    wire.routes[f"http://{PROXY_B}"] = (200, {"x": "1"}, b"playlist")

    response = router.fetch(MEDIA_URL, {"Referer": "https://source.invalid/"})
    assert response.status == 200
    assert response.read() == b"playlist"
    assert wire.calls == [None, f"http://{PROXY_A}", f"http://{PROXY_B}"]

    # the failure counted against A for this host, the success made B the sticky route
    assert pool.host_memory(PROXY_A, HOST).failures == 1
    assert pool.host_memory(PROXY_B, HOST).successes == 1
    sticky = pool.sticky(HOST)
    assert sticky is not None and sticky.address == PROXY_B


def test_a_host_that_has_a_working_route_is_served_by_it_without_walking_the_ladder() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"first")
    router.fetch(MEDIA_URL, {})
    wire.calls.clear()
    response = router.fetch(MEDIA_URL, {})
    assert response.read() == b"first"
    assert wire.calls == [f"http://{PROXY_B}"]  # the fast path: one attempt, the same route


def test_a_sticky_route_that_stalls_is_asked_again_before_the_ladder_moves_on() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"a")
    router.fetch(MEDIA_URL, {})  # A answers, and becomes the route this host is bound to
    wire.calls.clear()
    wire.routes[f"http://{PROXY_A}"] = [MediaProxyError("timed out"), (200, {}, b"again")]

    assert router.fetch(MEDIA_URL, {}).read() == b"again"
    # the stall was retried on the same route: a session bound to one exit address is not handed
    # to a proxy the source will refuse
    assert wire.calls == [f"http://{PROXY_A}", f"http://{PROXY_A}"]
    # and the retry that settled the request is the one that counts
    assert pool.host_memory(PROXY_A, HOST).failures == 0


def test_a_sticky_route_that_dies_falls_back_to_the_next_proxy() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"a")
    router.fetch(MEDIA_URL, {})
    router.fetch(MEDIA_URL, {})  # A is now the fast path
    wire.routes[f"http://{PROXY_A}"] = MediaProxyError("connection reset")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"b")
    response = router.fetch(MEDIA_URL, {})
    assert response.read() == b"b"
    assert pool.host_memory(PROXY_A, HOST).failures == 1


# -- the hedge: a window of routes, the first answer wins --------------------


def test_a_window_of_pool_routes_is_asked_together_and_the_best_ranked_answer_wins() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B, "203.0.113.9:8080", parallel=3)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = MediaProxyError("connection reset")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"second")
    wire.routes["http://203.0.113.9:8080"] = (200, {}, b"third")

    assert router.fetch(MEDIA_URL, {}).read() == b"second"
    # all three were asked in the same window, so a dead route costs one timeout, not three
    assert sorted(map(str, wire.calls)) == sorted(
        map(str, [None, f"http://{PROXY_A}", f"http://{PROXY_B}", "http://203.0.113.9:8080"])
    )
    # the answer that was not needed was let go, not left open
    closed = {proxy for proxy, buffer in wire.served if buffer.closed}
    assert closed == {"http://203.0.113.9:8080"}


def test_one_attempt_at_a_time_keeps_the_ladder_strictly_in_rank_order() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B, parallel=1)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = MediaProxyError("connection reset")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"b")

    assert router.fetch(MEDIA_URL, {}).read() == b"b"
    assert wire.calls == [None, f"http://{PROXY_A}", f"http://{PROXY_B}"]


def test_the_healthy_path_still_pays_one_attempt_per_request() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B, "203.0.113.9:8080", parallel=3)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"served")

    router.fetch(MEDIA_URL, {})
    wire.calls.clear()
    assert router.fetch(MEDIA_URL, {}).read() == b"served"
    assert wire.calls == [f"http://{PROXY_B}"]  # the sticky route alone, no window


def test_when_every_route_fails_the_failure_is_loud_and_lists_what_was_tried() -> None:
    router, _, wire, _ = build(PROXY_A, attempts=3)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (504, {}, b"")
    with pytest.raises(MediaProxyError) as failure:
        router.fetch(MEDIA_URL, {})
    message = str(failure.value)
    assert "no route carried the stream" in message
    assert "direct" in message and "HTTP 403" in message
    assert PROXY_A in message and "HTTP 504" in message


def test_the_number_of_attempts_is_capped() -> None:
    router, _, wire, _ = build(*[f"203.0.113.{n}:8080" for n in range(10, 20)], attempts=3)
    wire.routes[None] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert len(wire.calls) <= 3


def test_the_operators_proxy_steps_aside_after_failing_repeatedly() -> None:
    router, _, wire, clock = build(PROXY_A, static=STATIC, attempts=4)
    wire.routes[None] = (403, {}, b"")
    wire.routes[STATIC] = (502, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"pool")
    for _ in range(3):
        response = router.fetch(MEDIA_URL, {})
        assert response.read() == b"pool"
        wire.routes[f"http://{PROXY_A}"] = (200, {}, b"pool")
    wire.calls.clear()
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"pool")
    # the static proxy is resting, so it is not asked before the pool
    router.fetch(MEDIA_URL, {})
    assert STATIC not in wire.calls
    clock.now += timedelta(minutes=11)
    assert "static" in [route.label for route in router.plan(HOST)]


# -- the API ----------------------------------------------------------------


class StubAdapter(SourceAdapter):
    name = "dotoritv"
    drm: dict[str, str] | None = None

    def categories(self):
        return [Category("drama", "드라마")]

    def listing_path(self, category: str) -> str:
        return f"/cat/{category}"

    def play_path(self, item: ContentItem) -> str:
        return "/view/PLAY.php?v=1"

    def parse_listing(self, html, category, *, now=None):
        return []

    def parse_play_page(self, html, item=None) -> ResolvedStream:
        return ResolvedStream(
            url=MEDIA_URL,
            headers={"Referer": "https://source.invalid/view/PLAY.php"},
            is_direct=True,
            drm=self.drm,
        )


class DrmStubAdapter(StubAdapter):
    drm = {"keysystem": "com.widevine.alpha", "license_url": "https://source.invalid/licence"}


def item() -> ContentItem:
    return ContentItem(
        source="dotoritv",
        source_id="v91",
        title="가족관계 증명서",
        series_title="가족관계 증명서",
        category="variety",
        page_path="/video/v91",
    )


def make_client(
    router: ProxyRouter | None,
    *,
    adapter_cls: type[StubAdapter] = StubAdapter,
) -> TestClient:
    settings = Settings(adapters=("dotoritv",))
    storage = Storage(":memory:")
    adapter = adapter_cls("https://source.invalid", lambda path: "")
    storage.ensure_adapter(adapter.name)
    storage.upsert_items([item()])
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, router)
    return TestClient(app)


def auth() -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(b"admin:admin").decode("ascii")}


def test_a_host_with_an_unverifiable_certificate_is_flaggd_to_the_player() -> None:
    # The edge serves a certificate that expired; the probe that carries our content works only
    # without verification, and the player must be told the same thing or Kodi refuses to open it.
    router, _, wire, _ = build(PROXY_A)
    wire.tls_routes[(None, True)] = CERTIFICATE_REJECTED
    wire.tls_routes[(None, False)] = (200, {}, b"#EXTM3U\n")
    router.fetch(MEDIA_URL, {})
    assert router.tls_relaxed(HOST) is True

    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert all(method["tls"] == {"verify": False} for method in payload["methods"])


def test_a_host_whose_certificate_is_fine_is_not_flagged() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    router.fetch(MEDIA_URL, {})
    assert router.tls_relaxed(HOST) is False

    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert all(method["tls"] is None for method in payload["methods"])


def test_a_lane_is_offered_its_own_address_first_and_a_pool_route_after_it() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")  # the source answers its own address
    client = make_client(router)

    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    first = payload["methods"][0]
    # the cheapest way first: the player asks the source itself and nothing is routed
    assert first["kind"] == "direct"
    assert first["url"] == MEDIA_URL
    assert first["proxy"] is None
    assert first["via"] == "direct"
    assert first["headers"] == {"Referer": "https://source.invalid/view/PLAY.php"}
    assert "Authorization" not in first["headers"]
    assert first["drm"] is None

    # and the pool's route after it, the address still the source's own: the player asks that
    # address through the proxy it was handed, so no byte of media passes through this service
    second = payload["methods"][1]
    assert second["kind"] == "proxy"
    assert second["url"] == MEDIA_URL
    assert second["proxy"] == {
        "name": f"pool {PROXY_A}",
        "host": "203.0.113.7",
        "port": 8080,
        "type": "http",
    }
    assert second["via"] == "proxy:pool"
    assert wire.calls == [None]  # one small direct request proves the first way, nothing more


def test_the_sticky_route_is_the_first_proxy_a_hand_off_names() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    pool.note_success(PROXY_B, HOST, 90)
    client = make_client(router)
    methods = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()["methods"]
    assert methods[0]["kind"] == "direct"
    sticky = methods[1]
    assert sticky["proxy"]["host"] == "203.0.113.8"
    assert sticky["proxy"]["port"] == 3128
    assert sticky["proxy"]["name"] == f"sticky {PROXY_B}"
    assert sticky["via"] == "proxy:sticky"


def test_health_and_stats_report_the_router_without_leaking_it_into_the_status() -> None:
    router, pool, wire, _ = build(PROXY_A)
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"x")
    client = make_client(router)
    router.fetch(MEDIA_URL, {})

    health = client.get("/v1/health", headers=auth()).json()
    assert health["status"] == "ok"
    assert health["media_router"]["enabled"] is True
    assert health["media_router"]["pool"] == 1

    stats = client.get("/v1/stats", headers=auth()).json()
    assert stats["media_router"]["routed"] == 1
    assert stats["media_router"]["pool"]["routes"][HOST] == PROXY_A


def test_a_drm_stream_walks_the_same_ladder_as_any_other() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router, adapter_cls=DrmStubAdapter)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()

    # a licence is not a reason to skip the pool: direct first, then the same pooled routes
    assert _labels(payload) == ["drm", f"proxy:pool {PROXY_A}", f"proxy:pool {PROXY_B}"]
    assert payload["methods"][0]["proxy"] is None
    assert payload["methods"][0]["via"] == "direct"
    assert payload["url"] == MEDIA_URL
    assert wire.calls == [None]  # resolve proves the first way, and fetches no body of its own


def test_a_lane_with_no_working_route_answers_with_a_refusal() -> None:
    # Nothing configured answers: the source refuses this network and the pool is empty, so there
    # is no way to play and the click says so instead of naming the address that just refused.
    router, pool, _, _ = build()
    assert pool.candidates(HOST) == []
    client = make_client(router)
    response = client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"


def test_a_refusal_is_remembered_as_the_sources_own_answer() -> None:
    # Every route fails and the origin itself said 403: the router keeps that verdict, because it
    # is the difference between a lane the CDN will not serve and a pool that found nothing yet.
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert router.refusal(HOST) == "direct: HTTP 403"


def test_the_origins_refusal_survives_a_proxy_that_answers_only_the_playlist() -> None:
    # The production shape of a blocked lane: the origin says 403, a free proxy hands over the
    # playlist and then drops the segment. No route carries the item, and the click's refusal must
    # still name the origin's own answer instead of reading as an empty pool.
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = [
        (200, {}, b"#EXTM3U\nsegment.ts\n"),
        (502, {}, b""),
    ]
    assert router.handoff(HOST, MEDIA_URL, {}) is None
    assert router.refusal(HOST) == "direct: HTTP 403"


def test_a_pool_route_that_answers_does_not_erase_the_origins_refusal() -> None:
    # A pool route carrying the item says nothing about the source's own answer: the verdict stays
    # until the origin itself answers again, so a later click that finds no route still says who
    # refused it instead of blaming an empty pool.
    router, _, wire, clock = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert router.refusal(HOST) is not None
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"ok")
    router.fetch(MEDIA_URL, {})
    assert router.refusal(HOST) == "direct: HTTP 403"
    assert clock.now  # the clock only matters because the verdict is dated


def test_a_refusal_the_source_gave_is_named_in_the_clicks_answer() -> None:
    # The click found nothing to play and the origin said 403: the 503 names that answer, so a
    # blocked lane reads as the source's refusal rather than as an empty pool or a broken service.
    router, _, wire, _ = build()
    wire.routes[None] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    client = make_client(router)
    response = client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "no route can carry this item right now" in detail
    assert "direct: HTTP 403" in detail
    assert "retry shortly" in detail


def test_a_cdn_that_says_its_domain_is_suspended_is_named_as_the_sources_own_fact() -> None:
    # The media edge answers the direct request with its own landing page saying the domain is
    # switched off. The verdict names what the source said, instead of reading like an empty pool —
    # while the ladder keeps escalating, because the same page is not served everywhere (§9.2b.9,
    # §18). Hand-written fragment of that page's wording, not a captured response.
    landing = (
        b"<html><head><title>BunnyCDN Node DE1-1080</title></head><body>"
        b"<h2>Domain suspended or not configured</h2></body></html>"
    )
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, landing)
    wire.routes[f"http://{PROXY_A}"] = (403, {}, landing)
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert router.refusal(HOST) == (
        "direct: HTTP 403 the source's own CDN says its domain is suspended or not configured"
    )


def test_a_suspended_page_does_not_stop_the_ladder() -> None:
    # The direct request reads the edge's "domain suspended" page. That page is not a verdict: a
    # route from another country can be served differently, so the pool is asked before the click
    # gives up — and a second click asks it again rather than remembering the page as a wall
    # (§9.2b.9, §18).
    landing = b"<html><body><h2>Domain suspended or not configured</h2></body></html>"
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (403, {}, landing)
    with pytest.raises(MediaProxyError) as first:
        router.fetch(MEDIA_URL, {})
    assert wire.calls[0] is None
    assert set(wire.calls[1:]) == {f"http://{PROXY_A}", f"http://{PROXY_B}"}
    assert "the source's own CDN says its domain is suspended or not configured" in str(first.value)
    wire.calls.clear()
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert set(wire.calls) == {f"http://{PROXY_A}", f"http://{PROXY_B}"}


def test_a_suspended_domain_is_the_reason_the_click_is_refused() -> None:
    landing = b"<html><body><h2>Domain suspended or not configured</h2></body></html>"
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, landing)
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    client = make_client(router)
    response = client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "the source's own CDN says its domain is suspended or not configured" in detail


def test_an_attempts_timeout_is_capped_by_what_is_left_of_the_budget() -> None:
    from krstream.proxyrouter import _left_for

    started = time.monotonic() - 9.5
    assert _left_for(started, 10, 20) == 1  # half a second left: the attempt gets a floor
    assert _left_for(time.monotonic(), 8, 20) == 8  # the budget is the cap, not the route
    assert _left_for(time.monotonic(), 8, 3) == 3  # a route's own default still applies


def test_a_service_without_a_router_still_answers_with_the_source_address() -> None:
    client = make_client(None)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert [method["kind"] for method in payload["methods"]] == ["direct"]
    assert payload["url"] == MEDIA_URL


def test_a_host_whose_direct_route_was_refused_starts_at_the_pool() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"ok")
    router.fetch(MEDIA_URL, {})  # the probe proves direct is refused for this host
    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert [method["kind"] for method in payload["methods"]] == ["proxy"]
    assert payload["proxy"]["host"] == "203.0.113.7"


def test_the_service_exposes_no_media_address_of_its_own() -> None:
    router, _, _, _ = build(PROXY_A)
    client = make_client(router)
    response = client.get(f"/v1/media/{HOST}/x.m3u8", headers=auth())
    assert response.status_code == 404


def test_the_players_verdict_on_a_named_route_is_what_makes_it_sticky() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)

    ok = client.post(
        "/v1/proxy_outcome",
        json={"host": HOST, "proxy": PROXY_B, "ok": True, "source": "dotoritv"},
        headers=auth(),
    ).json()
    assert ok["recorded"] is True
    assert pool.sticky(HOST) is not None
    assert pool.sticky(HOST).address == PROXY_B

    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    # the player just proved this route for this host: it is named before one nobody has tried
    assert payload["methods"][0]["via"] == "proxy:sticky"
    assert payload["methods"][1]["via"] == "direct"
    assert wire.calls == []  # the proof is memory: no probe while it is fresh


def test_an_outcome_for_an_address_we_never_named_is_not_recorded() -> None:
    router, _, _, _ = build(PROXY_A)
    client = make_client(router)
    outcome = client.post(
        "/v1/proxy_outcome",
        json={"host": HOST, "proxy": "203.0.113.99:9", "ok": True},
        headers=auth(),
    ).json()
    assert outcome["recorded"] is False
    assert "unknown proxy" in outcome["reason"]


def test_a_failed_outcome_bans_the_route_for_that_host_only() -> None:
    router, pool, _, _ = build(PROXY_A)
    client = make_client(router)
    for _ in range(2):  # the host ban is two failures, and the player is the only witness here
        client.post(
            "/v1/proxy_outcome",
            json={"host": HOST, "proxy": PROXY_A, "ok": False, "reason": "403"},
            headers=auth(),
        )
    memory = pool.host_memory(PROXY_A, HOST)
    assert memory is not None and memory.consecutive_failures == 2
    assert all(entry.address != PROXY_A for entry in pool.candidates(HOST, limit=6))
    assert any(entry.address == PROXY_A for entry in pool.candidates("other.invalid", limit=6))


def test_the_outcome_report_needs_the_token() -> None:
    router, _, _, _ = build(PROXY_A)
    client = make_client(router)
    response = client.post("/v1/proxy_outcome", json={"host": HOST, "proxy": PROXY_A, "ok": True})
    assert response.status_code == 401


# -- an origin certificate, which is not the route's fault -------------------


def test_a_rejected_certificate_is_retried_without_verification_and_blames_no_proxy() -> None:
    router, pool, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = CERTIFICATE_REJECTED
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"#EXTM3U")

    response = router.fetch(MEDIA_URL, {})
    assert response.read() == b"#EXTM3U"

    # the ladder is walked verified, then walked again without verification once the certificate
    # reveals that the obstacle is not the route
    assert wire.verified == [True, True, False, False]
    assert wire.calls == [None, f"http://{PROXY_A}", None, f"http://{PROXY_A}"]
    # the proxy carried the request: a rejected certificate is not a proxy failure
    memory = pool.host_memory(PROXY_A, HOST)
    assert memory is not None
    assert memory.failures == 0
    assert memory.successes == 1
    # and the direct refusal is still a refusal, so direct is skipped for this host
    assert HOST in router.stats()["direct_refused"]


def test_a_host_that_needed_no_verification_starts_there_next_time() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[f"http://{PROXY_A}"] = CERTIFICATE_REJECTED
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"first")
    router.fetch(MEDIA_URL, {})
    assert router.stats()["tls_relaxed_hosts"][HOST]

    wire.calls.clear()
    wire.verified.clear()
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"segment")
    assert router.fetch(MEDIA_URL, {}).read() == b"segment"
    assert wire.verified == [False]  # no failed handshake before the segment is served


def test_strict_mode_never_relaxes_and_says_why() -> None:
    router, _, wire, _ = build(PROXY_A, tls_verify="strict")
    wire.routes[f"http://{PROXY_A}"] = CERTIFICATE_REJECTED
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"never reached")

    with pytest.raises(MediaProxyError) as failure:
        router.fetch(MEDIA_URL, {})
    assert "KRSTREAM_MEDIA_TLS_VERIFY=strict" in str(failure.value)
    assert "origin certificate" in str(failure.value)
    assert wire.verified == [True, True]
    assert router.stats()["tls_relaxed_hosts"] == {}


def test_off_mode_never_verifies_a_certificate() -> None:
    router, _, wire, _ = build(PROXY_A, tls_verify="off")
    wire.routes[None] = (403, {}, b"")
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"served")

    assert router.fetch(MEDIA_URL, {}).read() == b"served"
    assert wire.verified == [False, False]
    assert router.stats()["unverified"] == 1


def test_a_certificate_error_on_a_proxy_does_not_ban_it() -> None:
    router, pool, wire, _ = build(PROXY_A, tls_verify="strict")
    wire.routes[f"http://{PROXY_A}"] = CERTIFICATE_REJECTED
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})
    assert pool.stats()["usable"] == 1  # nowhere near the ban threshold after repeated attempts
    for _ in range(6):
        with pytest.raises(MediaProxyError):
            router.fetch(MEDIA_URL, {})
    assert pool.stats()["usable"] == 1
    assert pool.stats()["banned"] == 0


# -- the next way to play ----------------------------------------------------


def _labels(payload: dict) -> list[str]:
    """The routes of an answer, named the way a client reports them back."""
    return [
        f"proxy:{method['proxy']['name']}" if method.get("proxy") else method["kind"]
        for method in payload["methods"]
    ]


def test_resolve_lists_every_way_to_play_the_item_in_order() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()

    # one shape: an ordered list, each entry complete enough to play on its own
    assert _labels(payload) == ["direct", f"proxy:pool {PROXY_A}", f"proxy:pool {PROXY_B}"]
    for method in payload["methods"]:
        assert method["url"] == MEDIA_URL
        assert method["headers"] == {"Referer": "https://source.invalid/view/PLAY.php"}
        assert method["drm"] is None
        assert method["subtitles"] == []
    assert [method["kind"] for method in payload["methods"]] == ["direct", "proxy", "proxy"]
    for method in payload["methods"][1:]:
        assert method["proxy"]["host"].startswith("203.0.113.")
    # the first entry is also at the top level, for a client that only knows the older answer
    assert payload["url"] == payload["methods"][0]["url"]
    assert payload["proxy"] == payload["methods"][0]["proxy"]


def test_a_failed_method_is_answered_with_the_next_route_and_counted_against_the_pool() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)
    first = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert _labels(first)[0] == "direct"

    # the direct route did not play: the first proxy is handed next, and no proxy is blamed yet
    second = client.post(
        "/v1/playback/failed",
        json={
            "source": "dotoritv",
            "id": "v91",
            "method_tried": "direct",
            "error": "player did not start",
        },
        headers=auth(),
    ).json()
    assert second["exhausted"] is False
    assert second["methods"][0]["proxy"]["host"] == "203.0.113.7"
    assert second["tried"] == ["direct"]

    # that proxy did not play either: the next one is handed, and the dead one is counted
    third = client.post(
        "/v1/playback/failed",
        json={
            "source": "dotoritv",
            "id": "v91",
            "method_tried": _labels(second)[0],
            "tried": ["direct", _labels(second)[0]],
            "error": "player did not start",
        },
        headers=auth(),
    ).json()
    assert third["exhausted"] is False
    assert third["methods"][0]["proxy"]["host"] == "203.0.113.8"
    assert third["methods"][0]["proxy"]["port"] == 3128
    assert third["methods"][0]["url"] == MEDIA_URL
    assert pool.get(PROXY_A).failures == 1


def test_an_address_reported_dead_under_another_name_is_not_handed_again() -> None:
    """The player saw the route fail; a second label for the same address is the same failing way.

    The pool keeps a route sticky under the name it was proved with, and the next answer can name
    the same host under a different label. What the player reported dead is the ADDRESS, so the
    next way must not travel through it again — otherwise the fallback loops on the dead route.
    """
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())

    nxt = client.post(
        "/v1/playback/failed",
        json={
            "source": "dotoritv",
            "id": "v91",
            "method_tried": f"proxy:sticky {PROXY_A}",
            "tried": ["direct", f"proxy:sticky {PROXY_A}"],
            "error": "route stopped carrying the stream",
        },
        headers=auth(),
    ).json()

    assert nxt["exhausted"] is False
    addresses = [
        f"{method['proxy']['host']}:{method['proxy']['port']}"
        for method in nxt["methods"]
        if method.get("proxy")
    ]
    assert PROXY_A not in addresses
    assert PROXY_B in addresses


def test_the_direct_route_the_player_reported_dead_is_not_handed_again() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)
    first = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert _labels(first)[0] == "direct"
    client.post(
        "/v1/playback/failed",
        json={"source": "dotoritv", "id": "v91", "method_tried": "direct"},
        headers=auth(),
    )
    again = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert _labels(again) == [f"proxy:pool {PROXY_A}", f"proxy:pool {PROXY_B}"]


def test_when_every_route_has_failed_the_answer_says_so_and_names_them() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)
    first = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    tried = _labels(first)
    payload = {}
    for label in tried:
        payload = client.post(
            "/v1/playback/failed",
            json={"source": "dotoritv", "id": "v91", "method_tried": label, "tried": tried},
            headers=auth(),
        ).json()
    assert payload["exhausted"] is True
    assert payload["tried"] == tried
    assert payload["reason"] == "no route left"


def test_a_drm_item_lists_through_the_same_resolve_and_falls_back_the_same_way() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router, adapter_cls=DrmStubAdapter)
    licence = {
        "keysystem": "com.widevine.alpha",
        "license_url": "https://source.invalid/licence",
    }
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()

    # the same shape as any other item: the only difference is the licence it carries
    assert len(payload["methods"]) == 2
    for method in payload["methods"]:
        assert method["drm"] == licence

    failed = client.post(
        "/v1/playback/failed",
        json={"source": "dotoritv", "id": "v91", "method_tried": "drm"},
        headers=auth(),
    ).json()
    assert failed["exhausted"] is False
    assert failed["tried"] == ["drm"]
    assert failed["methods"][0]["proxy"] is not None
    assert failed["methods"][0]["drm"] == licence

    last = client.post(
        "/v1/playback/failed",
        json={
            "source": "dotoritv",
            "id": "v91",
            "method_tried": failed["methods"][0]["proxy"]["name"],
            "tried": failed["tried"] + [f"proxy:{failed['methods'][0]['proxy']['name']}"],
        },
        headers=auth(),
    ).json()
    assert last["exhausted"] is True


# -- proving a hand-off -----------------------------------------------------


def test_a_proof_older_than_the_hand_off_window_is_not_named_first() -> None:
    from krstream.proxyrouter import HANDOFF_SECONDS

    router, pool, _, clock = build(PROXY_A, PROXY_B)
    pool.note_success(PROXY_B, HOST, 90)
    clock.now += timedelta(seconds=HANDOFF_SECONDS + 1)
    plan = [route.describe() for route in router.plan(HOST)]
    assert not any(item.startswith("sticky") for item in plan)


def test_a_hand_off_proves_a_route_before_naming_it() -> None:
    router, pool, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})  # nothing answers yet: direct is refused for this host
    wire.calls.clear()
    wire.routes[f"http://{PROXY_A}"] = (403, {}, b"")
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"#EXTM3U\n")

    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert _labels(payload)[0] == f"proxy:pool {PROXY_B}"
    assert f"http://{PROXY_A}" in wire.calls and f"http://{PROXY_B}" in wire.calls
    # the address that answered is the memory this host is answered from from now on
    assert pool.sticky(HOST) is not None
    assert pool.sticky(HOST).address == PROXY_B


def test_a_hand_off_that_proved_nothing_is_not_probed_again_for_every_click() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})  # direct refused; no proxy answers
    wire.calls.clear()

    client = make_client(router)
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    probed = list(wire.calls)
    assert probed  # one bounded probe, before naming any address
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert wire.calls == probed  # inside the cooldown the ranking is offered instead


def test_a_route_that_ran_out_of_our_clock_keeps_the_proof_it_earned() -> None:
    """The box's failure mode, inverted: a slow-but-working route must not ban itself out.

    The address held the only proof for this host. Its first byte took nearly ten seconds, the probe
    gave it six, and two such probes banned it for twenty minutes — after which the click was handed
    eight addresses nobody had asked and died on eight 502s (§9.2b.2, §18). A timeout is a verdict
    about our patience, not about the route.
    """
    router, pool, wire, _ = build(PROXY_A, parallel=1)
    pool.note_success(PROXY_A, HOST, 8_000)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = MediaProxyError(
        "media fetch failed: The read operation timed out"
    )

    with pytest.raises(MediaProxyError):
        router.fetch(MEDIA_URL, {})

    entry = pool.get(PROXY_A)
    assert entry is not None
    assert entry.checks == 2  # the attempt was counted, the route was not condemned
    assert entry.consecutive_failures == 0
    assert entry.banned_until is None
    sticky = pool.sticky(HOST)
    assert sticky is not None and sticky.address == PROXY_A

    # an answer that is a refusal is still counted as one, so the ban still exists when it is earned
    wire.routes[f"http://{PROXY_A}"] = (403, {}, b"")
    with pytest.raises(MediaProxyError):
        router._attempt(Route("pool", PROXY_A), MEDIA_URL, {}, 12, HOST)
    entry = pool.get(PROXY_A)
    assert entry is not None and entry.consecutive_failures == 1


def test_a_refused_direct_route_is_learned_before_the_ways_are_named() -> None:
    router, _, wire, _ = build(PROXY_A, PROXY_B)
    wire.routes[None] = (403, {}, b"")  # this network is not welcome at the media edge
    wire.routes[f"http://{PROXY_B}"] = (200, {}, b"#EXTM3U\n")

    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()

    # the player is not asked to try an address the service has just seen refuse it
    assert _labels(payload)[0] == f"proxy:pool {PROXY_B}"
    assert "direct" not in _labels(payload)
    assert wire.calls[0] is None  # the direct question was asked, once


def test_a_certificate_this_box_cannot_verify_is_learned_before_the_ways_are_named() -> None:
    router, _, wire, _ = build(PROXY_A)
    # the certificate belongs to the origin, so every route meets the same expired one
    wire.tls_routes[(None, True)] = CERTIFICATE_REJECTED
    wire.tls_routes[(f"http://{PROXY_A}", True)] = CERTIFICATE_REJECTED
    wire.routes[None] = (403, {}, b"")  # unverified, the edge refuses this network
    wire.tls_routes[(f"http://{PROXY_A}", False)] = (200, {}, b"#EXTM3U\n")

    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()

    assert _labels(payload)[0] == f"proxy:pool {PROXY_A}"
    # every way says so, so the player skips a check this certificate cannot pass
    assert all(method["tls"] == {"verify": False} for method in payload["methods"])


def test_a_proof_answers_the_next_click_and_is_asked_again_once_it_is_old() -> None:
    from krstream.proxyrouter import PROVEN_SECONDS

    router, _, wire, clock = build(PROXY_A)
    wire.routes[None] = (200, {}, b"#EXTM3U\n")
    client = make_client(router)

    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert wire.calls == [None]  # one small request proves the first way
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert wire.calls == [None]  # the proof answers, no second request

    clock.now += timedelta(seconds=PROVEN_SECONDS + 1)
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    assert wire.calls == [None, None]  # an old proof is not trusted blindly


def test_a_click_the_ladder_cannot_prove_sweeps_the_rest_of_the_pool() -> None:
    """A free proxy dies within minutes: the route that works today is often not the ranked one."""
    addresses = [f"203.0.113.{number}:8080" for number in range(10, 16)]
    router, pool, wire, _ = build(*addresses, attempts=1, parallel=1)
    wire.routes[None] = (403, {}, b"")
    for address in addresses[:-1]:
        wire.routes[f"http://{address}"] = (403, {}, b"")
    winner = addresses[-1]
    # a route is proved on real media, not on a few bytes a trickling proxy can always deliver
    wire.routes[f"http://{winner}"] = (200, {}, b"x" * 200_000)

    route = router.handoff(HOST, MEDIA_URL, {})

    assert route is not None and route.address == winner
    # the proof is remembered for that host, so the next click names it without the sweep
    assert pool.host_memory(winner, HOST) is not None
    assert router.plan(HOST)[0].address == winner


class _Trickle:
    """A response that hands over a few kilobytes and then stops: the rate-limited proxy."""

    def read(self, size=-1):
        raise TimeoutError("the route stopped answering")

    def close(self):
        pass


def test_a_route_that_trickles_media_is_not_proved() -> None:
    """Four kilobytes are what every rate-limited proxy delivers; they are not proof of a route."""
    import time

    from krstream.proxyrouter import Route

    router, _pool, _wire, _clock = build(PROXY_A)
    route = Route("pool", PROXY_A)
    assert router._enough_media(b"x" * 4096, _Trickle(), time.monotonic(), route, HOST) is False


def test_a_route_that_delivered_the_same_bytes_too_slowly_is_not_a_route() -> None:
    """The bytes the player will ask for, arriving at a rate a player cannot live on.

    This is the box's failure mode: a free proxy answers the probe with the full chunk — enough to
    satisfy any byte count — and then drips, so the stream freezes a minute in. The proof measured
    the rate on the way in; it is now the verdict, not a detail of it.
    """
    import time

    router, pool, _wire, _clock = build(PROXY_A)
    route = Route("pool", PROXY_A)
    body = b"x" * 140_000  # comfortably past the minimum a byte count alone would accept
    ten_seconds_ago = time.monotonic() - 10.0
    assert router._enough_media(body, io.BytesIO(body), ten_seconds_ago, route, HOST) is False
    entry = pool.get(PROXY_A)
    assert entry is not None
    assert entry.capacity_bps is None  # nothing proved, so nothing was learned


def test_a_route_that_kept_up_while_it_arrived_is_proved_and_remembered_by_its_rate() -> None:
    """The number the proof measured is what the next click is ranked on."""
    import time

    router, pool, _wire, _clock = build(PROXY_A)
    route = Route("pool", PROXY_A)
    body = b"x" * 140_000
    half_second_ago = time.monotonic() - 0.5
    assert router._enough_media(body, io.BytesIO(body), half_second_ago, route, HOST) is True
    entry = pool.get(PROXY_A)
    assert entry is not None and entry.capacity_bps is not None
    assert entry.capacity_bps > 100_000  # what it delivered, not what it promised
