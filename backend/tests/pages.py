"""Responses the parsers are tested against, built in code instead of captured.

Every page used by the parser tests is generated here from the shape the adapter documents: the same
elements, the same class names, the same links. A generated response is deterministic, reviewable in
a diff, and cannot silently become a fallback the runtime reads; what a live page actually looks like
is recorded in the spike reports and in the project's memory, not as a file in this repository.

The counts are deliberate: a listing large enough to exercise bulk parsing (180 cards, 30 cards, 25
episodes) is generated with a loop, while the first few rows carry the specific values a test asserts.
"""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta

# -- the primary source: a YouPHPTube grid -----------------------------------


def _dotoritv_card(
    *,
    source_id: str,
    data_target: str,
    title: str,
    episode: str | None = None,
    thumb: str = "/thumbs/20261129/card.jpg",
    date_label: str | None = "오늘",
    published_hint: str = "4 시간 전",
    uploader: str = "channel01",
) -> str:
    heading = f"{title} <span>{episode}</span>" if episode is not None else title
    badge = f'<span class="duration">{date_label}</span>' if date_label else ""
    clock = (
        f'<p class="meta"><i class="fa fa-clock-o"></i> {published_hint}</p>'
        if published_hint
        else ""
    )
    user = f'<p class="meta"><i class="fa fa-user"></i> {uploader}</p>' if uploader else ""
    return (
        '<div class="galleryVideo">'
        f'<a class="galleryLink galleryALink" videos_id="{source_id}" '
        f'data-target="{data_target}" href="#">'
        f'<div class="thumbsImage"><img src="{thumb}"></div>'
        f"<h2>{heading}</h2>"
        f"{badge}{clock}{user}"
        "</a>"
        "</div>"
    )


def dotoritv_grid(total: int = 180) -> str:
    """A category grid: the rows the tests assert on first, then a filler spread, plus one repeat.

    The age spread is deliberate: one card inside the last five hours, nineteen more inside the
    day, nineteen inside the week, a hundred and ten inside the month and the rest older — what
    the novelty feed's windows are checked against.
    """
    rows = [
        _dotoritv_card(
            source_id="a497548",
            data_target="a2htd2FzZW9RQkFuTHdpTWVoVTdhbHNYZUxUUVVKaHBsTENsb3UwZTAyOEJEeHVhNDNRUGxxR3ZULzUvKzZIUA",
            title="파이널 테이블",
            episode="12",
            thumb="/thumbs/20261129/telbatlanifcbtj_12.jpg",
            date_label="오늘",
            published_hint="4 시간 전",
            uploader="channel01",
        ),
        _dotoritv_card(
            source_id="a497547",
            data_target="a2htd2FzZW9RQkFuTHdpTWVoVTdhbHNYZUxUUVVKaHBsTENsb3UwZTAyOEJEeHVhNDNRUGxxR3ZULzUvKzZIUQ",
            title="파이널 테이블",
            episode="11",
            thumb="/thumbs/20261128/telbatlanifcbtj_11.jpg",
            date_label="어제",
            published_hint="1 일 전",
            uploader="channel01",
        ),
        _dotoritv_card(
            source_id="a497546",
            data_target="a2htd2FzZW9RQkFuTHdpTWVoVTdhbHNYZUxUUVVKaHBsTENsb3UwZTAyOEJEeHVhNDNRUGxxR3ZULzUvKzZIUg",
            title="문무",
            episode="3",
            thumb="/thumbs/20261129/munmu_03.jpg",
            date_label="2 일 전",
            published_hint="2 일 전",
            uploader="channel02",
        ),
        _dotoritv_card(
            source_id="a497545",
            data_target="a2htd2FzZW9RQkFuTHdpTWVoVTdhbHNYZUxUUVVKaHBsTENsb3UwZTAyOEJEeHVhNDNRUGxxR3ZULzUvKzZIUw",
            title="100일의 거짓말",
            thumb="/thumbs/notfoundThumbs/placeholder.jpg",
            date_label=None,
            published_hint="4 일 전",
            uploader="channel03",
        ),
    ]
    hints = (
        [f"{hour} 시간 전" for hour in range(5, 24)]  # 19, the same day
        + ["1 일 전"] * 3
        + ["2 일 전"] * 3
        + ["3 일 전"] * 4
        + ["4 일 전"] * 3
        + ["5 일 전"] * 2
        + ["6 일 전"]  # 16, inside the week
        + ["1 주 전"] * 30
        + ["2 주 전"] * 30
        + ["3 주 전"] * 25
        + ["4 주 전"] * 25  # 110, inside the month
        + ["1 달 전"] * 31  # the rest, older than any window
    )
    filler = [
        _dotoritv_card(
            source_id=f"a6{index:05d}",
            data_target=f"a2htd2FzZmlsbGVy{index:03d}",
            title=f"시리즈 {index:03d}",
            episode=str(index % 16 + 1),
            thumb=f"/thumbs/2026112{index % 9}/filler_{index:03d}.jpg",
            date_label=None,
            published_hint=hint,
            uploader=f"channel{index % 7:02d}",
        )
        for index, hint in enumerate(hints[: max(0, total - len(rows))])
    ]
    # The last card repeats the first id: a grid may render one row twice, and the parser keeps one.
    repeated = _dotoritv_card(
        source_id="a497548",
        data_target="a2htd2FzZW9RQkFuTHdpTWVoVTdhbHNYZUxUUVVKaHBsTENsb3UwZTAyOEJEeHVhNDNRUGxxR3ZULzUvKzZIUA",
        title="파이널 테이블",
        episode="12",
        thumb="/thumbs/20261129/telbatlanifcbtj_12.jpg",
    )
    return (
        '<html><body><div class="row">'
        + "".join(rows + filler + [repeated])
        + "</div></body></html>"
    )


def dotoritv_play_page() -> str:
    """The player page an anonymous visitor gets once the source hands over its media address."""
    return (
        '<html><body><div class="player">'
        '<video id="vjs_video_3" class="video-js">'
        '<source src="https://e8.source.invalid/A/20261129/TELBATLANIFCBTJ_12.mp4/playlist.m3u8" '
        'type="application/x-mpegURL">'
        "</video></div></body></html>"
    )


def dotoritv_legacy_grid(count: int = 3) -> str:
    """The older gallery template: the anchor links the video's own page, with no navigation key.

    A few archive sections still render this shape. The card is a real card (a ``videos_id`` and a
    title), so the parser must keep it, but the only address it has is the page it links.
    """
    rows = "".join(
        '<div class="galleryVideo">'
        f'<a class="galleryLink" videos_id="{13507 + index}" '
        f'href="//source.invalid/cat/funny/video/20180322162418279{index:03d}" '
        f'title="아카이브 {index}">'
        '<div class="thumbsImage"><img data-src="/thumbs/Funny/20180322.jpg"></div>'
        '<span class="duration">0:00:00</span>'
        "</a></div>"
        for index in range(count)
    )
    return f'<html><body><div class="row">{rows}</div></body></html>'


def dotoritv_legacy_play_page() -> str:
    """A page of the older template: the media source is server-rendered and signed for 20 minutes.

    The lifetime rides inside ``wmsAuthSign`` as base64, exactly as the edge sends it.
    """
    signature = base64.b64encode(
        b"server_time=12/2/2026 11:25:48 AM&hash_value=example&validminutes=20"
    ).decode()
    return (
        '<html><body><video id="mainVideo" class="video-js">'
        '<source src="http://e9.source.invalid/v/UCC/20180322/20180322162418279101.mp4/playlist.m3u8'
        f'?wmsAuthSign={signature}" type="application/x-mpegURL">'
        "</video></body></html>"
    )


# -- the Viki lane: the API's JSON -------------------------------------------


def _viki_entry(
    source_id: str,
    kind: str,
    *,
    titles: dict[str, str] | None = None,
    container: dict[str, object] | None = None,
    images: dict[str, object] | None = None,
    number: int | None = None,
    updated_at: str | None = None,
    author: str | None = None,
    blocked: bool = False,
) -> dict[str, object]:
    collection = {"series": "series", "film": "films", "episode": "episodes", "trailer": "trailers"}
    entry: dict[str, object] = {
        "id": source_id,
        "type": kind,
        "titles": titles or {},
        "url": {"api": f"https://api.viki.io/v4/{collection[kind]}/{source_id}.json", "web": ""},
        "images": images or {},
    }
    if container is not None:
        entry["container"] = container
    if number is not None:
        entry["number"] = number
    if updated_at:
        entry["updated_at"] = updated_at
    if author:
        entry["author"] = author
    if blocked:
        entry["blocked"] = True
    return entry


def _viki_poster(source_id: str) -> dict[str, object]:
    return {"poster": {"url": f"https://cdn.cdn.invalid/c/{source_id}/e334811d14.jpg?x=b"}}


def _viki_body(entries: list[dict[str, object]]) -> str:
    return json.dumps({"response": entries, "count": len(entries)}, ensure_ascii=False)


def viki_drama() -> str:
    return _viki_body(
        [
            _viki_entry(
                "41795c",
                "series",
                titles={"ko": "Sample title 01"},
                images=_viki_poster("41795c"),
                updated_at="2026-11-19T02:01:11Z",
            )
        ]
        + [
            _viki_entry(
                f"4178{index}c",
                "series",
                titles={"ko": f"Sample title {index:02d}"},
                images=_viki_poster(f"4178{index}c"),
                updated_at=f"2026-11-{10 + index:02d}T03:00:00Z",
            )
            for index in range(2, 9)
        ]
    )


def viki_variety() -> str:
    entries = [
        _viki_entry(f"4173{index}c", "series", titles={"ko": f"Variety {index:02d}"})
        for index in range(1, 9)
    ]
    entries[0] = _viki_entry("41739c", "series", titles={"ko": "Blocked variety"}, blocked=True)
    return _viki_body(entries)


def viki_movie() -> str:
    entries = [
        _viki_entry(f"3897{index}c", "film", titles={"ko": f"Film {index:02d}"})
        for index in range(1, 9)
    ]
    entries[0] = _viki_entry(
        "38973c",
        "film",
        titles={"ko": "Sample title 02"},
        images=_viki_poster("38973c"),
    )
    entries[2] = _viki_entry("41063c", "film", titles={"ko": "Blocked film"}, blocked=True)
    entries[5] = _viki_entry("40374c", "film", titles={"ko": "Blocked film too"}, blocked=True)
    return _viki_body(entries)


def viki_recent() -> str:
    parent = {"id": "41503c", "titles": {"ko": "Sample title 04"}}
    return _viki_body(
        [
            _viki_entry(
                "1275484v",
                "episode",
                container=parent,
                number=2,
                images={"thumbnails": {"1": {"url": "https://cdn.cdn.invalid/c/1275484v.jpg"}}},
                updated_at="2026-11-29T07:51:52Z",
                author="community04",
            ),
            _viki_entry(
                "1275483v",
                "episode",
                container=parent,
                number=1,
                titles={"ko": "Sample title 03"},
                updated_at="2026-11-22T07:51:52Z",
            ),
            _viki_entry(
                "1274953v",
                "trailer",
                titles={"ko": "Sample title 06"},
                container={"id": "41731c", "titles": {"ko": "Sample title 06"}},
                number=0,
                updated_at="2026-11-20T07:51:52Z",
            ),
        ]
    )


def viki_korean_query() -> str:
    return _viki_body(
        [
            _viki_entry(f"42{index:03d}c", "series", titles={"ko": f"테이블 {index}"})
            for index in range(1, 5)
        ]
    )


def viki_episodes() -> str:
    parent = {"id": "41503c", "titles": {"ko": "Sample title 04"}}
    return _viki_body(
        [
            _viki_entry(
                "1275484v",
                "episode",
                container=parent,
                number=2,
                images={"thumbnails": {"1": {"url": "https://cdn.cdn.invalid/c/1275484v.jpg"}}},
            ),
            _viki_entry(
                "1275483v",
                "episode",
                container=parent,
                number=1,
                images={"thumbnails": {"1": {"url": "https://cdn.cdn.invalid/c/1275483v.jpg"}}},
            ),
        ]
    )


# -- the dramacool lane: WordPress JSON, detail HTML, player chain ------------


def dramacool_home() -> str:
    """The live front page carries the markers the finder requires."""
    return (
        '<html><head><link rel="https://api.w.org/" href="https://source.invalid/wp-json/"></head>'
        '<body><nav><a href="/category/korean-drama/">Korean Drama</a></nav>'
        '<a href="/drama-detail/family-matters-season-2/">Family Matters Season 2</a>'
        "</body></html>"
    )


def dramacool_shell() -> str:
    """A shell front names the lane but carries none of the live markers."""
    return (
        "<html><body><nav><a href='/category/korean-drama/'>Korean Drama</a></nav>"
        "<main><p>Loading…</p></main></body></html>"
    )


def dramacool_categories() -> str:
    return json.dumps(
        [
            {"id": 11, "slug": "korean-drama", "name": "Korean Drama", "count": 40482, "parent": 0},
            {"id": 2, "slug": "korean-movies", "name": "Korean Movies", "count": 1128, "parent": 0},
            {"id": 5, "slug": "uncategorized", "name": "Uncategorized", "count": 9, "parent": 0},
            {"id": 8, "slug": "child-term", "name": "Child", "count": 3, "parent": 11},
            {"id": 9, "slug": "empty-term", "name": "Empty", "count": 0, "parent": 0},
        ],
        ensure_ascii=False,
    )


def dramacool_posts(count: int = 6) -> str:
    rows = [
        {
            "id": 9002,
            "slug": "family-matters-season-2-episode-2",
            "link": "https://source.invalid/family-matters-season-2-episode-2/",
            "date_gmt": "2026-12-18T12:37:08",
            "modified_gmt": "2026-12-18T12:37:08",
            "categories": [11],
            "title": {"rendered": "Family Matters Season 2 &#8211; Episode 2"},
        },
        {
            "id": 9001,
            "slug": "family-matters-season-2-episode-1",
            "link": "https://source.invalid/family-matters-season-2-episode-1/",
            "date_gmt": "2026-12-17T12:37:08",
            "modified_gmt": "2026-12-17T12:37:08",
            "categories": [11],
            "title": {"rendered": "Family Matters Season 2 &#8211; Episode 1"},
        },
    ]
    rows += [
        {
            "id": 8000 + index,
            "slug": f"sample-movie-{index:02d}-2026",
            "link": f"https://source.invalid/sample-movie-{index:02d}-2026/",
            "date_gmt": f"2026-12-{16 - index:02d}T10:00:00",
            "modified_gmt": f"2026-12-{16 - index:02d}T10:00:00",
            "categories": [2],
            "title": {"rendered": f"Sample Movie {index:02d} (2026)"},
        }
        for index in range(1, count - 1)
    ]
    return json.dumps(rows, ensure_ascii=False)


def dramacool_search_empty() -> str:
    return "[]"


def dramacool_series_page() -> str:
    return (
        "<html><body>"
        '<div class="details"><div class="img">'
        '<img src="https://cdn.invalid/wp-content/uploads/2026/12/family-matters-season-2-600x600.webp">'
        "</div></div>"
        '<div class="info">'
        "<h1>Family Matters Season 2 (2026)</h1>"
        "<p><span>Description:</span></p>"
        "<p>Two families share one house and a secret that will not stay buried.</p>"
        "<p><span>Episodes:</span> 2</p>"
        "<p><span>Country:</span> South Korea</p>"
        "</div>"
        '<ul class="list-episode-item-2 all-episode">'
        '<li><a href="https://source.invalid/family-matters-season-2-episode-2/" class="img">'
        '<h3 class="title">Family Matters Season 2 &#8211; Episode 2</h3>'
        '<span class="time">1 day ago</span></a></li>'
        '<li><a href="https://source.invalid/family-matters-season-2-episode-1/" class="img">'
        '<h3 class="title">Family Matters Season 2 &#8211; Episode 1</h3>'
        '<span class="time">2 days ago</span></a></li>'
        "</ul></body></html>"
    )


def dramacool_movie_page() -> str:
    return (
        "<html><body>"
        '<div class="details"><div class="img">'
        '<img src="/wp-content/uploads/2026/12/sample-movie-01-600x600.webp">'
        "</div></div>"
        '<div class="info"><h1>Sample Movie 01 (2026)</h1>'
        "<p><span>Description:</span></p>"
        "<p>A table, a stranger and one long night.</p>"
        "</div></body></html>"
    )


def dramacool_episode_page() -> str:
    return (
        '<html><body><div class="watch">'
        '<iframe src="https://player.invalid/kisskh/abc123" allowfullscreen></iframe>'
        "</div></body></html>"
    )


def dramacool_embed_page() -> str:
    payload = {
        "sourceUrl": "/kisskh/abc123/source",
        "design": "jwplayer",
        "autoplay": False,
    }
    return (
        '<html><body><script id="player-payload" type="application/json">'
        + json.dumps(payload)
        + "</script></body></html>"
    )


def dramacool_source_ok() -> str:
    return json.dumps(
        {
            "status": "ok",
            "source": "https://player.invalid/vid/abc/def/master.m3u8",
            "type": "hls",
            "tracks": [
                {
                    "file": "https://player.invalid/sub/abc/master.en.srt",
                    "label": "English",
                    "kind": "captions",
                    "default": False,
                },
                {
                    "file": "https://player.invalid/sub/abc/master.ar.srt",
                    "label": "Arabic",
                    "kind": "captions",
                    "default": False,
                },
            ],
        }
    )


def dramacool_source_busy() -> str:
    return json.dumps(
        {
            "status": "error",
            "code": 503,
            "message": "This episode is temporarily unavailable - retry shortly.",
            "retryable": True,
        }
    )


# -- the nunoo lane: server-rendered grids, program pages, embeds, search ----


def nunoo_listing(count: int = 30) -> str:
    cards = [
        '<li><a href="/all/program_view.php?id=2752">'
        '<span class="new-badge">N</span>'
        '<img src="https://backend.invalid/data/thumb/2752.jpg">'
        "<strong>신빨토크쇼 귀묘한 이야기 2 (2026)</strong>"
        "</a></li>"
    ]
    cards += [
        f'<li><a href="/all/program_view.php?id={2800 + index}">'
        '<span class="new-badge">N</span>'
        f'<img src="https://backend.invalid/data/thumb/{2800 + index}.jpg">'
        f"<strong>샘플 프로그램 {index:02d}</strong>"
        "</a></li>"
        for index in range(2, count + 1)
    ]
    return '<html><body><ul class="movie-list">' + "".join(cards) + "</ul></body></html>"


def nunoo_program_page(count: int = 25) -> str:
    ids = [68419, 68054] + [68054 - index * 13 for index in range(1, count - 1)]
    rows = []
    for index, episode_id in enumerate(ids[:count]):
        stamp = (date(2026, 11, 30) - timedelta(days=7 * index)).isoformat()
        rows.append(
            '<li data-filter="episode">'
            f'<a href="/all/program_view.php?id=2752&amp;epi_id={episode_id}">'
            f'<img src="https://backend.invalid/data/thumb/{episode_id}.jpg">'
            "<h2>"
            f'<a href="/all/program_view.php?id=2752&amp;epi_id={episode_id}">'
            f"신빨토크쇼 귀묘한 이야기 2 {stamp}"
            "</a></h2></a></li>"
        )
    return (
        "<html><body>"
        '<iframe src="https://backend.invalid/stream/getPlayer/92943" '
        'width="640" height="360" frameborder="0" allowfullscreen></iframe>'
        '<ul class="episode-list">' + "".join(rows) + "</ul>"
        "</body></html>"
    )


def nunoo_embed_page() -> str:
    return (
        "<html><body><script>"
        'var hls_url = "https://cdn.invalid/260107/'
        '0bd02506048cc39180b32a45ab3b422c90dd57af765c9f62f6e3bc1a9be1be7b.mp4";'
        "var player = videojs('player');"
        "</script></body></html>"
    )


def nunoo_search_korean() -> str:
    def block(program_id: int, title: str) -> str:
        return (
            '<div class="info">'
            f'<img src="https://backend.invalid/data/thumb/{program_id}.jpg">'
            f'<h2><a href="/all/program_view.php?id={program_id}">{title}</a></h2>'
            "<p>드라마 · 줄거리</p>"
            "</div>"
        )

    return (
        '<html><body><div class="search-result">'
        + block(8801, "샘플 드라마")
        + block(8685, "파이널 테이블")
        + block(8802, "샘플 예능")
        + "</div></body></html>"
    )


# -- search answers the domain finder reads ----------------------------------


def _link(url: str) -> str:
    return f'<a href="{url}">{url}</a>'


def _bing_redirect(target: str) -> str:
    encoded = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    return f'<a href="https://www.bing.com/ck/a?u=a1{encoded}">result</a>'


def discovery_search_dotoritv() -> str:
    return (
        "<html><body>"
        + _link("https://dotoritv.invalid/")
        + _link("https://a-different-instance.invalid/")
        + _link("https://search.brave.com/search?q=dotoritv")
        + _link("https://wikipedia.org/wiki/YouPHPTube")
        + _link("https://youtube.com/watch?v=1")
        + "</body></html>"
    )


def discovery_search_nunoo() -> str:
    return (
        "<html><body>"
        + _link("https://nooo-mirror.invalid/all/program_list.php")
        + _link("https://nunutv.invalid/")
        + _link("https://namu.wiki/w/누누티비")
        + _link("https://www.bing.com/search?q=누누티비")
        + _link("https://t.me/somechannel")
        + "</body></html>"
    )


def discovery_search_dramacool() -> str:
    return (
        "<html><body>"
        + _link("https://shell-front.invalid/")
        + _link("https://live-front.invalid/")
        + "</body></html>"
    )


def discovery_bing_redirect() -> str:
    return (
        "<html><body>"
        + _bing_redirect("https://nooo-front.invalid/all/program_list.php")
        + "</body></html>"
    )


def discovery_search_nunoo_trackers() -> str:
    """A search for the rotating family answers address lists, and engines to leave alone."""
    return (
        "<html><body>"
        + _link("https://address-list.invalid/nooo")
        + _link("https://list-two.invalid/korean-tv")
        + _link("https://list-three.invalid/links")
        + _link("https://list-four.invalid/links")
        + _link("https://namu.wiki/w/누누티비")
        + _link("https://t.me/somechannel")
        + "</body></html>"
    )


def discovery_tracker_address_list() -> str:
    return (
        "<html><body>"
        + _link("https://nooo-front.invalid/all/program_list.php")
        + _link("https://old-front.invalid/all/program_list.php")
        + "</body></html>"
    )


def dotoritv_nav() -> str:
    """The front page's own category navigation: each section twice, English then Korean."""
    rows = [
        ("drama", "Drama", "드라마"),
        ("variety", "Variety", "연예/오락"),
        ("news", "News", "시사/교양"),
        ("movie", "Movies", "영화"),
        ("golf", "Golf", "골프"),
    ]
    anchors = "".join(
        f'<li><a href="/cat/{key}">{english}</a><a href="/cat/{key}">{korean}</a></li>'
        for key, english, korean in rows
    )
    return (
        '<html><body><nav class="navbar"><ul>'
        f'<li><a href="/">Home</a></li>{anchors}'
        '<li><a href="/trending">Trending</a></li>'
        "</ul></nav></body></html>"
    )


def dotoritv_nav_after_a_rotation() -> str:
    """The same source on a later day: one section renamed, one dropped, one added."""
    rows = [
        ("drama", "Drama", "드라마"),
        ("variety", "Variety", "연예/오락"),
        ("movie", "Movies", "영화"),
        ("documentary", "Documentary", "다큐멘터리"),
    ]
    anchors = "".join(
        f'<li><a href="/cat/{key}">{english}</a><a href="/cat/{key}">{korean}</a></li>'
        for key, english, korean in rows
    )
    return f"<html><body><nav><ul>{anchors}</ul></nav></body></html>"


def nunoo_nav() -> str:
    """The mirror family's own browse navigation: the all-content lane plus its sections."""
    rows = [
        (None, "전체보기"),
        ("kr_movie", "한국영화"),
        ("drama", "드라마"),
        ("entertainment", "예능프로그램"),
        ("documentary", "다큐/시사"),
    ]
    anchors = []
    for section, label in rows:
        href = "/all/program_list.php" + (f"?section={section}" if section else "")
        anchors.append(f'<li><a href="{href}">{label}</a></li>')
    # Sort controls and pagination share the page and must not become categories.
    anchors.append('<li><a href="/all/program_list.php?sort=hit">인기순</a></li>')
    anchors.append('<li><a href="/all/program_list.php?page=2">2</a></li>')
    return f'<html><body><div class="gnb"><ul>{"".join(anchors)}</ul></div></body></html>'


__all__ = [
    "discovery_bing_redirect",
    "discovery_search_dotoritv",
    "discovery_search_dramacool",
    "discovery_search_nunoo",
    "discovery_search_nunoo_trackers",
    "discovery_tracker_address_list",
    "dotoritv_grid",
    "dotoritv_nav",
    "dotoritv_nav_after_a_rotation",
    "dotoritv_play_page",
    "dramacool_categories",
    "dramacool_embed_page",
    "dramacool_episode_page",
    "dramacool_home",
    "dramacool_movie_page",
    "dramacool_posts",
    "dramacool_search_empty",
    "dramacool_series_page",
    "dramacool_shell",
    "dramacool_source_busy",
    "dramacool_source_ok",
    "nunoo_embed_page",
    "nunoo_listing",
    "nunoo_nav",
    "nunoo_program_page",
    "nunoo_search_korean",
    "viki_drama",
    "viki_episodes",
    "viki_korean_query",
    "viki_movie",
    "viki_recent",
    "viki_variety",
]
