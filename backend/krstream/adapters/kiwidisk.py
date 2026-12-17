"""kiwidisk: the Korean catalogue read live, with playback gated at the source.

The 2026-12-17 spike proved what the service exposes to a plain anonymous HTTP client:

- the public navigation is live at ``/content/today`` (and the section pages it links);
- browse pages and search render cards server-side: title, episode marker, date, poster URL;
- the view page prints the source's own synopsis inside ``intro-content``;
- poster URLs are served from the source's image host without a referer or cookie, so the client
  can display them straight from the source (§9.2a);
- the player is opened by a POST to ``/content/downplay_check``. Anonymous, it answers
  ``{"code":-2,"msg":"로그인이 필요합니다."}`` and only a successful signed-in check releases a
  media address through ``/content/kiwitv_data``. The paid tier is therefore the playback route,
  and account credentials live only in the host secret (``KIWIDISK_USERNAME`` /
  ``KIWIDISK_PASSWORD``), never in the repository.

The adapter leaves stub state: it is enabled, reads the live sections, listings and search, and
fills the source synopsis and poster URL. ``resolve`` reads the item's page and refuses with a
plain ``AdapterUnsupported`` naming the login/paid blocker — never a fabricated URL and never a
silent empty answer. The blocker belongs in the API answer (501) and in the source log (§18).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

from krstream.adapters.base import (
    AdapterError,
    AdapterUnsupported,
    Fetcher,
    SourceAdapter,
    SourceGone,
)
from krstream.config import CREDENTIAL_ENV_VARS
from krstream.htmltree import Node, parse_html
from krstream.models import Category, ContentItem, ResolvedStream, classify_kind

SOURCE = "kiwidisk"

# The page that carries the site-wide content navigation. Every browse page repeats it.
CATEGORIES_PAGE = "/content/today"
SEARCH_CATEGORY = "search"

# The source's own search route and parameter (measured: k=C for content, q for the query).
SEARCH_PATH = "/content/search"

# The variable names this lane reads, from the one module that knows variable names.
CREDENTIAL_VARS = CREDENTIAL_ENV_VARS[SOURCE]
USERNAME_VAR, PASSWORD_VAR = CREDENTIAL_VARS

# The refusal the click gets: the only media route the source exposes is behind its signed-in
# paid tier and a POST session call, so no anonymous URL can be handed to a player.
PLAYBACK_BLOCKED = (
    f"{SOURCE}: playback requires a signed-in paid account; anonymous downplay_check answers "
    "code -2 login required and the media address is released only through a POST session call"
)

_NAV_MENUS = frozenset({"sub_menu_01", "sub_menu_02"})
_VIEW_ID = re.compile(r"/content/view/(\d+)")
_DATE = re.compile(r"\b(20\d{2})\.(\d{2})\.(\d{2})\b")
_EPISODE_IN_TITLE = re.compile(r"\s*\(\s*EP\.?\s*([\d,]+)\s*\)\s*$", re.IGNORECASE)
_EMPTY_EPISODE = re.compile(r"\s*\(\s*-\s*\)\s*$")
_EPISODE_IN_META = re.compile(r"\bEP\.?\s*([\d,]+)\b", re.IGNORECASE)


def absolute_image(base_url: str, url: str) -> str:
    """Resolve the image URL the source printed against the host serving it now (§9.2a.2)."""
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"{base_url}{url}"
    return f"{base_url}/{url}"


def _first(node: Node, tag: str, cls: str | None = None) -> Node | None:
    for child in node.iter():
        if child.tag == tag and (cls is None or cls in child.classes):
            return child
    return None


def _title_of(card: Node) -> str:
    for node in card.iter():
        if "title" in node.classes and node.tag in ("dd", "dt", "h2", "h3", "strong"):
            text = node.clean_text()
            if text:
                return text
    return ""


def _source_id(card: Node) -> str:
    for anchor in card.find_all("a"):
        match = _VIEW_ID.search(anchor.attr("href") or "")
        if match:
            return match.group(1)
    direct = (card.attr("data-idx") or "").strip()
    if direct.isdigit():
        return direct
    for node in card.iter():
        if node.attr("data-idx") and node.attr("data-idx").strip().isdigit():
            return node.attr("data-idx").strip()
    return ""


def _page_path(card: Node, source_id: str) -> str:
    for anchor in card.find_all("a"):
        href = anchor.attr("href") or ""
        if _VIEW_ID.search(href):
            parts = urlsplit(href)
            return parts.path or href
    return f"/content/view/{source_id}"


def _poster_of(card: Node, base_url: str) -> str:
    """The first real artwork image on a card: skip lazy data-URIs and station icons."""
    for img in card.find_all("img"):
        candidates = (img.attr("data-src").strip(), img.attr("src").strip())
        for url in candidates:
            if not url or url.startswith("data:"):
                continue
            if "/webinc/images/" in url or "/bc_station/" in url:
                continue
            return absolute_image(base_url, url)
    return ""


def _date_of(card: Node) -> tuple[str | None, datetime | None]:
    for node in card.iter():
        if "date" in node.classes or "etc" in node.classes:
            match = _DATE.search(node.clean_text())
            if match is not None:
                year, month, day = (int(part) for part in match.groups())
                try:
                    stamp = datetime(year, month, day, tzinfo=UTC)
                except ValueError:
                    return None, None
                return stamp.date().isoformat(), stamp
    # Last resort: a date printed elsewhere on the card (never in a script/style block).
    match = _DATE.search(card.clean_text())
    if match is None:
        return None, None
    year, month, day = (int(part) for part in match.groups())
    try:
        stamp = datetime(year, month, day, tzinfo=UTC)
    except ValueError:
        return None, None
    return stamp.date().isoformat(), stamp


def _split_title(raw: str) -> tuple[str, int | None, str | None]:
    """Separate the source's printed title from its episode marker, preserving its words."""
    title = " ".join(raw.split())
    match = _EPISODE_IN_TITLE.search(title)
    if match is not None:
        number = int(match.group(1).replace(",", ""))
        series = title[: match.start()].strip() or title
        return series, number, f"EP.{match.group(1)}"
    match = _EMPTY_EPISODE.search(title)
    if match is not None:
        series = title[: match.start()].strip() or title
        return series, None, None
    return title, None, None


def _episode_from_meta(card: Node) -> tuple[int | None, str | None]:
    for node in card.iter():
        if "etc" in node.classes or "date" in node.classes:
            match = _EPISODE_IN_META.search(node.clean_text())
            if match is not None:
                return int(match.group(1).replace(",", "")), f"EP.{match.group(1)}"
    return None, None


def _cards_from_containers(html: str, category: str, base_url: str) -> list[ContentItem]:
    tree = parse_html(html)
    containers = [
        node
        for node in tree.iter()
        if node.tag == "div" and node.attr("id") in ("content_list", "content_rank")
    ]
    if not containers:
        raise SourceGone(f"{SOURCE}: no content_list or content_rank container in a response")
    items: list[ContentItem] = []
    seen: set[str] = set()
    for container in containers:
        position = 0
        for card in container.find_all("li", cls="item"):
            source_id = _source_id(card)
            if not source_id or source_id in seen:
                continue
            raw_title = _title_of(card)
            if not raw_title:
                continue
            series_title, episode_no, episode_label = _split_title(raw_title)
            if episode_no is None and episode_label is None:
                episode_no, episode_label = _episode_from_meta(card)
            date_label, published_at = _date_of(card)
            rank_node = card.find("dd", cls="rank")
            rank = position
            if rank_node is not None and rank_node.attr("data-value").isdigit():
                rank = int(rank_node.attr("data-value"))
            seen.add(source_id)
            items.append(
                ContentItem(
                    source=SOURCE,
                    source_id=source_id,
                    title=raw_title,
                    series_title=series_title,
                    category=category,
                    page_path=_page_path(card, source_id),
                    episode_no=episode_no,
                    episode_label=episode_label,
                    thumb_url=_poster_of(card, base_url) or "",
                    date_label=date_label,
                    published_at=published_at,
                    rank=rank,
                )
            )
            position += 1
    return items


def parse_cards(html: str, category: str, base_url: str) -> list[ContentItem]:
    """Parse a browse or search page into items, in the order the source prints them."""
    return _cards_from_containers(html, category, base_url)


def parse_description(html: str) -> str:
    """The synopsis the source prints on its view page, unchanged; empty when absent (§9.2a)."""
    tree = parse_html(html)
    for node in tree.iter():
        if node.tag == "div" and "intro-content" in node.classes:
            text = node.clean_text()
            if text:
                return text
    for node in tree.iter():
        if node.tag == "dd" and "intro" in node.classes:
            text = node.clean_text()
            if text:
                return text
    return ""


class KiwidiskAdapter(SourceAdapter):
    """The enabled kiwidisk lane: live catalogue and metadata, playback blocker reported plainly."""

    name = SOURCE
    display_name = "kiwidisk"
    origin = "api"
    enabled = True
    fetches_categories = True
    categories_page = CATEGORIES_PAGE
    # The platform's canonical entry; it redirects to the www host its links resolve against.
    platform_url = "https://www.kiwidisk.com"

    def __init__(
        self,
        base_url: str,
        fetch: Fetcher | None = None,
        credentials: Mapping[str, str] | None = None,
        *,
        probe=None,
    ) -> None:
        super().__init__(base_url, fetch, probe=probe)
        self._credentials = (
            dict(credentials) if credentials is not None else _read_env_credentials()
        )

    # -- credentials: host-secret account values, never values in a log ---------

    def read_credentials(self) -> dict[str, object]:
        return {
            "username": self._credentials.get(USERNAME_VAR, ""),
            "password_set": bool(self._credentials.get(PASSWORD_VAR, "")),
            "env_vars": list(CREDENTIAL_VARS),
            "paid_tier": True,
            "enabled": self.enabled,
        }

    def require_credentials(self, env: Mapping[str, str] | None = None) -> dict[str, str]:
        values = dict(self._credentials) if env is None else dict(env)
        missing = [key for key in CREDENTIAL_VARS if not values.get(key, "").strip()]
        if missing:
            raise AdapterError(
                f"{SOURCE} is a paid tier: {', '.join(missing)} is empty on this machine "
                "(credentials live outside the repository, mode 600)"
            )
        return {key: values[key].strip() for key in CREDENTIAL_VARS}

    # -- live catalogue --------------------------------------------------------

    def parse_categories(self, body: str) -> list[Category]:
        """Read the site's own content navigation: anchors under the TV and movie submenus."""
        tree = parse_html(body)
        found: dict[str, Category] = {}
        for menu in tree.iter():
            if menu.tag != "div" or menu.attr("id") not in _NAV_MENUS:
                continue
            for anchor in menu.find_all("a"):
                href = (anchor.attr("href") or "").strip()
                if not href.startswith("/content/"):
                    continue
                title = anchor.clean_text()
                if not title:
                    continue
                path = urlsplit(href).path
                key = path.removeprefix("/content/").strip("/").replace("/", "-").lower()
                if not key or key in found:
                    continue
                found[key] = Category(
                    key=key,
                    title=title,
                    path=path,
                    kind=classify_kind(title),
                )
        if not found:
            raise SourceGone(f"{SOURCE}: the page carries no content navigation")
        return list(found.values())

    def parse_listing(
        self,
        html: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        _ = now
        return parse_cards(html, category, self.base_url)

    def parse_search(self, html: str) -> list[ContentItem]:
        return parse_cards(html, SEARCH_CATEGORY, self.base_url)

    def search_path(self, query: str) -> str:
        return f"{SEARCH_PATH}?k=C&q={quote(query.strip(), safe='')}"

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{SOURCE}: empty search query")
        return self.parse_search(self.get(self.search_path(query)))

    # -- metadata and the honest playback refusal ------------------------------

    def play_path(self, item: ContentItem) -> str:
        if item.page_path:
            return item.page_path
        if item.source_id:
            return f"/content/view/{item.source_id}"
        raise AdapterError(f"{SOURCE}: item has no page path")

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        tree = parse_html(html)
        if tree.find("div", cls="content-title") is None and not tree.find(cls="kiwitv_play"):
            raise SourceGone(f"{SOURCE}: the item page carries no content view")
        raise AdapterUnsupported(PLAYBACK_BLOCKED)

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return self.parse_play_page(self.get(self.play_path(item)), item)

    def describe(self, item: ContentItem) -> str:
        return self.enrich(item)[0]

    def enrich(self, item: ContentItem) -> tuple[str, list[ContentItem]]:
        if not item.page_path and not item.source_id:
            return "", []
        body = self.get(self.play_path(item))
        return parse_description(body), []


def _read_env_credentials() -> dict[str, str]:
    """Read the two variables named by the config. An empty value stays empty."""
    return {key: os.environ.get(key, "").strip() for key in CREDENTIAL_VARS}


__all__ = [
    "KiwidiskAdapter",
    "PLAYBACK_BLOCKED",
    "absolute_image",
    "parse_cards",
    "parse_description",
]
