"""Primary source adapter: a YouPHPTube v7.8 instance with same-day Korean uploads.

Everything here is derived from the response shapes recorded in the spike report
``docs/en/spike-dotoritv.md``. The parser is pure: it takes HTML that is already in memory and
returns normalized items, so it can be tested offline on pages the suite builds in code and cannot
silently fall back to a stored page at runtime.
"""

from __future__ import annotations

import base64
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlsplit

from krstream.adapters.base import SourceAdapter, SourceGone
from krstream.htmltree import Node, parse_html
from krstream.models import Category, ContentItem, ResolvedStream, classify_kind

SOURCE = "dotoritv"

# The page that carries this source's own category navigation. Which categories exist is read from
# it on every poll: the source adds, renames and drops sections and nothing here may keep a copy.
CATEGORIES_PATH = "/"

# The one path shape this platform uses for a category. It turns a link the source published into a
# key and a path; it is not a list of categories.
_CATEGORY_LINK = re.compile(r"(?://[^/]+)?/cat/(?P<key>[A-Za-z0-9_-]+)")
_HANGUL = re.compile(r"[\uac00-\ud7a3]")

# Relative timestamps the grid renders in Korean, e.g. "4 시간 전".
_RELATIVE = re.compile(r"^(\d+)\s*(분|시간|일|주|달|개월|년)\s*전$")
_MEDIA_SOURCE = re.compile(r"<source[^>]+src=\"(?P<url>[^\"]+)\"", re.IGNORECASE)
# Some edges sign the playlist for a few minutes and put the lifetime inside a base64 parameter
# (``wmsAuthSign=<base64 of server_time=...&validminutes=20>``): the answer says when the address
# stops working instead of handing the client a route that silently expires.
_QUERY = re.compile(r"[?&](?P<key>[A-Za-z0-9_.-]+)=(?P<value>[^&]*)")


def _signed_lifetime(url: str) -> timedelta | None:
    """How long the URL's own signature says it stays valid, when the edge signed it at all."""
    for match in _QUERY.finditer(url):
        if match.group("key") != "wmsAuthSign":
            continue
        raw = match.group("value")
        try:
            decoded = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
        except (ValueError, TypeError):
            return None
        minutes = re.search(r"validminutes=(\d+)", decoded)
        if minutes is not None:
            return timedelta(minutes=int(minutes.group(1)))
    return None


# How many times the player page is asked for a media address when the one it named does not
# answer: the page names one of several equivalent edges at random per request.
MEDIA_LOOKUPS = 3

_MEDIA_ID = re.compile(r"var\s+mediaId\s*=\s*\"(?P<id>[^\"]*)\"")
_NOT_FOUND_THUMB = "notfound"

_RELATIVE_UNITS = {
    "분": timedelta(minutes=1),
    "시간": timedelta(hours=1),
    "일": timedelta(days=1),
    "주": timedelta(weeks=1),
    "달": timedelta(days=30),
    "개월": timedelta(days=30),
    "년": timedelta(days=365),
}

_SAME_DAY_LABELS = {"오늘", "방금"}
_YESTERDAY_LABELS = {"어제"}


def parse_relative_time(hint: str | None, now: datetime) -> datetime | None:
    """Turn a Korean relative timestamp into an absolute one, or ``None`` when it is unreadable."""
    if not hint:
        return None
    text = " ".join(hint.split())
    if text in _SAME_DAY_LABELS:
        return now
    if text in _YESTERDAY_LABELS:
        return now - timedelta(days=1)
    match = _RELATIVE.match(text)
    if match is None:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    return now - amount * _RELATIVE_UNITS[unit]


def _text_without(node: Node, excluded: Node) -> str:
    """Text of ``node`` with the subtree of ``excluded`` left out."""
    parts: list[str] = []
    for child in node.children:
        if child is excluded:
            continue
        parts.append(child if isinstance(child, str) else child.text())
    return "".join(parts)


def _absolute(base_url: str, url: str | None) -> str | None:
    if not url:
        return None
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"{base_url}{url}"
    return url


class DotoritvAdapter(SourceAdapter):
    name = SOURCE
    # The label the client shows: the source's name as the contract lists it (§9.1), not the front
    # domain it answers on today. The domain travels in the source's address, where a rotation is
    # visible without renaming the row.
    display_name = "dotoritv"
    origin = "primary"
    enabled = True
    fetches_categories = True
    categories_page = CATEGORIES_PATH
    # The gallery grids are paginated (measured 2026-12-06: drama, variety and news each carry
    # three pages of 180 cards, the older sections one). Page one was all the poll ever read, so
    # more than half of this source's catalogue never reached SQLite.
    paginates = True
    pages_per_poll = 8

    def __init__(self, base_url: str, fetch=None, *, probe=None) -> None:
        super().__init__(base_url, fetch, probe=probe)

    def parse_categories(self, body: str) -> list[Category]:
        """The source's own navigation, read live: every category link it prints, in its order.

        The page prints the list twice, once in English and once in Korean. The Korean label wins
        for the same link, because it is the name the source and its audience actually use; when a
        link only has the other label, that one is kept — a category is never dropped for its
        language.
        """
        tree = parse_html(body)
        found: dict[str, Category] = {}
        for anchor in tree.find_all("a"):
            match = _CATEGORY_LINK.search(anchor.attr("href") or "")
            if match is None:
                continue
            key = match.group("key")
            title = " ".join(anchor.clean_text().split())
            if not title:
                continue
            known = found.get(key)
            if known is None or known.title != title and _HANGUL.search(title):
                found[key] = Category(
                    key=key,
                    title=title,
                    path=f"/cat/{key}",
                    kind=classify_kind(title),
                )
        if not found:
            raise SourceGone(f"{self.name}: the front page carries no category navigation")
        return list(found.values())

    def play_path(self, item: ContentItem, data_target: str | None = None) -> str:
        token = data_target if data_target is not None else item.data_target
        if not token:
            # The older gallery template (a few archive sections still render it) links the video's
            # own page, and that page prints the media source server-side. No navigation key exists,
            # so the page is the address; an item with neither is the only one that cannot play.
            if item.page_path and item.page_path not in {"/video/", "/video"}:
                return item.page_path
            raise SourceGone(f"{self.name}: item {item.source_id} has neither a key nor a page")
        query = (
            f"v={quote(item.source_id, safe='')}"
            f"&title={quote(item.title, safe='')}"
            f"&data={quote(token, safe='')}"
            "&T=1"
        )
        return f"/view/PLAY.php?{query}"

    def fresh_target(self, item: ContentItem) -> str:
        """The navigation key the source issues for this video right now.

        The key the listing prints is bound to the session and to the moment: a stored one still
        renders the player page, but with an empty media address, so a click resolved with the
        poll's copy finds nothing to play. The listing the item was found on is read again at click
        time and the anchor carrying this ``videos_id`` supplies the key — one request, on the
        user's click, never on the poll.
        """
        path = f"/cat/{item.category}" if item.category else CATEGORIES_PATH
        try:
            body = self.get(path, fresh=True)
        except Exception:  # noqa: BLE001 - a listing that cannot be read falls back to the stored key
            return item.data_target or ""
        for anchor in parse_html(body).find_all("a"):
            if anchor.attr("videos_id") != item.source_id:
                continue
            token = anchor.attr("data-target") or ""
            if token:
                return token
        return item.data_target or ""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        """Two live hops per click, with the key the source issues now.

        The player page names one of several equivalent media edges at random, and an edge can be
        down or refuse this network while its siblings answer: the page is asked again, uncached, a
        bounded number of times, and the last answer is kept when none answers so the route ladder
        still gets its chance through a proxy.
        """
        if not item.data_target:
            # The older gallery template carries no navigation key: its page prints the media
            # source server-side, so the stored page is the whole route and there is nothing to
            # refresh at click time.
            return super().resolve(item)
        path = self.play_path(item, self.fresh_target(item))
        stream = self.parse_play_page(self.get(path), item, referer=path)
        alternatives: list[ResolvedStream] = []
        for _attempt in range(1, MEDIA_LOOKUPS):
            if self.media_answers(stream):
                break
            if stream.url not in {alt.url for alt in alternatives}:
                alternatives.append(replace(stream, via="alternative:edge"))
            stream = self.parse_play_page(self.get(path, fresh=True), item, referer=path)
        if alternatives:
            stream = replace(
                stream,
                alternatives=tuple(alt for alt in alternatives if alt.url != stream.url),
            )
        return stream

    # -- parsing ------------------------------------------------------------

    def parse_listing(
        self,
        html: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        reference = now or datetime.now(UTC)
        root = parse_html(html)
        cards = root.find_all("div", cls="galleryVideo")
        if not cards:
            raise SourceGone(f"{self.name}: no video cards on the {category} listing")

        items: dict[str, ContentItem] = {}
        for position, card in enumerate(cards):
            item = self._parse_card(card, category, reference)
            if item is not None and item.source_id not in items:
                items[item.source_id] = replace(item, rank=position)

        if not items:
            raise SourceGone(f"{self.name}: cards present but none carried a video id")
        return list(items.values())

    def _parse_card(
        self,
        card: Node,
        category: str,
        now: datetime,
    ) -> ContentItem | None:
        anchors = [node for node in card.find_all("a") if node.attr("videos_id")]
        if not anchors:
            return None
        anchor = anchors[0]
        source_id = anchor.attr("videos_id")
        data_target = anchor.attr("data-target") or ""

        heading = card.find("h2")
        series_title = anchor.attr("title") or (heading.clean_text() if heading else "")
        episode_label = None
        episode_no = None
        if heading is not None:
            episode_node = heading.find("span")
            if episode_node is not None:
                episode_label = episode_node.clean_text() or None
                series_title = (
                    " ".join(_text_without(heading, episode_node).split()) or series_title
                )
                if episode_label and episode_label.isdigit():
                    episode_no = int(episode_label)
        if not series_title:
            return None

        published_hint = self._icon_text(card, "fa-clock-o")
        date_label = None
        badge = card.find("span", cls="duration")
        if badge is not None:
            date_label = badge.clean_text() or None
        published_at = parse_relative_time(published_hint, now)
        if published_at is None and date_label in _SAME_DAY_LABELS | _YESTERDAY_LABELS:
            published_at = parse_relative_time(date_label, now)

        return ContentItem(
            source=self.name,
            source_id=source_id,
            title=series_title,
            series_title=series_title,
            category=category,
            page_path=self._page_path(anchor, data_target),
            data_target=data_target or None,
            episode_no=episode_no,
            episode_label=episode_label,
            thumb_url=self._thumb_url(card),
            date_label=date_label,
            published_hint=published_hint,
            published_at=published_at,
            uploader=self._icon_text(card, "fa-user"),
        )

    @staticmethod
    def _page_path(anchor: Node, data_target: str) -> str:
        """Where the player page for this card lives.

        The current template hands out a navigation key and the player is built from it. The older
        template links its own page instead; keep that path (host-relative) so a resolve at click
        time can still fetch it.
        """
        if data_target:
            return f"/video/{quote(data_target, safe='')}"
        href = anchor.attr("href") or ""
        if href.startswith("//"):
            href = f"https:{href}"
        if href.startswith(("http://", "https://")):
            split = urlsplit(href)
            href = split.path + (f"?{split.query}" if split.query else "")
        return href

    def _thumb_url(self, card: Node) -> str | None:
        for image in card.find_all("img"):
            candidate = image.attr("data-src") or image.attr("src")
            if not candidate or _NOT_FOUND_THUMB in candidate.lower():
                continue
            return _absolute(self.base_url, candidate)
        return None

    @staticmethod
    def _icon_text(card: Node, icon_class: str) -> str | None:
        """Text that sits next to an icon, e.g. ``4 시간 전`` after the clock glyph."""
        for icon in card.find_all("i"):
            if icon_class not in icon.classes or icon.parent is None:
                continue
            text = icon.parent.clean_text()
            if text:
                return text
        return None

    def parse_play_page(
        self,
        html: str,
        item: ContentItem | None = None,
        *,
        referer: str | None = None,
    ) -> ResolvedStream:
        match = _MEDIA_SOURCE.search(html)
        if match is None:
            media_id = _MEDIA_ID.search(html)
            detail = f" for media {media_id.group('id')}" if media_id else ""
            raise SourceGone(f"{self.name}: player page carries no media source{detail}")
        url = match.group("url")
        lifetime = _signed_lifetime(url)
        expires_at = datetime.now(UTC) + lifetime if lifetime is not None else None
        return ResolvedStream(
            url=url,
            headers=self.media_headers(item, referer),
            expires_at=expires_at,
            is_direct=True,
            drm=None,
        )

    def media_headers(
        self,
        item: ContentItem | None = None,
        referer: str | None = None,
    ) -> dict[str, str]:
        """What the site's own player sends along with the media URL, so our client sends it too.

        This is not a fix for the media edge refusing our network (the spike report shows it answers
        403 whatever we send): a browser arrives with the player page as Referer and the site as
        Origin, and Kodi's ffmpeg input sends neither unless it is told.
        """
        target = referer
        if target is None:
            target = f"{self.base_url}/"
            if item is not None:
                try:
                    target = self.absolute_url(self.play_path(item))
                except SourceGone:
                    target = f"{self.base_url}/"
        return {"Referer": self.absolute_url(target), "Origin": self.base_url}
