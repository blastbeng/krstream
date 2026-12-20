from __future__ import annotations

import base64
import io
import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from krstream.api import create_app
from krstream.config import Settings
from krstream.httpclient import HttpClient
from krstream.mediaproxy import MediaResponse
from krstream.models import Category, ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.relay import (
    ATTEMPT_TIMEOUT_SECONDS,
    FANOUT_WINDOW_TIMEOUT_SECONDS,
    OPEN_BUDGET_SECONDS,
    VPN_ATTEMPT_TIMEOUT_SECONDS,
    VPN_PLAYBACK_GRACE_SECONDS,
    VPN_START_SECONDS,
    RelayEngine,
    RelayError,
    RelayLimiter,
    RelayTokens,
    decode_target,
    encode_target,
    rewrite_dash,
    rewrite_hls,
)
from krstream.storage import Storage

TOKEN = "x" * 24
MANIFEST = b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n#EXT-X-MAP:URI="init.mp4"\nseg1.ts\n'
SEGMENT = b"segment-bytes"


def auth() -> dict[str, str]:
    pair = base64.b64encode(b"admin:admin").decode("ascii")
    return {"Authorization": "Basic " + pair}


class StubAdapter:
    name = "stub"
    enabled = True
    base_url = "https://source.invalid"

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
                page_path="/video/1",
                description="한 남자가 테이블 하나로 세상을 바꾼다.",
                thumb_url="https://images.invalid/poster.jpg",
            )
        ]

    def parse_listing(self, html: str, category: str, *, now=None) -> list[ContentItem]:
        return self.fetch_listing(Category(category, category))

    def play_path(self, item: ContentItem) -> str:
        return "/play"

    def parse_play_page(self, html: str, item=None) -> ResolvedStream:
        return ResolvedStream(
            url="https://media.invalid/a/b/playlist.m3u8",
            headers={"Referer": "https://source.invalid/"},
        )

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return self.parse_play_page("", item)

    def search(self, query: str) -> list[ContentItem]:
        return []


def fetch_wire(seen: list[tuple[str, str]]) -> object:
    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append((url, method))
            if url.endswith("playlist.m3u8"):
                return MediaResponse(
                    200, {"Content-Type": "application/vnd.apple.mpegurl"}, io.BytesIO(MANIFEST)
                )
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    return fetch_for


def make_client(relay: RelayEngine, *, vpn: object | None = None) -> TestClient:
    storage = Storage(":memory:")
    adapter = StubAdapter()
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    poller.poll(adapter.name)
    app = create_app(
        Settings(adapters=(adapter.name,)),
        storage,
        {adapter.name: adapter},
        http,
        poller,
        relay=relay,
        vpn=vpn,
    )
    return TestClient(app)


# -- the primitives --------------------------------------------------------


def test_target_round_trips_through_one_path_segment() -> None:
    url = "https://media.invalid/a/b/seg 1.ts?token=1"
    encoded = encode_target(url)
    assert "/" not in encoded
    assert decode_target(encoded) == url
    assert decode_target("not base64!") is None


def test_a_relay_reference_keeps_the_suffix_the_player_needs() -> None:
    # ffmpeg's HLS demuxer refuses a segment URL with no known extension ("is not in
    # allowed_extensions"), so the encoded reference ends the way the upstream path does.
    segment = "https://media.invalid/a/b/seg1.ts?nimble=1"
    playlist = "https://media.invalid/a/b/chunklist.m3u8?nimble=2"
    subtitle = "https://media.invalid/a/b/ko.vtt"
    assert encode_target(segment).endswith(".ts")
    assert encode_target(playlist).endswith(".m3u8")
    assert encode_target(subtitle).endswith(".vtt")
    assert decode_target(encode_target(segment)) == segment
    assert decode_target(encode_target(playlist)) == playlist
    assert decode_target(encode_target("https://media.invalid/a/b/no-extension")) == (
        "https://media.invalid/a/b/no-extension"
    )


def test_a_token_expires_and_is_bound_to_one_client() -> None:
    tokens = RelayTokens(ttl_seconds=30)
    grant = tokens.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="198.51.100.5",
    )
    assert tokens.get(grant.token, client="198.51.100.5") is grant
    assert tokens.get(grant.token, client="198.51.100.6") is None
    grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert tokens.get(grant.token, client="198.51.100.5") is None


def test_the_limiter_refuses_past_the_caps() -> None:
    limiter = RelayLimiter(total=2, per_client=1, per_host=1)
    first = limiter.acquire("a", "host")
    assert first is not None
    assert limiter.acquire("a", "host") is None
    second = limiter.acquire("b", "host")
    assert second is None
    second = limiter.acquire("b", "other")
    assert second is not None
    assert limiter.acquire("c", "third") is None
    first.release()
    assert limiter.acquire("a", "host") is not None


def test_hls_rewrites_every_uri_including_key_and_map() -> None:
    calls: list[str] = []

    def rewrite(uri: str) -> str:
        calls.append(uri)
        return f"relay({uri})"

    body = rewrite_hls(
        '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key.bin"\n#EXT-X-MAP:URI="init.mp4"\nseg1.ts\n',
        "https://media.invalid/a/b/playlist.m3u8",
        rewrite,
    )
    assert "relay(key.bin)" in body
    assert "relay(init.mp4)" in body
    assert "relay(seg1.ts)" in body
    assert calls == ["key.bin", "init.mp4", "seg1.ts"]


def test_dash_rewrites_media_init_source_and_base_url() -> None:
    body = rewrite_dash(
        "<MPD><BaseURL>https://media.invalid/root/</BaseURL>"
        '<Representation media="seg-$Number$.m4s" initialization="init.mp4" '
        'sourceURL="src.mp4" href="other.mpd"/></MPD>',
        "https://media.invalid/root/manifest.mpd",
        lambda uri: f"relay({uri})",
    )
    assert "relay(https://media.invalid/root/)" in body
    assert "relay(seg-$Number$.m4s)" in body
    assert "relay(init.mp4)" in body
    assert "relay(src.mp4)" in body
    assert "relay(other.mpd)" in body


# -- the API surface -------------------------------------------------------


def test_resolve_offers_direct_then_the_relay() -> None:
    seen: list[tuple[str, str]] = []
    client = make_client(RelayEngine(fetch_for=fetch_wire(seen)))
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    methods = body["methods"]
    assert [method["kind"] for method in methods[:2]] == ["direct", "relay"]
    relay = methods[1]
    assert relay["url"].startswith("http://testserver/v1/relay/")
    assert relay["relay_token"] == relay["url"].rsplit("/", 1)[-1]
    assert relay["headers"] == {}
    assert relay["proxy"] is None


def test_the_relay_rewrites_a_manifest_and_serves_its_segments() -> None:
    seen: list[tuple[str, str]] = []
    client = make_client(RelayEngine(fetch_for=fetch_wire(seen)))
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    relay = body["methods"][1]
    token = relay["relay_token"]

    manifest = client.get(f"/v1/relay/{token}")
    assert manifest.status_code == 200
    assert "application/vnd.apple.mpegurl" in manifest.headers["content-type"]
    text = manifest.text
    assert f"/v1/relay/{token}/" in text
    segment_url = "https://media.invalid/a/b/seg1.ts"
    assert f"/v1/relay/{token}/{encode_target(segment_url)}" in text

    segment = client.get(f"/v1/relay/{token}/{encode_target(segment_url)}")
    assert segment.status_code == 200
    assert segment.content == SEGMENT
    assert ("https://media.invalid/a/b/playlist.m3u8", "GET") in seen


def test_a_playlist_is_fetched_whole_and_only_a_segment_keeps_the_range() -> None:
    """Kodi asks for ``bytes=0-`` on the manifest; an edge bound to the session answers 403 to that."""
    seen: list[tuple[str, dict[str, str]]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append((url, dict(headers)))
            if url.endswith(".m3u8"):
                return MediaResponse(
                    200, {"Content-Type": "application/vnd.apple.mpegurl"}, io.BytesIO(MANIFEST)
                )
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )

    relay.open(
        grant, "https://media.invalid/a/b/playlist.m3u8", request_headers={"Range": "bytes=0-"}
    )
    relay.open(
        grant, "https://media.invalid/a/b/seg1.ts", request_headers={"Range": "bytes=0-2047"}
    )

    assert "range" not in {name.lower() for name in seen[0][1]}
    assert seen[1][1].get("range") == "bytes=0-2047"


def test_a_dead_route_is_replaced_inside_the_same_stream() -> None:
    """A free proxy dies between two segments: the relay asks the ladder, not the player (§9.2b.1)."""
    seen: list[str | None] = []
    outcomes: list[tuple[str | None, bool]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            if route == "203.0.113.9:8080":
                return MediaResponse(502, {}, io.BytesIO(b"bad gateway"))
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for,
        reroute=lambda host, current: ["203.0.113.9:8080", "203.0.113.10:3128"],
        outcome=lambda host, route, ok: outcomes.append((route, ok)),
    )
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-proxy",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route="203.0.113.9:8080",
        verify_tls=True,
        client="box",
    )

    response = relay.open(grant, "https://media.invalid/a/b/seg1.ts", request_headers={})

    assert response.status == 200
    assert seen == ["203.0.113.9:8080", "203.0.113.10:3128"]
    assert grant.route == "203.0.113.10:3128", "the segment after this one skips the dead route"
    assert outcomes == [("203.0.113.9:8080", False), ("203.0.113.10:3128", True)]
    response.close()


def test_an_intercepting_proxy_page_is_not_a_route_that_carried_media() -> None:
    """A proxy that terminates TLS itself answers a media address with a few bytes of text.

    Passed through it is the player's "invalid data"; counted as a success it becomes the route the
    host is remembered with, so the next click is handed it first. It is a failed route and the
    next one is asked (§9.2b.1, §9.2b.3).
    """
    seen: list[str | None] = []
    outcomes: list[tuple[str | None, bool]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            if route == "203.0.113.9:8080":
                return MediaResponse(
                    200,
                    {"Content-Type": "text/plain; charset=utf-8", "Content-Length": "3"},
                    io.BytesIO(b"OK"),
                )
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for,
        reroute=lambda host, current: ["203.0.113.9:8080", "203.0.113.10:3128"],
        outcome=lambda host, route, ok: outcomes.append((route, ok)),
    )
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-proxy",
        url="https://media.invalid/a/b/seg1.ts",
        headers={},
        route="203.0.113.9:8080",
        verify_tls=True,
        client="box",
    )

    response = relay.open(grant, "https://media.invalid/a/b/seg1.ts", request_headers={})

    assert response.status == 200
    assert seen == ["203.0.113.9:8080", "203.0.113.10:3128"]
    assert grant.route == "203.0.113.10:3128", "the page the proxy invented is not the route"
    assert outcomes == [("203.0.113.9:8080", False), ("203.0.113.10:3128", True)]
    response.close()


def test_a_playlist_served_as_plain_text_is_still_media() -> None:
    """A source may hand a manifest as text/plain: the address says it is a playlist (§9.2b.5)."""
    outcomes: list[tuple[str | None, bool]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            return MediaResponse(200, {"Content-Type": "text/plain"}, io.BytesIO(MANIFEST))

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for, outcome=lambda host, route, ok: outcomes.append((route, ok))
    )
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-proxy",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route="203.0.113.9:8080",
        verify_tls=True,
        client="box",
    )

    response = relay.open(grant, "https://media.invalid/a/b/playlist.m3u8", request_headers={})

    assert response.status == 200
    assert outcomes == [("203.0.113.9:8080", True)]
    response.close()


def test_an_intercepting_tunnel_page_is_not_a_proof_of_the_exit() -> None:
    """The tunnel's own answer is judged the same way: a text page proves no exit (§9.2b.4)."""

    class Intercepting(PinnedVpn):
        def fetch(self, url, headers, method, body, timeout):
            return MediaResponse(
                200, {"Content-Type": "text/plain", "Content-Length": "3"}, io.BytesIO(b"OK")
            )

    vpn = Intercepting()
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.11:443",
    )

    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert response.status == 200
    assert vpn.outcomes == [("198.51.100.11:443", "media.invalid", False)]
    response.close()


def test_a_direct_refusal_is_remembered_and_the_pool_carries_the_request() -> None:
    seen: list[str | None] = []
    outcomes: list[tuple[str | None, bool]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            if route is None:
                return MediaResponse(403, {}, io.BytesIO(b"forbidden"))
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for,
        reroute=lambda host, current: ["203.0.113.10:3128"],
        outcome=lambda host, route, ok: outcomes.append((route, ok)),
    )
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )

    response = relay.open(grant, "https://media.invalid/a/b/playlist.m3u8", request_headers={})

    assert response.status == 200
    assert seen == [None, "203.0.113.10:3128"]
    assert outcomes[0] == (None, False), "a direct 403 belongs to our own egress, not to a proxy"
    response.close()


def test_a_source_answer_is_passed_through_without_spending_the_pool() -> None:
    """A 404 is the source's answer: it is not a route failure and must not become a proxy search."""
    seen: list[str | None] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            return MediaResponse(404, {}, io.BytesIO(b"gone"))

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.10:3128"])
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-proxy",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route="203.0.113.9:8080",
        verify_tls=True,
        client="box",
    )

    response = relay.open(grant, "https://media.invalid/a/b/seg1.ts", request_headers={})

    assert response.status == 404
    assert seen == ["203.0.113.9:8080"]


def test_a_vpn_grant_never_falls_back_to_a_plain_route() -> None:
    """The tunnel is the kill-switch: a refused VPN fetch is not silently re-issued elsewhere."""

    class Vpn:
        up = True

        def fetch(self, url, headers, method, body, timeout):
            return MediaResponse(403, {}, io.BytesIO(b"no"))

    seen: list[tuple[str, str]] = []

    relay = RelayEngine(
        fetch_for=fetch_wire(seen),
        vpn=Vpn(),
        reroute=lambda host, current: ["203.0.113.10:3128"],
    )
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
    )

    response = relay.open(grant, "https://media.invalid/a/b/playlist.m3u8", request_headers={})

    assert response.status == 403
    assert seen == [], "no route was asked after the tunnel answered"


def test_the_relay_refuses_an_absent_foreign_or_expired_token() -> None:
    client = make_client(RelayEngine(fetch_for=fetch_wire([])))
    assert client.get("/v1/relay/missing").status_code == 403

    relay = RelayEngine(fetch_for=fetch_wire([]))
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/b/playlist.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="someone-else",
    )
    client = make_client(relay)
    assert client.get(f"/v1/relay/{grant.token}").status_code == 403

    grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert client.get(f"/v1/relay/{grant.token}").status_code == 403


def test_a_token_cannot_reach_a_host_it_was_not_minted_for() -> None:
    relay = RelayEngine(fetch_for=fetch_wire([]))
    client = make_client(relay)
    body = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()).json()
    token = body["methods"][1]["relay_token"]
    other = encode_target("https://elsewhere.invalid/secret")
    assert client.get(f"/v1/relay/{token}/{other}").status_code == 403


def test_the_relay_reports_its_caps_in_health() -> None:
    client = make_client(RelayEngine(fetch_for=fetch_wire([])))
    health = client.get("/v1/health", headers=auth()).json()
    assert health["relay"]["enabled"] is True
    assert health["relay"]["streams"]["total"] == 6
    assert health["relay"]["tokens"]["tokens"] == 0


class FakeVpn:
    """A tunnel that is up, without a profile or a socket: the ladder only needs the fact."""

    enabled = True
    up = True

    def __init__(self, proposals: list[dict] | None = None) -> None:
        self.ensured = 0
        self._proposals = proposals or []

    def ensure(
        self,
        host: str | None = None,
        *,
        budget_seconds: float | None = None,
        wait_seconds: float | None = None,
    ) -> bool:
        self.ensured += 1
        return True

    def proposals(self, host: str | None = None) -> list[dict]:
        return list(self._proposals)

    def stats(self) -> dict:
        return {"enabled": True, "state": "up", "kind": "wireguard", "profiles": 1}


def test_the_vpn_is_the_last_rung_and_carries_a_token() -> None:
    vpn = FakeVpn()
    client = make_client(RelayEngine(fetch_for=fetch_wire([])), vpn=vpn)
    answer = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
    assert answer.status_code == 200
    methods = answer.json()["methods"]
    kinds = [method["kind"] for method in methods]
    assert kinds[0] == "direct"
    assert "relay" in kinds
    assert kinds[-1] == "relay-vpn"
    last = methods[-1]
    assert last["relay_token"]


def test_the_vpn_rung_is_named_without_dialling_it_during_the_answer() -> None:
    class Ready(FakeVpn):
        """A rung with a profile to dial: the tunnel is not up yet, and the click may not wait."""

        up = False

        def can_dial(self, host: str | None = None) -> bool:
            return True

        def profiles(self) -> list[object]:
            return [object()]

    vpn = Ready()
    client = make_client(RelayEngine(fetch_for=fetch_wire([])), vpn=vpn)
    answer = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
    assert answer.status_code == 200
    methods = answer.json()["methods"]
    # The rung is last and carries its token, and the handshake is left to the first segment: a
    # click that spent seconds here would hand the player nothing to start with (§9.2b.1).
    assert methods[-1]["kind"] == "relay-vpn"
    assert methods[-1]["relay_token"]
    assert vpn.ensured == 0


def test_every_ranked_endpoint_is_its_own_tunnel_way_with_its_country_and_no_address() -> None:
    """A tunnel exit answers in some regions and is refused in others (§9.2b.2).

    So the rung is not one endpoint: the pool's ranked candidates each name a way to play, in the
    pool's order, carrying the country it leaves from as data. The address never appears in the
    answer — it is the grant's business, and it is a credential's class (§9.2b.8, §13).
    """
    vpn = FakeVpn(
        proposals=[
            {"endpoint": "198.51.100.10:443", "country": "US"},
            {"endpoint": "198.51.100.11:443", "country": "JP"},
        ]
    )
    client = make_client(RelayEngine(fetch_for=fetch_wire([])), vpn=vpn)
    methods = client.post(
        "/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth()
    ).json()["methods"]
    tunnels = [method for method in methods if method["kind"] == "relay-vpn"]
    assert [method["egress"]["country"] for method in tunnels] == ["US", "JP"]
    assert all(method["relay_token"] for method in tunnels)
    assert len({method["label"] for method in tunnels}) == len(tunnels)
    body = json.dumps(methods)
    assert "198.51.100" not in body
    assert all(method["label"].startswith("relay-vpn:") for method in tunnels)


def test_a_degraded_vpn_is_absent_not_a_broken_click() -> None:
    class Down(FakeVpn):
        up = False

        def ensure(
            self,
            host: str | None = None,
            *,
            budget_seconds: float | None = None,
            wait_seconds: float | None = None,
        ) -> bool:
            return False

    client = make_client(RelayEngine(fetch_for=fetch_wire([])), vpn=Down())
    answer = client.post("/v1/resolve", json={"source": "stub", "id": "v1"}, headers=auth())
    assert answer.status_code == 200
    assert "relay-vpn" not in [method["kind"] for method in answer.json()["methods"]]


class DroppedVpn(FakeVpn):
    """The tunnel the click promised, dropped between the resolve and the first segment."""

    def __init__(self) -> None:
        super().__init__()
        self.up = False
        self.dialled: list[tuple[str | None, float | None]] = []

    def ensure(
        self,
        host: str | None = None,
        *,
        budget_seconds: float | None = None,
        wait_seconds: float | None = None,
    ) -> bool:
        self.dialled.append((host, budget_seconds))
        self.up = True
        return True

    def fetch(self, url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
        return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))


def test_a_tunnel_that_dropped_is_dialled_again_for_the_first_segment() -> None:
    """A rung the click was promised must still play when the tunnel fell in between.

    The relay re-dials once, bounded by the player's own start window and for this media host, so
    a dropped tunnel is a short wait instead of a stream that never starts (§9.2b.1, §9.2b.4).
    """
    vpn = DroppedVpn()
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
    )

    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert response.status == 200
    assert vpn.dialled == [("media.invalid", VPN_START_SECONDS)]


def test_health_reports_the_tunnel_without_a_profile_or_a_key() -> None:
    client = make_client(RelayEngine(fetch_for=fetch_wire([])), vpn=FakeVpn())
    payload = client.get("/v1/health", headers=auth()).json()
    assert payload["vpn"] == {
        "enabled": True,
        "state": "up",
        "kind": "wireguard",
        "profiles": 1,
    }


def test_a_stalled_route_is_refused_before_the_player_gives_up() -> None:
    """A dead free proxy answers nothing for as long as the player waits; the relay must decide first.

    Kodi abandons a URL it cannot read within twenty seconds, so an upstream attempt is bounded
    well below that and the whole open by a deadline below it: a stalled route becomes a fast
    refusal the client reads as "next method" instead of a playback that never starts (§9.2b.6).
    """
    timeouts: list[int] = []
    seen: list[str | None] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            timeouts.append(timeout)
            if len(timeouts) == 1:
                raise TimeoutError("the proxy never answered")
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.5:8080"])
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/b/seg1.ts",
        headers={},
        route="198.51.100.9:8080",
        verify_tls=True,
        client="box",
    )
    response = relay.open(grant, "https://media.invalid/a/b/seg1.ts", request_headers={})

    assert response.status == 200
    assert len(seen) == 2, "the stalled route must fall through to the next one"
    assert max(timeouts) <= ATTEMPT_TIMEOUT_SECONDS
    assert ATTEMPT_TIMEOUT_SECONDS < 20 and OPEN_BUDGET_SECONDS < 20


class PinnedVpn(FakeVpn):
    """A rung whose answer named an endpoint: the dial is that endpoint, and the outcome is kept."""

    def __init__(self, status: int = 200) -> None:
        super().__init__()
        self.up = False
        self.status = status
        self.pinned: list[str] = []
        self.pinned_hosts: list[str | None] = []
        self.outcomes: list[tuple[str | None, str | None, bool]] = []
        self.fetch_timeouts: list[int] = []

    def dial_address(
        self,
        address: str,
        *,
        budget_seconds: float | None = None,
        wait_seconds: float | None = None,
        host: str | None = None,
    ) -> bool:
        self.pinned.append(address)
        self.pinned_hosts.append(host)
        self.up = True
        return True

    def note_outcome(self, address: str | None, host: str | None, *, ok: bool) -> None:
        self.outcomes.append((address, host, ok))

    def fetch(self, url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
        self.fetch_timeouts.append(timeout)
        return MediaResponse(self.status, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))


def test_the_grant_dials_the_endpoint_it_promised_and_keeps_the_proof() -> None:
    """A relay-vpn answer promises an egress; the relay dials that one and records the result (§9.2b.2)."""
    vpn = PinnedVpn()
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.10:443",
    )

    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert response.status == 200
    assert vpn.pinned == ["198.51.100.10:443"]
    assert vpn.pinned_hosts == ["media.invalid"]
    assert vpn.outcomes == [("198.51.100.10:443", "media.invalid", True)]


def test_a_tunnel_fetch_gets_the_vpn_budget_not_the_proxys() -> None:
    """A slow free exit gets longer than a proxy to answer the first request, still under Kodi's window."""
    vpn = PinnedVpn()
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.10:443",
    )

    relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert vpn.fetch_timeouts == [VPN_ATTEMPT_TIMEOUT_SECONDS]
    assert VPN_ATTEMPT_TIMEOUT_SECONDS > ATTEMPT_TIMEOUT_SECONDS
    assert VPN_ATTEMPT_TIMEOUT_SECONDS < 20


def test_a_tunnel_standing_from_another_exit_is_replaced_by_the_one_the_grant_named() -> None:
    """A standing tunnel is not the promised egress: the grant's endpoint is dialled anyway (§9.2b.4)."""
    vpn = PinnedVpn()
    vpn.up = True  # a tunnel from some other endpoint is already carrying
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.11:443",
    )

    relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert vpn.pinned == ["198.51.100.11:443"]


def test_a_refused_tunnel_fetch_is_the_hosts_own_answer_and_teaches_the_pool() -> None:
    """The host refusing this exit is a ladder input, not an invented error, and not another route.

    The grant promised a tunnel: the relay returns the source's own 403 so the player moves to the
    next way, and the pool learns that this endpoint does not carry this host — while nothing is
    fetched from an address the grant never promised (§9.2b.1, §9.2b.4, §9.2b.9).
    """
    vpn = PinnedVpn(status=403)
    seen: list[str | None] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            seen.append(route)
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, io.BytesIO(SEGMENT))

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.11:443",
    )

    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert response.status == 403
    assert seen == [], "a refused tunnel must not fall back to a route it never promised"
    assert vpn.outcomes == [("198.51.100.11:443", "media.invalid", False)]


def test_a_tarpit_tunnel_that_never_answers_teaches_the_pool_it_failed() -> None:
    """A tunnel whose handshake completed but which carries no bytes is a failed route too.

    Without recording the failed fetch, the ranking kept naming the same tarpit endpoint first on
    every click and each player start spent its whole open window on it (§9.2b.2, §18).
    """
    vpn = PinnedVpn()
    vpn.fetch = lambda url, headers, method, body, timeout: (_ for _ in ()).throw(  # type: ignore[method-assign]
        TimeoutError("the tunnel carries nothing")
    )
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
        endpoint="198.51.100.12:443",
    )

    with pytest.raises(RelayError):
        relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert vpn.outcomes == [("198.51.100.12:443", "media.invalid", False)]


# -- a body that dies between two chunks is resumed, not restarted -------------


def _grant(relay: RelayEngine, *, vpn: bool = False) -> object:
    return relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn" if vpn else "relay-proxy",
        url="https://media.invalid/a/seg1.ts",
        headers={"Referer": "https://source.invalid/"},
        route="203.0.113.9:8080",
        verify_tls=True,
        client="box",
        vpn=vpn,
    )


def test_a_truncated_body_continues_on_the_next_route_at_the_same_offset() -> None:
    """The player's response never restarts: the upstream is re-asked at the byte it reached."""
    asked: list[tuple[str | None, str]] = []
    outcomes: list[tuple[str | None, bool]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            asked.append((route, headers.get("range", "")))
            if route == "203.0.113.9:8080":
                # The route dies after half the object it promised.
                return MediaResponse(
                    200,
                    {"Content-Length": "20", "Content-Type": "video/mp2t"},
                    io.BytesIO(b"0123456789"),
                )
            return MediaResponse(
                206,
                {"Content-Length": "10", "Content-Range": "bytes 10-19/20"},
                io.BytesIO(b"abcdefghij"),
            )

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for,
        reroute=lambda host, current: ["203.0.113.10:3128"],
        outcome=lambda host, route, ok: outcomes.append((route, ok)),
    )
    grant = _grant(relay)
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(
        200, {"Content-Length": "20", "Content-Type": "video/mp2t"}, io.BytesIO(b"0123456789")
    )

    body = b"".join(
        relay.stream(first, lease, grant=grant, target="https://media.invalid/a/seg1.ts")
    )

    assert body == b"0123456789abcdefghij", "no byte is lost and none is repeated"
    assert asked == [("203.0.113.10:3128", "bytes=10-")]
    assert outcomes == [("203.0.113.9:8080", False), ("203.0.113.10:3128", True)]
    assert grant.route == "203.0.113.10:3128", "the segments after it use the route that carried"


def test_a_resumed_seek_asks_from_the_seeks_own_offset() -> None:
    """A ranged stream resumes at ``seek start + bytes forwarded``, or it would play the wrong part."""
    asked: list[str] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            asked.append(headers.get("range", ""))
            return MediaResponse(
                206,
                {"Content-Length": "6", "Content-Range": "bytes 104-109/1000"},
                io.BytesIO(b"KLMNOP"),
            )

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.10:3128"])
    grant = _grant(relay)
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(
        206, {"Content-Length": "10", "Content-Range": "bytes 100-109/1000"}, io.BytesIO(b"wxyz")
    )

    body = b"".join(
        relay.stream(first, lease, grant=grant, target="https://media.invalid/a/seg1.ts")
    )

    assert body == b"wxyzKLMNOP"
    assert asked == ["bytes=104-"], "100 (the seek) + 4 (already forwarded)"


def test_a_route_that_ignores_range_is_skipped_to_the_offset() -> None:
    """A 200 replay is brought to the same offset by dropping what the player already has."""

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            return MediaResponse(
                200,
                {"Content-Length": "15", "Content-Type": "video/mp2t"},
                io.BytesIO(b"0123456789KLMNO"),
            )

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.10:3128"])
    grant = _grant(relay)
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(
        200, {"Content-Length": "15", "Content-Type": "video/mp2t"}, io.BytesIO(b"0123456789")
    )

    body = b"".join(
        relay.stream(first, lease, grant=grant, target="https://media.invalid/a/seg1.ts")
    )

    assert body == b"0123456789KLMNO", "the replayed head is dropped, the tail continues"


def test_a_vpn_stream_that_dies_aborts_instead_of_leaving_from_another_address() -> None:
    """The tunnel's kill-switch forbids a second route: a dead body ends the stream."""
    planned: list[str] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            return MediaResponse(200, {"Content-Length": "20"}, io.BytesIO(b"0123456789"))

        return fetch

    relay = RelayEngine(
        fetch_for=fetch_for, reroute=lambda host, current: planned.append(host) or []
    )
    grant = _grant(relay, vpn=True)
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(200, {"Content-Length": "20"}, io.BytesIO(b"0123456789"))

    body = b"".join(
        relay.stream(first, lease, grant=grant, target="https://media.invalid/a/seg1.ts")
    )

    assert body == b"0123456789", "what arrived is kept, and nothing else is asked"
    assert planned == [], "a tunnelled grant is never resumed on another route"


def test_a_finished_body_is_not_re_asked() -> None:
    """A body that reaches its promised length ends the stream; no route is spent on the end."""
    planned: list[str] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            planned.append("asked")
            return MediaResponse(200, {"Content-Length": "10"}, io.BytesIO(b"0123456789"))

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.10:3128"])
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(200, {"Content-Length": "10"}, io.BytesIO(b"0123456789"))

    body = b"".join(relay.stream(first, lease))

    assert body == b"0123456789"
    assert planned == [], "a grant-less stream has nothing to resume onto"


# -- an edge that throttles one connection is read over several ----------------

FANOUT_TOTAL = 12 * 1024 * 1024
FANOUT_OBJECT = bytes(range(256)) * (FANOUT_TOTAL // 256)


def _ranged_fetch(seen: list[str], *, busy: int = 0, gate: dict | None = None):
    """Serve the object by the requested window, counting how many run at once.

    ``busy`` answers that many windows with the edge's "connection allowance taken" status before
    the window is served, the way a pull zone paces a client that already holds its connections.
    """
    import threading
    import time

    state = {"active": 0, "max": 0, "refused": 0}
    state.update(gate or {})
    lock = threading.Lock()

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            span = headers.get("range", "")
            with lock:
                state["active"] += 1
                state["max"] = max(state["max"], state["active"])
                seen.append(span)
                refused = state["refused"]
                if refused < busy:
                    state["refused"] += 1
            try:
                time.sleep(0.02)
                if refused < busy:
                    return MediaResponse(428, {}, io.BytesIO(b""))
                start, _, end = span.partition("bytes=")[2].partition("-")
                first, last = int(start), int(end)
                return MediaResponse(
                    206,
                    {
                        "Content-Range": f"bytes {first}-{last}/{FANOUT_TOTAL}",
                        "Content-Length": str(last - first + 1),
                    },
                    io.BytesIO(FANOUT_OBJECT[first : last + 1]),
                )
            finally:
                with lock:
                    state["active"] -= 1

        return fetch

    return fetch_for, state


def _opened_object(relay: RelayEngine) -> MediaResponse:
    """The response ``open`` would have handed over for a client's ``Range: bytes=0-``."""
    return MediaResponse(
        206,
        {
            "Content-Range": f"bytes 0-{FANOUT_TOTAL - 1}/{FANOUT_TOTAL}",
            "Content-Length": str(FANOUT_TOTAL),
            "Content-Type": "video/mp4",
        },
        io.BytesIO(b""),
    )


def test_a_throttled_object_is_read_over_two_connections_in_object_order() -> None:
    """§9.2b.5: one response to the player, two windows in flight, every byte in its place."""
    seen: list[str] = []
    fetch_for, state = _ranged_fetch(seen)
    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/big.mp4",
        headers={"Referer": "https://source.invalid/"},
        route=None,
        verify_tls=True,
        client="box",
    )
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None

    body = b"".join(
        relay.stream(
            _opened_object(relay),
            lease,
            grant=grant,
            target="https://media.invalid/big.mp4",
            request_headers={"Range": "bytes=0-"},
        )
    )

    assert body == FANOUT_OBJECT, "the player gets the object exactly once, in order"
    assert state["max"] >= 2, "the second connection is what beats a per-connection throttle"
    assert seen[0] == "bytes=0-262143", "the first window is small so the picture starts at once"
    assert all(span.startswith("bytes=") for span in seen), "every window is a ranged request"
    assert relay.limiter.stats()["hosts"] == 0, "the extra fetches go back with the stream"


def test_a_bounded_range_stops_where_the_player_asked_and_not_at_the_object_end() -> None:
    """A probe asks a slice: the windows must not turn it into the rest of the object."""
    seen: list[str] = []
    fetch_for, _state = _ranged_fetch(seen)
    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/big.mp4",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    bounded = 9 * 1024 * 1024
    opened = MediaResponse(
        206,
        {
            "Content-Range": f"bytes 0-{bounded - 1}/{FANOUT_TOTAL}",
            "Content-Length": str(bounded),
            "Content-Type": "video/mp4",
        },
        io.BytesIO(b""),
    )

    body = b"".join(
        relay.stream(
            opened,
            lease,
            grant=grant,
            target="https://media.invalid/big.mp4",
            request_headers={"Range": f"bytes=0-{bounded - 1}"},
        )
    )

    assert body == FANOUT_OBJECT[:bounded], "exactly the slice the player asked for"
    assert seen, "the slice is still read over windows"
    for span in seen:
        _, _, last = span.partition("bytes=")[2].partition("-")
        assert int(last) < bounded, "no window reaches past the answer's own last byte"


def test_an_edge_that_refuses_the_extra_connection_is_retried_not_failed() -> None:
    """A precondition on the second connection is the edge pacing us, not the route dying."""
    seen: list[str] = []
    fetch_for, state = _ranged_fetch(seen, busy=2)
    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/big.mp4",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None

    body = b"".join(
        relay.stream(
            _opened_object(relay),
            lease,
            grant=grant,
            target="https://media.invalid/big.mp4",
            request_headers={"Range": "bytes=0-"},
        )
    )

    assert body == FANOUT_OBJECT
    assert state["refused"] == 2


def test_a_manifest_a_small_object_and_a_tunnel_keep_the_single_connection() -> None:
    """Windows are for large plain objects only: a manifest is read, a tunnel is not multiplied."""
    seen: list[str] = []
    fetch_for, _state = _ranged_fetch(seen)
    relay = RelayEngine(fetch_for=fetch_for)
    playlist = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/big.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    small = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/small.mp4",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    tunnel = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/big.mp4",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
    )

    playlist_body = b"#EXTM3U\n"
    first = MediaResponse(206, {"Content-Length": "8"}, io.BytesIO(playlist_body))
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    assert b"".join(
        relay.stream(first, lease, grant=playlist, target="https://media.invalid/a/big.m3u8")
    ) == (playlist_body)

    first = MediaResponse(206, {"Content-Length": "5"}, io.BytesIO(b"small"))
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    assert (
        b"".join(relay.stream(first, lease, grant=small, target="https://media.invalid/small.mp4"))
        == b"small"
    )

    first = MediaResponse(206, {"Content-Length": "5"}, io.BytesIO(b"tunne"))
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    assert (
        b"".join(
            relay.stream(
                first,
                lease,
                grant=tunnel,
                target="https://media.invalid/big.mp4",
                request_headers={"Range": "bytes=0-"},
            )
        )
        == b"tunne"
    )
    assert seen == [], "none of the three spent a window request"


def test_the_extra_connection_comes_out_of_the_per_host_budget() -> None:
    """§9.2b.6: a fan-out fetch is a fetch — a second viewer loses it before the stream does."""
    limiter = RelayLimiter(total=4, per_client=2, per_host=2)
    lease = limiter.acquire("box", "media.invalid")
    assert lease is not None

    assert limiter.acquire_fetch("media.invalid", 1) == 1, "one spare fetch under the cap of two"
    assert limiter.stats()["hosts"] == 1
    assert limiter.acquire_fetch("media.invalid", 1) == 0, "the cap is the cap"

    limiter.release_fetch("media.invalid", 1)
    lease.release()
    assert limiter.stats()["hosts"] == 0
    assert limiter.stats()["active"] == 0


# -- a stream that must survive its own length, its gaps and its tunnel -------


def test_an_active_token_slides_forward_but_an_idle_one_expires() -> None:
    """A film longer than the mint's window keeps its capability until it stops asking."""
    tokens = RelayTokens(ttl_seconds=30)
    grant = tokens.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    grant.expires_at = datetime.now(UTC) + timedelta(seconds=1)
    assert tokens.get(grant.token, client="box") is grant
    assert grant.expires_at > datetime.now(UTC) + timedelta(seconds=20), (
        "a request that used the token moved its expiry forward"
    )
    grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert tokens.get(grant.token, client="box") is None


def test_the_opened_body_gets_the_streaming_timeout_not_the_opens_short_one() -> None:
    """The open is bounded in seconds; the body that follows may pause between packets."""

    class Socket:
        def __init__(self) -> None:
            self.timeouts: list[float] = []

        def settimeout(self, value: float) -> None:
            self.timeouts.append(value)

    socket = Socket()
    body = type(
        "Body",
        (),
        {
            "fp": type(
                "Fp",
                (),
                {"raw": type("Raw", (), {"_sock": socket})(), "sock": socket},
            )()
        },
    )()
    open_timeouts: list[int] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body_bytes, timeout: int) -> MediaResponse:
            open_timeouts.append(timeout)
            return MediaResponse(200, {"Content-Type": "video/mp2t"}, body)

        return fetch

    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})

    assert response.status == 200
    assert socket.timeouts == [relay._body_timeout()]
    assert socket.timeouts[0] >= FANOUT_WINDOW_TIMEOUT_SECONDS
    assert socket.timeouts[0] > max(open_timeouts)


def test_a_resumed_stream_keeps_the_grant_headers() -> None:
    """The route that resumes a body still needs the Referer and session the grant carries."""
    asked: list[dict[str, str]] = []

    def fetch_for(route: str | None, verify_tls: bool):
        def fetch(url: str, headers: dict, method: str, body, timeout: int) -> MediaResponse:
            asked.append(dict(headers))
            if route == "203.0.113.9:8080":
                return MediaResponse(
                    200,
                    {"Content-Length": "20", "Content-Type": "video/mp2t"},
                    io.BytesIO(b"0123456789"),
                )
            return MediaResponse(
                206,
                {"Content-Length": "10", "Content-Range": "bytes 10-19/20"},
                io.BytesIO(b"abcdefghij"),
            )

        return fetch

    relay = RelayEngine(fetch_for=fetch_for, reroute=lambda host, current: ["203.0.113.10:3128"])
    grant = _grant(relay)
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    first = MediaResponse(
        200, {"Content-Length": "20", "Content-Type": "video/mp2t"}, io.BytesIO(b"0123456789")
    )

    body = b"".join(
        relay.stream(first, lease, grant=grant, target="https://media.invalid/a/seg1.ts")
    )

    assert body == b"0123456789abcdefghij"
    assert asked[0]["Referer"] == "https://source.invalid/"
    assert asked[0]["range"] == "bytes=10-"


def test_a_large_full_body_that_advertises_ranges_is_read_over_two_connections() -> None:
    """A 200 answer that says ``Accept-Ranges: bytes`` can be windowed just like a 206."""
    seen: list[str] = []
    fetch_for, state = _ranged_fetch(seen)
    relay = RelayEngine(fetch_for=fetch_for)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay",
        url="https://media.invalid/big.mp4",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
    )
    lease = relay.limiter.acquire("box", "media.invalid")
    assert lease is not None
    opened = MediaResponse(
        200,
        {
            "Content-Length": str(FANOUT_TOTAL),
            "Accept-Ranges": "bytes",
            "Content-Type": "video/mp4",
        },
        io.BytesIO(b""),
    )

    body = b"".join(
        relay.stream(
            opened,
            lease,
            grant=grant,
            target="https://media.invalid/big.mp4",
            request_headers={"Range": "bytes=0-"},
        )
    )

    assert body == FANOUT_OBJECT
    assert state["max"] >= 2
    assert seen[0] == "bytes=0-262143"


def test_a_tunnel_use_keeps_discovery_off_the_tunnel_between_segments() -> None:
    """An HLS player pauses between segments; discovery must not settle the tunnel in that gap."""
    import time

    vpn = PinnedVpn()
    relay = RelayEngine(fetch_for=fetch_wire([]), vpn=vpn)
    assert relay.busy() is False
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a/seg1.ts",
        headers={},
        route=None,
        verify_tls=True,
        client="box",
        vpn=True,
    )

    response = relay.open(grant, "https://media.invalid/a/seg1.ts", request_headers={})
    response.close()

    assert relay.limiter.stats()["active"] == 0
    assert relay.busy() is True, "the tunnel was just used and stays protected"
    relay._last_vpn_use = time.monotonic() - VPN_PLAYBACK_GRACE_SECONDS - 1
    assert relay.busy() is False
