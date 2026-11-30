"""The media proxy: the address it mints, the manifest it rewrites, the passthrough it serves.

Every test here is offline: the outbound fetch is a stub, and the only committed capture used is the
sanitized playlist under the test tree. Nothing in this file touches the network.
"""

from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient

from krstream.adapters.base import SourceAdapter
from krstream.api import create_app
from krstream.config import ConfigError, Settings
from krstream.httpclient import HttpClient
from krstream.mediaproxy import (
    MOUNT,
    MediaProxy,
    MediaProxyError,
    MediaResponse,
    is_manifest,
    pick_response_headers,
    proxy_path,
    rewrite_manifest,
    split_proxy_path,
)
from krstream.models import Category, ContentItem, ResolvedStream
from krstream.poller import Poller
from krstream.storage import Storage

TOKEN = "x" * 24
MEDIA_URL = "https://e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8"
MEDIA_HOST_HEADERS = {
    "Referer": "https://source.invalid/view/PLAY.php",
    "Origin": "https://source.invalid",
}
PROXY = "http://proxy.invalid:3128"
SEGMENT_PATH = f"{MOUNT}/e8.source.invalid/A/x/seg-0001.ts"


def manifest_text() -> str:
    return (
        "#EXTM3U\n"
        "#EXT-X-TARGETDURATION:10\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="/keys/k1.bin"\n'
        '#EXT-X-MAP:URI="init.mp4"\n'
        "#EXTINF:10.0,\n"
        "seg-0001.ts\n"
        "#EXTINF:10.0,\n"
        "seg-0002.ts\n"
        "#EXT-X-ENDLIST\n"
    )


# -- the address and the rewrite (pure, no transport) ------------------------


def test_the_address_of_a_media_url_is_ours_and_reads_back() -> None:
    path = proxy_path(MEDIA_URL)
    assert path == f"{MOUNT}/e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8"
    target = split_proxy_path(path)
    assert target is not None
    assert target.url == MEDIA_URL


def test_a_query_string_survives_the_round_trip() -> None:
    path = proxy_path("https://e8.source.invalid/A/x/playlist.m3u8?token=<redacted>")
    target = split_proxy_path(path)
    assert target is not None
    assert target.query == "token=<redacted>"
    assert target.url == "https://e8.source.invalid/A/x/playlist.m3u8?token=<redacted>"


def test_an_address_without_a_host_is_not_ours() -> None:
    assert proxy_path("/view/PLAY.php?v=1") == ""
    assert split_proxy_path("/v1/health") is None
    assert split_proxy_path(f"{MOUNT}/e8.source.invalid/A/x.m3u8") is not None


def test_a_playlist_is_recognised_by_type_or_by_extension() -> None:
    assert is_manifest(MEDIA_URL)
    assert is_manifest("https://e8.source.invalid/A/x/whatever", "application/vnd.apple.mpegurl")
    assert is_manifest("https://e8.source.invalid/A/x/whatever", "application/x-mpegURL; q=1")
    assert not is_manifest("https://e8.source.invalid/A/x/seg-0001.ts", "video/mp2t")


def test_every_address_in_a_manifest_points_back_at_the_service() -> None:
    rewritten = rewrite_manifest(manifest_text(), MEDIA_URL)
    assert '#EXT-X-KEY:METHOD=AES-128,URI="/v1/media/e8.source.invalid/keys/k1.bin"' in rewritten
    assert (
        f'URI="{MOUNT}/e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/init.mp4"' in rewritten
    )
    assert f"{MOUNT}/e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/seg-0001.ts" in rewritten
    # tags without an address, comments and the end marker are left exactly as they were
    assert "#EXTM3U\n#EXT-X-TARGETDURATION:10\n" in rewritten
    assert rewritten.endswith("#EXT-X-ENDLIST\n")


def test_a_manifest_from_the_test_tree_is_rewritten_fully(media_playlist: str) -> None:
    base = f"{MOUNT}/e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4"
    rewritten = rewrite_manifest(media_playlist, MEDIA_URL)
    # the key is named absolutely in the capture, so it is rewritten as it stands
    assert f'URI="{MOUNT}/e8.source.invalid/keys/k1.bin"' in rewritten
    for segment in ("TELBATLANIFCBTJ_12_0000.ts", "TELBATLANIFCBTJ_12_0001.ts"):
        assert f"{base}/{segment}" in rewritten.splitlines()
    # nothing is left for the player to fetch from the media host directly
    assert "https://" not in rewritten


def test_a_line_that_is_not_an_address_is_left_alone() -> None:
    rewritten = rewrite_manifest("#EXTM3U\n#EXT-X-VERSION:3\n\n", MEDIA_URL)
    assert rewritten == "#EXTM3U\n#EXT-X-VERSION:3\n\n"


def test_only_the_headers_the_player_needs_come_back() -> None:
    picked = pick_response_headers(
        {
            "Content-Type": "application/vnd.apple.mpegurl",
            "Content-Length": "4213",
            "Content-Range": "bytes 0-1023/4213",
            "Server": "Nimble/4.0.1-6",
            "Set-Cookie": "<redacted>",
        }
    )
    assert picked == {
        "content-type": "application/vnd.apple.mpegurl",
        "content-length": "4213",
        "content-range": "bytes 0-1023/4213",
    }


# -- the settings that switch it on -----------------------------------------

BASE_SETTINGS = {
    "KRSTREAM_API_TOKEN": TOKEN,
    "KRSTREAM_ADAPTERS": "primary",
    "KRSTREAM_PRIMARY_BASE_URL": "https://source.invalid",
}


def test_no_proxy_means_no_proxy_and_no_rewriting() -> None:
    settings = Settings.from_env(dict(BASE_SETTINGS))
    assert settings.media_proxy_url is None
    assert settings.media_proxy_sources == ()


def test_a_proxy_is_accepted_and_normalised() -> None:
    settings = Settings.from_env(
        dict(
            BASE_SETTINGS,
            KRSTREAM_MEDIA_PROXY_URL=f"{PROXY}/",
            KRSTREAM_MEDIA_PROXY_SOURCES="primary",
        )
    )
    assert settings.media_proxy_url == PROXY
    assert settings.media_proxy_sources == ("primary",)


def test_a_proxy_left_as_a_placeholder_is_refused() -> None:
    with pytest.raises(ConfigError, match="placeholder"):
        Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL="replace-with-a-proxy"))


@pytest.mark.parametrize("url", ["socks5://proxy.invalid:1080", "proxy.invalid:3128", "ftp://x"])
def test_a_media_proxy_must_be_a_plain_http_proxy(url: str) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL=url))


def test_the_proxy_can_only_be_named_for_an_enabled_adapter() -> None:
    with pytest.raises(ConfigError, match="enabled"):
        Settings.from_env(
            dict(
                BASE_SETTINGS,
                KRSTREAM_MEDIA_PROXY_URL=PROXY,
                KRSTREAM_MEDIA_PROXY_SOURCES="viki_api",
            )
        )


def test_a_proxy_that_names_nothing_is_an_error() -> None:
    with pytest.raises(ConfigError, match="names no adapter"):
        Settings.from_env(
            dict(BASE_SETTINGS, KRSTREAM_MEDIA_PROXY_URL=PROXY, KRSTREAM_MEDIA_PROXY_SOURCES=",")
        )


# -- the offline transport --------------------------------------------------


class StubTransport:
    """The transport the tests inject: an answer per request, and a record of what was asked."""

    def __init__(self, *responses) -> None:
        self.queue = list(responses)
        self.calls: list[tuple[str, dict, int]] = []

    def __call__(self, url: str, headers: dict, timeout: int) -> MediaResponse:
        self.calls.append((url, headers, timeout))
        response = self.queue.pop(0) if self.queue else (200, {}, b"")
        if isinstance(response, Exception):
            raise response
        status, response_headers, body = response
        return MediaResponse(status, response_headers, io.BytesIO(body))


def make_proxy(transport, proxy: str | None = PROXY) -> MediaProxy:
    return MediaProxy(proxy, user_agent="krstream/test", transport=transport)


def test_the_proxy_url_is_the_one_the_transport_is_asked_to_use() -> None:
    transport = StubTransport((200, {"content-type": "video/mp2t"}, b"0123456789"))
    proxy = make_proxy(transport)
    response = proxy.open(MEDIA_URL, proxy.request_headers(proxy_path(MEDIA_URL), {}))
    assert response.status == 200
    assert transport.calls[0][0] == MEDIA_URL


def test_the_media_host_sees_the_honest_identification_and_the_source_headers() -> None:
    transport = StubTransport()
    proxy = make_proxy(transport)
    proxy.remember("e8.source.invalid", MEDIA_HOST_HEADERS)
    headers = proxy.request_headers(
        "e8.source.invalid", {"Range": "bytes=1024-", "Accept-Encoding": "gzip"}
    )
    assert headers["User-Agent"] == "krstream/test"
    assert headers["Referer"] == MEDIA_HOST_HEADERS["Referer"]
    assert headers["Origin"] == MEDIA_HOST_HEADERS["Origin"]
    assert headers["Range"] == "bytes=1024-"
    assert "Accept-Encoding" not in headers


def test_a_dead_media_host_is_reported_as_a_failure_not_as_a_cache_hit() -> None:
    transport = StubTransport(MediaProxyError("media fetch failed: connection refused"))
    proxy = make_proxy(transport)
    with pytest.raises(MediaProxyError):
        proxy.open(MEDIA_URL, {})


# -- the app: resolve hands back our own address -----------------------------


class StubAdapter(SourceAdapter):
    name = "primary"
    base_url = "https://source.invalid"

    def categories(self):
        return [Category("drama", "드라마")]

    def listing_path(self, category: str) -> str:
        return f"/cat/{category}"

    def play_path(self, item: ContentItem) -> str:
        return "/view/PLAY.php?v=1"

    def parse_listing(self, html, category, *, now=None):
        return []

    def parse_play_page(self, html, item=None) -> ResolvedStream:
        return ResolvedStream(url=MEDIA_URL, headers=dict(MEDIA_HOST_HEADERS), is_direct=True)


def settings_for(proxy: str | None = PROXY, sources: tuple[str, ...] = ("primary",)) -> Settings:
    """The realistic shape: a proxy named, and the lane whose media goes through it named too."""
    return Settings(
        api_token=TOKEN,
        adapters=("primary",),
        media_proxy_url=proxy,
        media_proxy_sources=sources,
    )


def make_client(settings: Settings, transport) -> TestClient:
    storage = Storage(":memory:")
    adapter = StubAdapter("https://source.invalid", lambda path: "")
    storage.ensure_adapter(adapter.name)
    storage.upsert_items([item()])
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    # the settings pick the proxy, the test injects the transport: same wiring as production
    proxy = MediaProxy(settings.media_proxy_url, user_agent="krstream/test", transport=transport)
    app = create_app(settings, storage, {adapter.name: adapter}, http, poller, proxy)
    app.state.proxy = proxy
    return TestClient(app)


def item() -> ContentItem:
    return ContentItem(
        source="primary",
        source_id="v1",
        title="테이블의 주인",
        series_title="테이블의 주인",
        category="drama",
        page_path="/video/token-1",
        data_target="token-1",
    )


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def resolve(client: TestClient) -> dict:
    return client.post("/v1/resolve", json={"source": "primary", "id": "v1"}, headers=auth()).json()


def test_a_proxied_lane_is_handed_back_as_an_address_of_this_service() -> None:
    client = make_client(settings_for(), StubTransport())
    payload = resolve(client)
    assert payload["url"] == f"http://testserver{proxy_path(MEDIA_URL)}"
    assert payload["is_direct"] is True
    # the player is told what to present back, and the source's own headers stay recorded here
    assert payload["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert payload["headers"]["Referer"] == MEDIA_HOST_HEADERS["Referer"]
    assert client.app.state.proxy.headers_for("e8.source.invalid") == MEDIA_HOST_HEADERS


def test_a_lane_the_operator_did_not_name_keeps_its_own_address() -> None:
    client = make_client(settings_for(sources=()), StubTransport())
    assert resolve(client)["url"] == MEDIA_URL


def test_a_service_without_a_proxy_hands_back_the_source_address() -> None:
    client = make_client(settings_for(proxy=None), StubTransport())
    payload = resolve(client)
    assert payload["url"] == MEDIA_URL
    assert "Authorization" not in payload["headers"]


# -- the app: the passthrough itself ----------------------------------------


def media_path() -> str:
    return proxy_path(MEDIA_URL)


def test_a_media_address_is_streamed_back_through_the_proxy() -> None:
    transport = StubTransport((200, {"content-type": "video/mp2t"}, b"segment-bytes"))
    client = make_client(settings_for(), transport)
    resolve(client)
    transport.queue.append((200, {"content-type": "video/mp2t"}, b"segment-bytes"))
    response = client.get(SEGMENT_PATH, headers=auth())
    assert response.status_code == 200
    assert response.content == b"segment-bytes"
    assert transport.calls[-1][0] == "https://e8.source.invalid/A/x/seg-0001.ts"


def test_a_media_address_needs_the_same_token_as_everything_else() -> None:
    client = make_client(settings_for(), StubTransport())
    resolve(client)
    assert client.get(media_path()).status_code == 401
    assert client.get(media_path(), headers={"Authorization": "Bearer nope"}).status_code == 403


def test_a_range_request_reaches_the_source_with_the_source_headers_on_it() -> None:
    transport = StubTransport(
        (206, {"content-type": "video/mp2t", "Content-Range": "bytes 0-3/9"}, b"segs")
    )
    client = make_client(settings_for(), transport)
    resolve(client)  # the click records what the media host expects
    response = client.get(media_path(), headers=dict(auth(), Range="bytes=0-3"))
    assert response.status_code == 206
    assert response.content == b"segs"
    assert response.headers["content-range"] == "bytes 0-3/9"
    sent = transport.calls[-1][1]
    assert sent["Range"] == "bytes=0-3"
    assert sent["Referer"] == MEDIA_HOST_HEADERS["Referer"]


def test_a_playlist_fetched_through_us_points_its_segments_back_at_us() -> None:
    transport = StubTransport(
        (200, {"content-type": "application/vnd.apple.mpegurl"}, manifest_text().encode())
    )
    client = make_client(settings_for(), transport)
    resolve(client)
    response = client.get(media_path(), headers=auth())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert (
        f"{MOUNT}/e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/seg-0001.ts" in response.text
    )
    assert "https://e8.source.invalid" not in response.text


def test_a_refusal_from_the_media_host_stays_a_refusal() -> None:
    transport = StubTransport((403, {"server": "Nimble/4.0.1-6"}, b""))
    client = make_client(settings_for(), transport)
    resolve(client)
    response = client.get(media_path(), headers=auth())
    assert response.status_code == 403
    assert response.text == "the media host answered HTTP 403"


def test_a_proxy_that_is_not_there_is_a_clean_502() -> None:
    transport = StubTransport(MediaProxyError("media fetch failed: connection refused"))
    client = make_client(settings_for(), transport)
    resolve(client)
    response = client.get(media_path(), headers=auth())
    assert response.status_code == 502
    assert "connection refused" in response.json()["detail"]


def test_an_address_we_never_minted_is_not_proxied() -> None:
    client = make_client(settings_for(), StubTransport())
    resolve(client)  # e8.source.invalid is minted here, nothing else is
    assert client.get(media_path(), headers=auth()).status_code == 200
    assert client.get("/v1/media/other.invalid/x.m3u8", headers=auth()).status_code == 404
    assert client.get(f"{MOUNT}/x/y", headers=auth()).status_code == 404


def test_a_head_request_returns_the_headers_and_no_body() -> None:
    transport = StubTransport(
        (200, {"content-type": "video/mp2t", "Content-Length": "9"}, b"segmentby")
    )
    client = make_client(settings_for(), transport)
    resolve(client)
    response = client.head(media_path(), headers=auth())
    assert response.status_code == 200
    assert response.content == b""
    assert response.headers["content-length"] == "9"
