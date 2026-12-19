"""Secondary lane: dramacool, read live from its WordPress-backed front.

The source publishes its own category list and post feed as JSON under its WordPress REST root,
and its detail pages as server-rendered HTML carrying the poster, synopsis and episode list. The
player is a two-hop chain: the episode page names an embed iframe, the embed page carries a JSON
player payload naming its source endpoint, and that endpoint answers with the HLS URL and subtitle
tracks. Every request after the episode page needs the referer the source itself named; the media
and subtitle host refuses a request without it.

The parsers below are pure: they read a response already in memory and never touch the network.
"""

from __future__ import annotations

import html as html_module
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from krstream.adapters.base import AdapterError, SourceAdapter, SourceGone
from krstream.htmltree import Node, parse_html
from krstream.models import Category, ContentItem, ResolvedStream, Subtitle, classify_kind

SOURCE = "dramacool"
SEARCH_CATEGORY = "search"

CATEGORIES_PAGE = "/wp-json/wp/v2/categories?per_page=100&_fields=id,slug,name,count,parent"
POSTS_FIELDS = "id,slug,link,date_gmt,modified_gmt,categories,title"
PER_PAGE = 40
SEARCH_PER_PAGE = 20
# Search is answered live; only the first few distinct series are opened for their poster and
# synopsis so one query stays a small, bounded number of requests.
SEARCH_METADATA_BUDGET = 12
# The source's own player sometimes answers "busy, retry" while its upstream is warming up.
SOURCE_LOOKUPS = 3

_TAG = re.compile(r"<[^>]+>")
_EPISODE = re.compile(r"\bEpisode\s+(?P<number>\d+)\b", re.IGNORECASE)
_EPISODE_SLUG = re.compile(r"-episode-\d+(?:-(?:end|final))?$", re.IGNORECASE)
_DETAIL = "/drama-detail/{slug}/"
_LANGUAGE_SUFFIX = re.compile(r"\.([A-Za-z]{2,3}(?:-[A-Za-z]{2})?)\.(?:srt|vtt|ass)$")
_LABEL_LANGS = {
    "arabic": "ar",
    "chinese": "zh",
    "english": "en",
    "french": "fr",
    "german": "de",
    "hindi": "hi",
    "indonesian": "id",
    "italian": "it",
    "japanese": "ja",
    "khmer": "km",
    "korean": "ko",
    "malay": "ms",
    "portuguese": "pt",
    "spanish": "es",
    "tagalog": "tl",
    "thai": "th",
    "turkish": "tr",
    "vietnamese": "vi",
}
_INFO_LABELS = (
    "also known",
    "cast",
    "country",
    "director",
    "duration",
    "episodes",
    "genre",
    "native title",
    "released",
    "status",
)


class PlayerError(AdapterError):
    """The source's player endpoint refused or was temporarily unavailable."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class SeriesPage:
    title: str
    poster: str | None
    description: str
    episodes: tuple[ContentItem, ...]


def _clean_title(raw: Any) -> str:
    if isinstance(raw, dict):
        raw = raw.get("rendered")
    text = "" if raw is None else str(raw)
    return " ".join(html_module.unescape(_TAG.sub(" ", text)).split())


def _split_episode(title: str, fallback_series: str = "") -> tuple[str, int | None, str | None]:
    match = _EPISODE.search(title)
    if match is None:
        return title, None, None
    number = int(match.group("number"))
    prefix = title[: match.start()].strip(" -–—:")
    series = prefix or fallback_series or title
    return series, number, f"Ep {number}"


def _slug_from(url: str) -> str:
    parts = [part for part in urlsplit(url).path.split("/") if part]
    return parts[-1] if parts else ""


def _path_from(link: str, slug: str) -> str:
    path = urlsplit(link).path
    if path:
        return path
    return f"/{slug}/" if slug else "/"


def _series_slug(item: ContentItem) -> str:
    raw = item.source_id or _slug_from(item.page_path)
    return _EPISODE_SLUG.sub("", raw)


def _posts_path(term_id: int) -> str:
    return (
        f"/wp-json/wp/v2/posts?categories={term_id}&per_page={PER_PAGE}"
        f"&orderby=date&order=desc&_fields={POSTS_FIELDS}"
    )


def parse_stamp(value: Any) -> datetime | None:
    """Read a WordPress GMT stamp; an unreadable value becomes ``None``, never a guess."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def parse_categories(body: str) -> list[Category]:
    """The source's live categories, with the path that lists each one."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as error:
        raise SourceGone(f"{SOURCE}: the category response is not JSON ({error})") from error
    if not isinstance(data, list):
        raise SourceGone(f"{SOURCE}: no category list in the response")
    found: list[Category] = []
    seen: set[str] = set()
    for row in data:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or "").strip()
        name = " ".join(html_module.unescape(str(row.get("name") or "")).split())
        term = row.get("id")
        if not slug or not name or slug == "uncategorized" or not isinstance(term, int):
            continue
        parent = row.get("parent")
        if isinstance(parent, int) and parent != 0:
            continue
        count = row.get("count")
        if isinstance(count, int) and count <= 0:
            continue
        if slug in seen:
            continue
        seen.add(slug)
        found.append(
            Category(
                key=slug,
                title=name,
                path=_posts_path(term),
                kind=classify_kind(name),
            )
        )
    if not found:
        raise SourceGone(f"{SOURCE}: categories present but none usable")
    return found


def parse_posts(body: str, category: str, *, allow_empty: bool = False) -> list[ContentItem]:
    """Parse a WordPress posts response: a category listing or a search answer."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as error:
        raise SourceGone(f"{SOURCE}: the {category} response is not JSON ({error})") from error
    if not isinstance(data, list):
        detail = data.get("message") if isinstance(data, dict) else ""
        suffix = f": {detail}" if detail else ""
        raise SourceGone(f"{SOURCE}: no post list in the {category} response{suffix}")
    if not data and not allow_empty:
        raise SourceGone(f"{SOURCE}: the {category} response is an empty list")

    items: list[ContentItem] = []
    seen: set[str] = set()
    for position, row in enumerate(data):
        if not isinstance(row, dict):
            continue
        link = str(row.get("link") or "")
        source_id = str(row.get("slug") or "").strip() or _slug_from(link)
        title = _clean_title(row.get("title"))
        if not source_id or not title or source_id in seen:
            continue
        seen.add(source_id)
        series_title, episode_no, episode_label = _split_episode(title)
        items.append(
            ContentItem(
                source=SOURCE,
                source_id=source_id,
                title=title,
                series_title=series_title,
                category=category,
                page_path=_path_from(link, source_id),
                episode_no=episode_no,
                episode_label=episode_label,
                published_at=parse_stamp(row.get("date_gmt")),
                rank=position,
            )
        )
    if not items and not allow_empty:
        raise SourceGone(f"{SOURCE}: posts present but none usable in {category}")
    return items


def _first_image(node: Node) -> str | None:
    for image in node.find_all("img"):
        for attribute in ("src", "data-src", "data-original", "data-lazy-src"):
            value = image.attr(attribute).strip()
            if value and not value.startswith("data:"):
                return value
    return None


def _description(info: Node) -> str:
    paragraphs = info.find_all("p")
    for index, paragraph in enumerate(paragraphs):
        text = paragraph.clean_text()
        match = re.match(r"^\s*Description\s*:\s*(?P<rest>.*)$", text, re.IGNORECASE)
        if match is None:
            continue
        rest = match.group("rest").strip()
        if rest:
            return rest
        for following in paragraphs[index + 1 :]:
            candidate = following.clean_text()
            if not candidate:
                continue
            if candidate.lower().startswith(_INFO_LABELS):
                continue
            return candidate
        return ""
    return ""


def parse_series_page(body: str, category: str, base_url: str) -> SeriesPage:
    """Read poster, synopsis and episode list from one live detail page."""
    tree = parse_html(body)
    details = tree.find("div", cls="details")
    scope = details if details is not None else tree
    poster = _first_image(scope)
    if poster is None:
        image_box = tree.find("div", cls="img")
        if image_box is not None:
            poster = _first_image(image_box)
    if poster:
        poster = urljoin(base_url.rstrip("/") + "/", poster)

    info = tree.find("div", cls="info") or tree
    heading = info.find("h1") or tree.find("h1")
    title = heading.clean_text() if heading is not None else ""
    description = _description(info)

    episodes: list[ContentItem] = []
    seen: set[str] = set()
    lists = [
        node
        for node in tree.find_all("ul")
        if {"list-episode-item-2", "all-episode"} & node.classes
    ]
    containers: Sequence[Node] = lists or [tree]
    position = 0
    for container in containers:
        for row in container.find_all("li"):
            anchor = row.find("a")
            if anchor is None:
                continue
            href = anchor.attr("href").strip()
            if not href:
                continue
            heading_node = (
                anchor.find("h3", cls="title") or row.find("h3", cls="title") or anchor.find("h3")
            )
            episode_title = (
                heading_node.clean_text() if heading_node is not None else ""
            ) or anchor.attr("title").strip()
            if not episode_title:
                continue
            source_id = _slug_from(href)
            if not source_id or source_id in seen:
                continue
            if not lists and not _EPISODE.search(episode_title):
                continue
            seen.add(source_id)
            series_title, episode_no, episode_label = _split_episode(episode_title, title)
            time_node = anchor.find(cls="time") or row.find(cls="time")
            time_label = time_node.clean_text() if time_node is not None else None
            episodes.append(
                ContentItem(
                    source=SOURCE,
                    source_id=source_id,
                    title=episode_title,
                    series_title=title or series_title,
                    category=category,
                    page_path=_path_from(href, source_id),
                    episode_no=episode_no,
                    episode_label=episode_label,
                    thumb_url=poster,
                    description=description,
                    date_label=time_label or None,
                    rank=position,
                )
            )
            position += 1
    return SeriesPage(
        title=title,
        poster=poster,
        description=description,
        episodes=tuple(episodes),
    )


def parse_embed_urls(body: str) -> list[str]:
    """The player iframes an episode page carries, in page order."""
    tree = parse_html(body)
    found: list[str] = []
    for iframe in tree.find_all("iframe"):
        src = iframe.attr("src").strip()
        if not src or src.startswith(("about:", "javascript:")):
            continue
        if src not in found:
            found.append(src)
    if found:
        return found
    return [
        match.group("url")
        for match in re.finditer(r'<iframe[^>]+src=["\'](?P<url>[^"\']+)["\']', body, re.IGNORECASE)
    ]


def parse_player_payload(body: str) -> str:
    """The source path out of the embed page's JSON player payload."""
    tree = parse_html(body)
    for script in tree.find_all("script"):
        if script.attr("id") != "player-payload":
            continue
        raw = script.text().strip()
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError) as error:
            raise SourceGone(f"{SOURCE}: player payload is not JSON ({error})") from error
        if isinstance(payload, dict):
            source_url = payload.get("sourceUrl")
            if isinstance(source_url, str) and source_url.strip():
                return source_url.strip()
    raise SourceGone(f"{SOURCE}: embed page carries no player payload")


def _language(file: str, label: Any) -> str:
    match = _LANGUAGE_SUFFIX.search(urlsplit(file).path)
    if match is not None:
        return match.group(1).lower()
    text = " ".join(str(label or "").split()).split("|")[0].strip().lower()
    if text in _LABEL_LANGS:
        return _LABEL_LANGS[text]
    if 2 <= len(text) <= 3 and text.isalpha():
        return text
    return "und"


def _subtitles(payload: dict[str, Any], base_url: str) -> tuple[Subtitle, ...]:
    tracks = payload.get("tracks")
    if not isinstance(tracks, list):
        return ()
    subtitles: list[Subtitle] = []
    seen: set[str] = set()
    for track in tracks:
        if not isinstance(track, dict):
            continue
        kind = str(track.get("kind") or "").lower()
        if kind and kind not in ("captions", "subtitles"):
            continue
        file = str(track.get("file") or "").strip()
        if not file:
            continue
        url = urljoin(base_url, file)
        if url in seen:
            continue
        seen.add(url)
        subtitles.append(Subtitle(lang=_language(file, track.get("label")), url=url))
    return tuple(subtitles)


def parse_source_response(
    body: str,
    *,
    base_url: str = "",
    referer: str = "",
) -> ResolvedStream:
    """Read the player endpoint's JSON: the HLS URL and its subtitle tracks."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as error:
        raise SourceGone(f"{SOURCE}: the player response is not JSON ({error})") from error
    if not isinstance(data, dict):
        raise SourceGone(f"{SOURCE}: the player response is not an object")
    status = str(data.get("status") or "").lower()
    source = data.get("source")
    if status != "ok" or not isinstance(source, str) or not source.strip():
        code = data.get("code") or "no code"
        message = " ".join(str(data.get("message") or "no source").split())
        retryable = bool(data.get("retryable"))
        raise PlayerError(
            f"{SOURCE}: player answered {status or 'no status'} ({code}): {message[:160]}",
            retryable=retryable,
        )
    url = urljoin(base_url or referer, source.strip())
    return ResolvedStream(
        url=url,
        headers={"Referer": referer} if referer else {},
        is_direct=True,
        subtitles=_subtitles(data, base_url or referer),
    )


def _origin(url: str) -> str:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    return f"{parts.scheme}://{parts.netloc}/"


def media_referers(media_url: str, embed_url: str) -> list[str]:
    """The referers the source's own media host accepts, most specific first."""
    found: list[str] = []
    for candidate in (embed_url, _origin(embed_url), _origin(media_url)):
        if candidate and candidate not in found:
            found.append(candidate)
    return found


class DramacoolAdapter(SourceAdapter):
    name = SOURCE
    display_name = "dramacool"
    origin = "secondary"
    enabled = True
    fetches_categories = True
    categories_page = CATEGORIES_PAGE
    paginates = True
    pages_per_poll = 8

    # -- addressing ---------------------------------------------------------

    def search_path(self, query: str) -> str:
        return (
            f"/wp-json/wp/v2/posts?search={quote(query, safe='')}&per_page={SEARCH_PER_PAGE}"
            f"&_fields={POSTS_FIELDS}"
        )

    def detail_path(self, series_slug: str) -> str:
        return _DETAIL.format(slug=series_slug)

    def play_path(self, item: ContentItem) -> str:
        if item.page_path:
            return item.page_path
        if item.source_id:
            return f"/{item.source_id}/"
        raise AdapterError(f"{SOURCE}: item {item.source_id!r} has no page path")

    # -- pure parsing -------------------------------------------------------

    def parse_categories(self, body: str) -> list[Category]:
        return parse_categories(body)

    def parse_listing(
        self,
        body: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        _ = now
        return parse_posts(body, category)

    def parse_play_page(
        self,
        html: str,
        item: ContentItem | None = None,
    ) -> ResolvedStream:
        referer = self.absolute_url(self.play_path(item)) if item is not None else ""
        return parse_source_response(
            html,
            base_url=self.base_url.rstrip("/") + "/",
            referer=referer,
        )

    # -- live work ----------------------------------------------------------

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{SOURCE}: empty search query")
        items = parse_posts(
            self.get(self.search_path(query.strip())),
            SEARCH_CATEGORY,
            allow_empty=True,
        )
        return self._with_series_metadata(items)

    def _with_series_metadata(self, items: list[ContentItem]) -> list[ContentItem]:
        if not items:
            return []
        known: dict[str, tuple[str | None, str]] = {}
        enriched: list[ContentItem] = []
        for item in items:
            slug = _series_slug(item)
            if not slug:
                enriched.append(item)
                continue
            if slug not in known:
                if len(known) >= SEARCH_METADATA_BUDGET:
                    enriched.append(item)
                    continue
                try:
                    page = parse_series_page(
                        self.get(self.detail_path(slug)),
                        item.category,
                        self.base_url,
                    )
                    known[slug] = (page.poster, page.description)
                except AdapterError:
                    known[slug] = (None, "")
            poster, description = known[slug]
            if poster or description:
                enriched.append(
                    replace(
                        item,
                        thumb_url=poster or item.thumb_url,
                        description=description or item.description,
                    )
                )
            else:
                enriched.append(item)
        return enriched

    def describe(self, item: ContentItem) -> str:
        return self.enrich(item)[0]

    def enrich(self, item: ContentItem) -> tuple[str, list[ContentItem]]:
        slug = _series_slug(item)
        if not slug:
            return "", []
        page = parse_series_page(
            self.get(self.detail_path(slug)),
            item.category,
            self.base_url,
        )
        if page.episodes:
            return page.description, list(page.episodes)
        # A film's detail page carries no episode list; hand back the same row carrying the
        # metadata so the series poster and synopsis are persisted from the one read.
        if page.poster or page.description:
            return page.description, [
                replace(
                    item,
                    thumb_url=page.poster or item.thumb_url,
                    description=page.description or item.description,
                )
            ]
        return page.description, []

    def resolve(self, item: ContentItem) -> ResolvedStream:
        """Follow the episode page -> embed -> source endpoint chain with the source's referers."""
        episode_path = self.play_path(item)
        episode_url = self.absolute_url(episode_path)
        embeds = [
            urljoin(episode_url, src)
            for src in parse_embed_urls(self.get(episode_path, fresh=True))
        ]
        if not embeds:
            raise SourceGone(f"{SOURCE}: episode page for {item.source_id} carries no player embed")

        last_error: AdapterError | None = None
        for embed_url in embeds:
            try:
                embed_body = self.get(
                    embed_url,
                    fresh=True,
                    headers={"Referer": episode_url},
                )
                source_path = parse_player_payload(embed_body)
                source_url = urljoin(embed_url, source_path)
                for attempt in range(SOURCE_LOOKUPS):
                    body = self.get(
                        source_url,
                        fresh=True,
                        headers={"Referer": embed_url},
                    )
                    try:
                        stream = parse_source_response(
                            body,
                            base_url=source_url,
                            referer=embed_url,
                        )
                    except PlayerError as error:
                        last_error = error
                        if error.retryable and attempt + 1 < SOURCE_LOOKUPS:
                            continue
                        break
                    return self._pick_stream(stream, embed_url)
            except AdapterError as error:
                last_error = error
                continue
        if last_error is not None:
            raise last_error
        raise AdapterError(f"{SOURCE}: no player embed answered for {item.source_id}")

    def _pick_stream(self, stream: ResolvedStream, embed_url: str) -> ResolvedStream:
        candidates = media_referers(stream.url, embed_url)
        if not candidates:
            return stream
        for referer in candidates:
            candidate = replace(stream, headers={"Referer": referer})
            if self.media_answers(candidate):
                return candidate
        return replace(stream, headers={"Referer": candidates[0]})
