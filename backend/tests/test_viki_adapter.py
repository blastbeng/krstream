"""The Viki lane, tested offline on bodies built in code.

No test here touches the network and no source response is kept in this repository: the parser is
handed a small literal, and the live path is exercised through an injected fetch that records the
request the adapter would make. The client identifier is a credential supplied by a stand-in
provider: nothing in this repository carries its value.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from krstream.adapters import build_adapters
from krstream.adapters import viki as lane
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceGone
from krstream.adapters.viki import VikiAdapter, pick_title
from krstream.api import create_app
from krstream.config import Settings
from krstream.credentials import Credential, CredentialProvider
from krstream.httpclient import HttpClient
from krstream.models import Category, series_key
from krstream.poller import Poller
from krstream.storage import Storage

BASE_URL = "https://api.invalid"
CLIENT_ID = "test-client"
TOKEN = "x" * 24
AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:admin").decode("ascii")}


class FakeCredentials:
    """A stand-in for the provider: one value, never written in the repository."""

    def __init__(self, value: str | None = CLIENT_ID) -> None:
        self.value = value
        self.asked: list[tuple[str, str]] = []

    def get(self, source: str, name: str, **_):  # noqa: ANN003 - mirrors the real signature
        self.asked.append((source, name))
        if self.value is None:
            return None
        return Credential(
            source=source,
            name=name,
            value=self.value,
            provenance="host",
            verified_at=datetime.now(UTC),
        )


def _lane(adapter: VikiAdapter, key: str) -> Category:
    for category in adapter.lanes():
        if category.key == key:
            return category
    raise AssertionError(f"no lane {key!r}")


@pytest.fixture()
def adapter() -> VikiAdapter:
    return VikiAdapter(BASE_URL, credentials=FakeCredentials())


def _fetcher(bodies: dict[str, str]) -> tuple[list[str], object]:
    """A fetch that records the URL and answers with the body registered for it."""
    calls: list[str] = []

    def fetch(url: str) -> str:
        calls.append(url)
        for marker, body in bodies.items():
            if marker in url:
                return body
        raise AssertionError(f"unexpected request: {url}")

    return calls, fetch


# -- addressing -------------------------------------------------------------


def test_the_browse_lanes_are_the_requests_this_lane_makes(adapter: VikiAdapter) -> None:
    assert [category.key for category in adapter.lanes()] == [
        "drama",
        "variety",
        "movie",
        "recent",
    ]
    assert adapter.listing_path(_lane(adapter, "drama")) == (
        f"/v4/search.json?app={CLIENT_ID}&per_page=40&term=drama"
    )
    assert adapter.listing_path(_lane(adapter, "movie")) == (
        f"/v4/search.json?app={CLIENT_ID}&per_page=40&term=movie"
    )
    assert adapter.listing_path(_lane(adapter, "recent")) == (
        f"/v4/videos.json?app={CLIENT_ID}&per_page=40"
    )


def test_an_unknown_lane_fails_loudly(adapter: VikiAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.listing_path(Category(key="golf", title="golf"))


def test_the_request_carries_no_signature(adapter: VikiAdapter) -> None:
    """The API answers a client id alone today; nothing is signed, and no secret is kept to sign."""
    query = parse_qs(urlsplit(adapter.listing_path(_lane(adapter, "drama"))).query)
    assert "app" in query
    assert "sign" not in query
    assert "t" not in query


def test_korean_input_travels_encoded_in_the_query(adapter: VikiAdapter) -> None:
    path = adapter.search_request_path("테이블")
    assert path.startswith("/v4/search.json?")
    assert "term=%ED%85%8C%EC%9D%B4%EB%B8%94" in path
    assert "sign=" not in path


# -- the credential is the host's, not the file's ---------------------------


def test_a_lane_without_a_client_id_refuses_loudly(viki_drama: str) -> None:
    calls, fetch = _fetcher({"term=drama": viki_drama})
    adapter = VikiAdapter(BASE_URL, fetch)  # no credential provider at all
    with pytest.raises(AdapterUnsupported):
        adapter.fetch_listing(Category(key="drama", title="drama"))
    assert calls == []


def test_a_refused_client_id_is_reported_not_retried_blind(viki_drama: str) -> None:
    calls, fetch = _fetcher({"term=drama": viki_drama})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials(value=None))
    with pytest.raises(AdapterError):
        adapter.fetch_listing(Category(key="drama", title="drama"))
    assert calls == []


def test_the_client_id_is_read_from_the_provider_public_client_and_proved(
    viki_drama: str,
) -> None:
    """Nothing is compiled in: the provider's own web client names candidates, the API picks one.

    The page also ships identifiers for its analytics, so this is a proof, not a scrape: the first
    candidate is refused by the API, the second is accepted, and the accepted one is cached with its
    provenance instead of being re-read on every request.
    """
    page = (
        '<script>window.__c={"APP_ID":"analytics1"}</script>'
        '<script>window.__c={"APP_ID":"browser1"}</script>'
    )
    calls, fetch = _fetcher(
        {
            "viki.com": page,
            "app=analytics1": '{"error":"invalid app","vcode":8004}',
            "app=browser1": '{"more":true,"response":[{"id":"1v"}]}',
        }
    )
    storage = Storage(":memory:")
    credentials = CredentialProvider(storage, env={})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=credentials)

    assert adapter.app_id() == "browser1"
    status = credentials.status("viki", "app_id")
    assert status["present"] is True
    assert status["provenance"] == "public-client"
    assert calls[0] == VikiAdapter.web_client_url
    assert any("app=browser1" in url for url in calls)

    calls.clear()
    assert adapter.app_id() == "browser1"
    assert calls == []


def test_a_host_variable_named_like_the_constant_is_never_used(viki_drama: str) -> None:
    """§13.2b.4: a public client constant has no operator path, even when the name matches."""
    page = '<script>window.__c={"APP_ID":"browser1"}</script>'
    calls, fetch = _fetcher(
        {
            "viki.com": page,
            "app=browser1": '{"more":true,"response":[{"id":"1v"}]}',
        }
    )
    credentials = CredentialProvider(Storage(":memory:"), env={"VIKI_APP_ID": "not-a-credential"})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=credentials)

    assert adapter.app_id() == "browser1"
    assert credentials.status("viki", "app_id")["provenance"] == "public-client"


def test_a_public_client_without_an_accepted_identifier_is_reported_not_guessed() -> None:
    calls, fetch = _fetcher({"viki.com": "<html>no identifier here</html>"})
    credentials = CredentialProvider(Storage(":memory:"), env={})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=credentials)

    with pytest.raises(AdapterError, match="no client id"):
        adapter.app_id()
    assert credentials.status("viki", "app_id")["present"] is False
    assert calls == [VikiAdapter.web_client_url]


def test_the_api_reports_a_lane_without_its_credential_as_degraded(viki_drama: str) -> None:
    calls, fetch = _fetcher({"term=drama": viki_drama})
    adapter = VikiAdapter(BASE_URL, fetch)
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    credentials = CredentialProvider(env={})
    settings = Settings(adapters=(adapter.name,))
    client = TestClient(
        create_app(
            settings,
            storage,
            {adapter.name: adapter},
            http,
            poller,
            credentials=credentials,
        )
    )

    health = client.get("/v1/health", headers=AUTH).json()
    assert health["status"] == "degraded"
    assert [entry["name"] for entry in health["credentials"]] == ["app_id"]
    assert health["credentials"][0]["present"] is False
    assert CLIENT_ID not in str(health)
    assert calls == []


# -- the language of a title ------------------------------------------------


def test_the_korean_title_is_the_one_shown() -> None:
    def entry(**titles: str) -> dict[str, object]:
        return {"titles": dict(titles)}

    assert pick_title(entry(it="Italiano", en="English", ko="한국어")) == "한국어"
    assert pick_title(entry(it="Italiano", en="English")) == "English"
    assert pick_title(entry(it="Italiano")) == "Italiano"
    assert pick_title(entry()) == ""
    assert pick_title({}) == ""


# -- parsing the committed captures -----------------------------------------


def test_browse_lane_parses_a_whole_response(adapter: VikiAdapter, viki_drama: str) -> None:
    items = adapter.parse_listing(viki_drama, "drama")
    assert len(items) == 8
    first = items[0]
    assert first.source == "viki"
    assert first.source_id == "41795c"
    assert first.title == "Sample title 01"
    assert first.series_title == "Sample title 01"
    assert first.category == "drama"
    assert first.page_path == "/v4/series/41795c.json"
    assert first.thumb_url == "https://cdn.cdn.invalid/c/41795c/e334811d14.jpg?x=b"
    assert first.published_at == datetime(2026, 11, 19, 2, 1, 11, tzinfo=UTC)
    assert first.episode_no is None
    assert first.episode_label is None
    assert first.uploader is None
    assert first.series_key == series_key("viki", first.series_title)


def test_rows_the_source_will_not_serve_are_not_offered(
    adapter: VikiAdapter, viki_variety: str, viki_movie: str
) -> None:
    variety = {item.source_id for item in adapter.parse_listing(viki_variety, "variety")}
    assert len(variety) == 7  # eight rows listed, one of them blocked
    assert "41739c" not in variety
    films = {item.source_id for item in adapter.parse_listing(viki_movie, "movie")}
    assert len(films) == 6  # eight rows listed, two of them blocked
    assert {"41063c", "40374c"}.isdisjoint(films)


def test_the_recent_lane_keeps_the_order_the_api_gave(
    adapter: VikiAdapter, viki_recent: str
) -> None:
    ids = [item.source_id for item in adapter.parse_listing(viki_recent, "recent")]
    assert ids == ["1275484v", "1275483v", "1274953v"]


def test_a_film_row_is_a_row_of_its_own(adapter: VikiAdapter, viki_movie: str) -> None:
    items = adapter.parse_listing(viki_movie, "movie")
    assert len(items) == 6  # the captures list eight, two of them blocked
    first = items[0]
    assert first.source_id == "38973c"
    assert first.page_path == "/v4/films/38973c.json"
    assert first.title == first.series_title == "Sample title 02"


def test_a_korean_query_answers_from_the_same_endpoint(
    adapter: VikiAdapter, viki_korean_query: str
) -> None:
    items = adapter.parse_listing(viki_korean_query, "search")
    assert len(items) == 4
    assert all(item.category == "search" for item in items)


def test_an_episode_without_a_name_uses_its_parents(adapter: VikiAdapter, viki_recent: str) -> None:
    by_id = {item.source_id: item for item in adapter.parse_listing(viki_recent, "recent")}
    episode = by_id["1275484v"]
    assert episode.episode_no == 2
    assert episode.title == "Sample title 04"  # the parent's title, the row has none of its own
    assert episode.series_title == "Sample title 04"
    assert episode.episode_label == "Episode 2"  # no name to show, so the number is shown
    assert episode.data_target == "41503c"  # the source's own parent id
    assert episode.uploader == "community04"
    assert episode.published_at == datetime(2026, 11, 29, 7, 51, 52, tzinfo=UTC)


def test_a_titled_episode_keeps_its_own_name(adapter: VikiAdapter, viki_recent: str) -> None:
    by_id = {item.source_id: item for item in adapter.parse_listing(viki_recent, "recent")}
    trailer = by_id["1274953v"]
    assert trailer.title == "Sample title 06"
    assert trailer.series_title == "Sample title 06"
    assert trailer.episode_no == 0
    assert trailer.episode_label == "Sample title 06"
    assert trailer.data_target == "41731c"


def test_episodes_of_one_series_share_their_parent(
    adapter: VikiAdapter, viki_episodes: str
) -> None:
    items = adapter.parse_listing(viki_episodes, "recent")
    assert [item.source_id for item in items] == ["1275484v", "1275483v"]
    assert {item.data_target for item in items} == {"41503c"}
    assert all(item.episode_label == f"Episode {item.episode_no}" for item in items)
    assert all(
        item.thumb_url and item.thumb_url.startswith("https://cdn.cdn.invalid/") for item in items
    )


# -- the live path, exercised through an injected fetch ---------------------


def test_the_live_browse_request_asks_the_configured_host(viki_drama: str) -> None:
    calls, fetch = _fetcher({"term=drama": viki_drama})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials())
    items = adapter.fetch_listing(_lane(adapter, "drama"))
    assert len(items) == 8
    query = parse_qs(urlsplit(calls[0]).query)
    assert urlsplit(calls[0]).scheme == "https"
    assert urlsplit(calls[0]).netloc == "api.invalid"  # the configured base URL decides the host
    assert query["app"] == [CLIENT_ID]
    assert query["per_page"] == ["40"]
    assert query["term"] == ["drama"]
    assert "sign" not in query


def test_live_search_sends_korean_input_through_the_query(viki_korean_query: str) -> None:
    calls, fetch = _fetcher({"term=%ED%85%8C": viki_korean_query})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials())
    items = adapter.search("테이블")
    assert len(items) == 4
    query = parse_qs(urlsplit(calls[0]).query)
    assert query["term"] == ["테이블"]
    assert query["app"] == [CLIENT_ID]


def test_an_empty_query_is_refused_before_the_request(adapter: VikiAdapter) -> None:
    with pytest.raises(AdapterError):
        adapter.search("   ")


# -- playback: the source's own player page ---------------------------------

# The shape the player page ships: the stream address JSON-escaped, the tracks in the two shapes the
# page uses. Small hand-written literal, as §12 requires; the live page is only ever read on the box.
PLAY_PAGE = (
    '{"queue": [{"type": "video", "url": "https://manifest.invalid/v1/master.m3u8'
    '?h_country=it\\u0026sig=abc"}],'
    ' "subtitles": [{"srclang": "it", "src": "https://cdn.invalid/it.vtt"},'
    ' {"srclang": "en", "src": "https://cdn.invalid/en.vtt"}],'
    ' "track_list": [{"src": "https://cdn.invalid/ko.vtt", "srclang": "ko"}]}'
)

CLEAR_MASTER = (
    "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nv360/prog_index.m3u8\n"
)
CLEAR_VARIANT = (
    "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\nseg0.ts\n#EXT-X-ENDLIST\n"
)
FAIRPLAY_VARIANT = (
    "#EXTM3U\n#EXT-X-VERSION:6\n"
    '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://key.invalid/1",KEYFORMAT="com.apple.streamingkeydelivery"\n'
    "#EXTINF:6.0,\nseg0.ts\n#EXT-X-ENDLIST\n"
)
WIDEVINE_MANIFEST = (
    '<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period><AdaptationSet>'
    '<ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011" value="cenc"/>'
    '<ContentProtection schemeIdUri="urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95"/>'
    '<ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>'
    "</AdaptationSet></Period></MPD>"
)


def test_the_player_page_names_the_stream_and_its_tracks(adapter: VikiAdapter) -> None:
    stream = adapter.parse_play_page(PLAY_PAGE)
    assert stream.url == "https://manifest.invalid/v1/master.m3u8?h_country=it&sig=abc"
    assert [track.lang for track in stream.subtitles] == ["en", "it", "ko"]
    assert stream.headers["Referer"] == adapter.web_client_url


def test_a_page_that_embeds_no_stream_fails_loudly(adapter: VikiAdapter) -> None:
    for body in ("{}", '{"queue": []}', '{"queue": [{"type": "audio", "url": "x"}]}'):
        with pytest.raises(SourceGone):
            adapter.parse_play_page(body)


def test_an_episode_asks_for_its_own_player_page_on_the_web_client(
    adapter: VikiAdapter, viki_episodes: str
) -> None:
    """The catalogue is read from the API; the player page belongs to the web client.

    Asking the API host for a page path answers 400 — the lane must name the page where it lives,
    which is the web client's own address and never the base the finder resolved.
    """
    item = adapter.parse_listing(viki_episodes, "drama")[0]
    path = adapter.play_path(item)
    assert urlsplit(path).netloc == urlsplit(adapter.web_client_url).netloc
    assert urlsplit(path).netloc != urlsplit(adapter.base_url).netloc
    assert path.endswith(f"/videos/{item.source_id}")


def test_a_series_row_is_not_a_player_page(adapter: VikiAdapter, viki_drama: str) -> None:
    """A container row is what an episode belongs to; asking for its page reads the wrong resource."""
    item = next(
        row for row in adapter.parse_listing(viki_drama, "drama") if not row.source_id.endswith("v")
    )
    with pytest.raises(AdapterUnsupported):
        adapter.play_path(item)


def test_a_clear_stream_is_answered_as_the_stream(adapter: VikiAdapter, viki_episodes: str) -> None:
    item = adapter.parse_listing(viki_episodes, "drama")[0]
    _, fetch = _fetcher(
        {"videos/": PLAY_PAGE, "master.m3u8": CLEAR_MASTER, "prog_index.m3u8": CLEAR_VARIANT}
    )
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials())
    stream = adapter.resolve(item)
    assert stream.url.startswith("https://manifest.invalid/v1/master.m3u8?")
    assert [track.lang for track in stream.subtitles] == ["en", "it", "ko"]


def test_a_protected_stream_is_refused_naming_the_protection(
    adapter: VikiAdapter, viki_episodes: str
) -> None:
    """The licence is issued only to a signed app client, so there is no route to hand over."""
    item = adapter.parse_listing(viki_episodes, "drama")[0]
    _, fetch = _fetcher(
        {"videos/": PLAY_PAGE, "master.m3u8": CLEAR_MASTER, "prog_index.m3u8": FAIRPLAY_VARIANT}
    )
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials())
    with pytest.raises(AdapterUnsupported) as refused:
        adapter.resolve(item)
    assert "fairplay" in str(refused.value)


def test_a_protection_is_read_from_either_manifest_shape(adapter: VikiAdapter) -> None:
    assert lane.protected_key_systems(CLEAR_VARIANT) == ()
    assert lane.protected_key_systems(FAIRPLAY_VARIANT) == ("fairplay",)
    assert lane.protected_key_systems(WIDEVINE_MANIFEST) == ("playready", "widevine")


# -- a source that changes must fail loudly ---------------------------------


def test_a_response_that_changed_shape_fails_loudly(adapter: VikiAdapter) -> None:
    for body in (
        "[]",
        "<html><body>Not found</body></html>",
        '{"error": "invalid app", "vcode": 8004}',
        '{"response": []}',
        '{"response": [{"id": "x1", "type": "series", "blocked": true}]}',
        '{"response": [{"id": "x2", "type": "channel"}]}',
    ):
        with pytest.raises(SourceGone):
            adapter.parse_listing(body, "drama")


# -- the lane as the product sees it ----------------------------------------


def test_the_poll_loop_can_drive_this_lane(
    viki_drama: str, viki_variety: str, viki_movie: str, viki_recent: str
) -> None:
    calls, fetch = _fetcher(
        {
            "term=drama": viki_drama,
            "term=variety": viki_variety,
            "term=movie": viki_movie,
            "videos.json": viki_recent,
        }
    )
    adapter = build_adapters(enabled=[lane.SOURCE], fetch=fetch, credentials=FakeCredentials())[
        lane.SOURCE
    ]
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    poller = Poller(storage, {adapter.name: adapter}, HttpClient(user_agent="krstream/test"))

    first = poller.poll(adapter.name)
    assert first.ok is True
    assert first.categories_ok == 4
    assert first.new == first.seen == 24  # 8 + 7 + 6 + 3 rows; the rest the source will not serve
    assert storage.stats()["items"] == 24
    assert len(calls) == 4

    second = poller.poll(adapter.name)
    assert second.new == 0
    assert second.updated == 0
    assert storage.stats()["items"] == 24


def test_the_api_answers_for_this_lane_end_to_end(viki_drama: str) -> None:
    calls, fetch = _fetcher({"term=%ED%85%8C": viki_drama})
    adapter = VikiAdapter(BASE_URL, fetch, credentials=FakeCredentials())
    storage = Storage(":memory:")
    storage.ensure_adapter(adapter.name)
    storage.upsert_items(adapter.parse_listing(viki_drama, "drama"))
    http = HttpClient(user_agent="krstream/test")
    poller = Poller(storage, {adapter.name: adapter}, http)
    settings = Settings(
        adapters=(adapter.name,),
    )
    client = TestClient(create_app(settings, storage, {adapter.name: adapter}, http, poller))

    assert client.get("/v1/health", headers=AUTH).json()["status"] == "ok"

    new = client.get("/v1/new", params={"since": "2000-01-01T00:00:00+00:00"}, headers=AUTH).json()
    assert len(new["items"]) == 8  # the novelty feed works off the stamps this source carries
    assert {entry["source"] for entry in new["items"]} == {lane.SOURCE}

    search = client.get("/v1/search", params={"q": "테이블"}, headers=AUTH).json()
    assert search["items"] == []  # nothing on disk matches, so only the live answer counts
    assert [entry["source"] for entry in search["live"]] == [lane.SOURCE] * 8
    assert calls, "a search on this lane asks the source"

    resolve = client.post("/v1/resolve", json={"source": lane.SOURCE, "id": "41795c"}, headers=AUTH)
    assert resolve.status_code == 501
    assert "episode" in resolve.json()["detail"]
