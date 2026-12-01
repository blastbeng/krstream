"""The router: the ladder, the fallback that follows a failure, and what the API shows of it.

Offline throughout: every transport is a stub and every address is a documentation address.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from krstream.adapters.base import SourceAdapter
from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.mediaproxy import MOUNT, MediaProxy, MediaProxyError, MediaResponse, proxy_path
from krstream.models import Category, ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.proxypool import ProxyCandidate, ProxyPool
from krstream.proxyrouter import ProxyRouter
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
            status, headers_out, body = answer if answer is not None else (403, {}, b"")
            buffer = io.BytesIO(body)
            if status < 400:
                self.served.append((proxy, buffer))
            return MediaResponse(status, headers_out, buffer)

        return transport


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


def test_a_refused_direct_request_is_skipped_for_that_host_afterwards() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"ok")
    router.fetch(MEDIA_URL, {})
    assert [route.label for route in router.plan(HOST)][0] != "direct"
    assert HOST in router.stats()["direct_refused"]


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
        )


def item() -> ContentItem:
    return ContentItem(
        source="dotoritv",
        source_id="v91",
        title="가족관계 증명서",
        series_title="가족관계 증명서",
        category="variety",
        page_path="/video/v91",
    )


def make_client(router: ProxyRouter) -> TestClient:
    settings = Settings(api_token=TOKEN, adapters=("dotoritv",), media_proxy_sources=("dotoritv",))
    storage = Storage(":memory:")
    adapter = StubAdapter("https://source.invalid", lambda path: "")
    storage.ensure_adapter(adapter.name)
    storage.upsert_items([item()])
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    proxy = MediaProxy(None, user_agent="krstream/test", router=router)
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, proxy)
    app.state.proxy = proxy
    return TestClient(app)


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_a_routed_lane_is_handed_the_service_address_and_the_stream_comes_through_the_pool() -> (
    None
):
    router, _, wire, _ = build(PROXY_A)
    playlist = b"#EXTM3U\n#EXTINF:10.0,\nchunk.m3u8?nimblesessionid=1\n"
    wire.routes[f"http://{PROXY_A}"] = (
        200,
        {"content-type": "application/vnd.apple.mpegurl"},
        playlist,
    )
    client = make_client(router)

    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert payload["url"] == f"http://testserver{proxy_path(MEDIA_URL)}"

    response = client.get(proxy_path(MEDIA_URL), headers=auth())
    assert response.status_code == 200
    # the playlist came through the pool and points its own addresses back at this service
    assert (
        f"{proxy_path(MEDIA_URL).rsplit('/', 1)[0]}/chunk.m3u8?nimblesessionid=1" in response.text
    )
    assert "https://" not in response.text
    assert wire.calls[-1] == f"http://{PROXY_A}"


def test_a_stream_no_route_can_carry_is_a_502_that_says_so() -> None:
    router, _, wire, _ = build(PROXY_A)
    wire.routes[None] = (403, {}, b"")
    wire.routes[f"http://{PROXY_A}"] = (403, {}, b"")
    client = make_client(router)
    client.post("/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth())
    response = client.get(proxy_path(MEDIA_URL), headers=auth())
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "no route carried the stream" in detail
    assert "403" in detail


def test_health_and_stats_report_the_router_without_leaking_it_into_the_status() -> None:
    router, pool, wire, _ = build(PROXY_A)
    wire.routes[f"http://{PROXY_A}"] = (200, {}, b"x")
    client = make_client(router)
    router.fetch(MEDIA_URL, {})

    health = client.get("/v1/health").json()
    assert health["status"] == "ok"
    assert health["media_router"]["enabled"] is True
    assert health["media_router"]["pool"] == 1

    stats = client.get("/v1/stats", headers=auth()).json()
    assert stats["media_router"]["routed"] == 1
    assert stats["media_router"]["pool"]["routes"][HOST] == PROXY_A


def test_a_drm_stream_is_never_routed() -> None:
    router, _, wire, _ = build(PROXY_A)
    client = make_client(router)
    payload = client.post(
        "/v1/resolve", json={"source": "dotoritv", "id": "v91"}, headers=auth()
    ).json()
    assert payload["drm"] is None
    assert wire.calls == []  # resolve itself never fetches media
    assert f"{MOUNT}/" in payload["url"]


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
