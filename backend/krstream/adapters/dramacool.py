"""Secondary lane: a community source for Korean content, read live over plain HTTP.

The source answers an anonymous client — no signup, no account, no cookie — with two kinds of
response: HTML for the pages a browser sees (genre grids, series pages, episode pages) and JSON for
its own API. Everything the parsers know about those responses is derived from the shapes recorded in
the spike report, so they stay pure: they read a body that is already in memory, are exercised
offline on pages the suite builds in code, and a shape that changed makes them say so loudly.

What the request budget looks like per poll: one request per browse lane, plus one taxonomy lookup for
the JSON lane, which is the only response on this source that carries an absolute publish stamp.

Playback is deliberately not this adapter's job. An episode page carries no media URL: the player
container arrives empty and an obfuscated bundle fills it with a license and a string table, which is
a browser's work. So this module lists, searches, reports what is new and refuses a ``resolve``
loudly, exactly like the Viki lane does for its own reasons.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter, SourceGone
from krstream.htmltree import Node, parse_html
from krstream.models import KIND_OTHER, KIND_TV, Category, ContentItem, ResolvedStream

SOURCE = "dramacool"

GRID = "grid"
ROWS = "rows"

SEARCH_CATEGORY = "search"

# The two lanes this API-driven source is asked for. They are requests, not a category list: the
# source publishes no navigation this adapter reads at runtime, so nothing here claims to be the
# source's catalogue — the entry in the research log records that open item.
# ``korean-drama`` is the source's own genre page and answers in HTML; ``latest`` is its post feed,
# and it is the only one of the two that carries a publish time, so it is the lane the novelty feed
# leans on.
_LANES: tuple[Category, ...] = (
    Category("korean-drama", "한국 드라마", "/genres/korean-drama/", KIND_TV),
    Category("latest", "최신", "/wp-json/wp/v2/posts", KIND_OTHER),
)

# Which lane answers in which shape. A lane that is not in this table is a mistake in this file,
# not something to guess at runtime.
_SHAPES: dict[str, str] = {
    "korean-drama": GRID,
    "latest": ROWS,
    SEARCH_CATEGORY: ROWS,
}

SERIES_PREFIX = "/series/"

PER_PAGE = 40
SEARCH_PER_PAGE = 20

# The fields the JSON feed is asked for. ``date_gmt`` is the whole point of asking for this feed at
# all: it is an absolute publish stamp, and the grid markup carries no date whatsoever.
POSTS_FIELDS = "id,slug,link,date_gmt,modified_gmt,categories,title"
TAXONOMY_FIELDS = "id,name,slug"

# Month names as this source writes them in its episode block, e.g. ``November 13, 2026``. The source
# renders a date, not a time, so a stamp parsed from it is that day at midnight UTC.
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def parse_stamp(value: Any) -> datetime | None:
    """Read the JSON feed's ISO-8601 stamps; anything unreadable becomes ``None``, never a guess."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def parse_rendered_date(value: str | None) -> datetime | None:
    """Read a date this source renders in words, at the day granularity it gives."""
    if not value:
        return None
    parts = " ".join(value.split()).split(" ")
    if len(parts) != 3:
        return None
    month = _MONTHS.get(parts[0].lower().rstrip(","))
    day = parts[1].rstrip(",").removesuffix("st").removesuffix("nd").removesuffix("rd")
    day = day.removesuffix("th")
    if month is None or not day.isdigit() or not parts[2].isdigit():
        return None
    try:
        return datetime(int(parts[2]), month, int(day), tzinfo=UTC)
    except ValueError:
        return None


def _slug(url: str) -> str:
    """The last path segment of a link, which on this source is the post's own slug."""
    segments = [part for part in urlsplit(url).path.split("/") if part]
    return segments[-1] if segments else ""


def _path(url: str) -> str:
    """The path of a link, kept host-free so the configured base URL decides the host."""
    return urlsplit(url).path or "/"


def _text(node: Node, cls: str) -> str:
    found = node.find(cls=cls)
    return found.clean_text() if found is not None else ""


def parse_cards(html: str, category: str) -> list[ContentItem]:
    """Parse one browse grid page: a card per series, as the source renders it.

    A card carries no date, so these rows cannot date themselves; the JSON lane is the one that can.
    """
    root = parse_html(html)
    cards = [node for node in root.find_all("article") if "bs" in node.classes]
    if not cards:
        raise SourceGone(f"{SOURCE}: no series cards on the {category} listing")

    items: dict[str, ContentItem] = {}
    for card in cards:
        anchor = card.find("a")
        href = anchor.attr("href") if anchor is not None else ""
        if not href:
            continue
        heading = card.find("h2")
        title = (anchor.attr("title") or (heading.clean_text() if heading else "")).strip()
        if not title:
            continue
        source_id = _slug(href)
        if not source_id or source_id in items:
            continue
        items[source_id] = ContentItem(
            source=SOURCE,
            source_id=source_id,
            title=title,
            series_title=title,
            category=category,
            page_path=_path(href),
            thumb_url=_image(card),
        )
    if not items:
        raise SourceGone(f"{SOURCE}: cards present but none carried a series link")
    return list(items.values())


def _image(node: Node) -> str | None:
    for image in node.find_all("img"):
        candidate = image.attr("src") or image.attr("data-src")
        if candidate:
            return candidate
    return None


def parse_rows(
    body: str,
    category: str,
    *,
    series_names: Mapping[int, str] | None = None,
    allow_empty: bool = False,
) -> list[ContentItem]:
    """Parse a JSON response of the source's own API: browse rows or search hits.

    The two shapes differ on purpose: feed rows carry ``title.rendered``, an absolute stamp and the
    term they belong to, while search hits carry a plain ``title``, a URL and a subtype, and no date
    at all. Both are the source's own API, so both belong to this parser.
    """
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as error:
        raise SourceGone(f"{SOURCE}: the {category} response is not JSON ({error})") from error
    if not isinstance(data, list):
        detail = data.get("message") if isinstance(data, dict) else ""
        suffix = f": {detail}" if detail else ""
        raise SourceGone(f"{SOURCE}: no row list in the {category} response{suffix}")
    if not data:
        # An empty list is a real answer from a search endpoint and a dead shape from a browse lane.
        if allow_empty:
            return []
        raise SourceGone(f"{SOURCE}: the {category} response is an empty list")

    names = series_names or {}
    items: dict[str, ContentItem] = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        source_id = row.get("slug") or _slug(str(row.get("url") or ""))
        if not source_id:
            continue
        title = _row_title(row)
        if not title:
            continue
        series_title = _series_title(row, title, names)
        items[str(source_id)] = ContentItem(
            source=SOURCE,
            source_id=str(source_id),
            title=title,
            series_title=series_title,
            category=category,
            page_path=_path(str(row.get("link") or row.get("url") or "")),
            published_at=parse_stamp(row.get("date_gmt")),
        )
    if not items:
        raise SourceGone(f"{SOURCE}: rows present but none usable in {category}")
    return list(items.values())


def _row_title(row: Mapping[str, Any]) -> str:
    title = row.get("title")
    if isinstance(title, dict):
        title = title.get("rendered")
    return " ".join(str(title or "").split())


def _series_title(row: Mapping[str, Any], title: str, names: Mapping[int, str]) -> str:
    """Which series a row belongs to: the source's own term name when the lookup knows it.

    A row title is a page title on this source ("… — Watch Full Episodes Eng Sub"), so it is a poor
    grouping key. The term id in ``categories`` is the source's grouping key, and its name is read
    live. When a term is not in the map, the row keeps its own title, which is deterministic: the same
    row always groups the same way, it just names itself after the page.
    """
    terms = row.get("categories")
    if isinstance(terms, list) and terms:
        name = names.get(terms[0] if isinstance(terms[0], int) else -1)
        if name:
            return " ".join(name.split())
    return title


def parse_taxonomy(body: str) -> dict[int, str]:
    """The source's own grouping terms, as ``{id: name}`` — read live, never hardcoded."""
    try:
        data = json.loads(body)
    except (TypeError, ValueError) as error:
        raise SourceGone(f"{SOURCE}: the taxonomy response is not JSON ({error})") from error
    if not isinstance(data, list):
        raise SourceGone(f"{SOURCE}: no term list in the taxonomy response")
    names: dict[int, str] = {}
    for row in data:
        if isinstance(row, dict) and isinstance(row.get("id"), int) and row.get("name"):
            names[row["id"]] = " ".join(str(row["name"]).split())
    return names


def parse_episode_block(html: str, category: str) -> list[ContentItem]:
    """The server-rendered episode block of one series page, episode per row.

    The source caches this block itself, and it is the only place on this source that names an episode
    and dates it in the same row. The date is day-granular, because that is what the source renders.
    """
    root = parse_html(html)
    heading = root.find(cls="entry-title")
    series_title = heading.clean_text() if heading is not None else ""
    rows = [node for node in root.find_all("li") if node.attr("data-index")]
    if not rows:
        raise SourceGone(f"{SOURCE}: no episode rows on the series page")

    items: dict[str, ContentItem] = {}
    for row in rows:
        anchor = row.find("a")
        href = anchor.attr("href") if anchor is not None else ""
        source_id = _slug(href)
        if not source_id:
            continue
        number = _text(row, "epl-num")
        date_label = _text(row, "epl-date") or None
        title = _text(row, "epl-title") or (f"Episode {number}" if number else "")
        if not title or not series_title:
            continue
        items[source_id] = ContentItem(
            source=SOURCE,
            source_id=source_id,
            title=title,
            series_title=series_title,
            category=category,
            page_path=_path(href),
            episode_no=int(number) if number.isdigit() else None,
            episode_label=f"Ep {number}" if number.isdigit() else (number or None),
            date_label=date_label,
            published_at=parse_rendered_date(date_label),
        )
    if not items:
        raise SourceGone(f"{SOURCE}: episode rows present but none usable")
    return list(items.values())


def term_ids(body: str) -> tuple[int, ...]:
    """The grouping terms a JSON response points at, so their names can be looked up in one request."""
    found: list[int] = []
    try:
        data = json.loads(body)
    except (TypeError, ValueError):
        return ()
    if not isinstance(data, list):
        return ()
    for row in data:
        if not isinstance(row, dict):
            continue
        terms = row.get("categories")
        if isinstance(terms, list):
            found.extend(term for term in terms if isinstance(term, int))
    return tuple(dict.fromkeys(found))


class DramacoolAdapter(SourceAdapter):
    name = SOURCE
    display_name = "dramacool"
    origin = "research"
    # Parked by the 0.24.0 audit and re-measured on 2026-12-03 when the operator asked for it to be
    # enabled by default. The result is the same and the evidence is newer: the platform's domains
    # were taken over and its fronts now answer as shells — on the finder's own queries, Bing,
    # Naver, Mojeek and Brave return dramacool.tech (404 on the Korean lane), dramacool.monster
    # (404), dramacool.net.kg (a 200 page carrying no card markup) and a handful of clones whose
    # episode links are flat slugs instead of the /series/ pages this adapter reads. One host still
    # serves the markup the parser knows, but no public search returns it, and a host written into
    # this file would be configuration of a rotating front (§9.2, §17). So the lane cannot be
    # addressed from the box: enabling it would put a menu entry with nothing behind it and a failing
    # poll in the log (§21.3). It stays one env value away, and this comment is the evidence that
    # reversing it needs a front that the finder can prove, not a code change.
    #
    # Re-measured again on 2026-12-04 (step 15's re-spike, from the box): one front now redirects into
    # the new theme and does serve the catalogue (/drama-detail/<slug>.html, /video-watch/<slug>-episode-N,
    # absolute poster, generic description), but its player — the same-host /streaming.php?id=<n> iframe —
    # answers HTTP 200 with "No source found" and a JSON body carrying an "sslv3 alert handshake failure"
    # for every sampled series. The media lane is broken at the source's own server, so no adapter change on
    # our side can make it play (§18). Verdict unchanged: blocked, enabled=False, evidence in docs/*/providers.md.
    enabled = False

    def __init__(self, base_url: str, fetch=None, *, probe=None) -> None:
        super().__init__(base_url, fetch, probe=probe)
        # Grouping term id -> series name, filled from the live taxonomy when a JSON lane needs it.
        self._names: dict[int, str] = {}

    def lanes(self) -> Sequence[Category]:
        return _LANES

    # -- addressing ---------------------------------------------------------

    def listing_path(self, category: Category) -> str:
        if category.key not in _SHAPES:
            raise AdapterError(f"{self.name}: unknown category {category.key!r}")
        if _SHAPES[category.key] == ROWS:
            return (
                f"{category.path}?orderby=date&order=desc&per_page={PER_PAGE}"
                f"&_fields={POSTS_FIELDS}"
            )
        return category.path if category.path.endswith("/") else f"{category.path}/"

    def search_path(self, query: str) -> str:
        return f"/wp-json/wp/v2/search?search={quote(query, safe='')}&per_page={SEARCH_PER_PAGE}"

    def taxonomy_path(self, term_ids_: Iterable[int]) -> str:
        ids = ",".join(str(term) for term in term_ids_)
        return (
            f"/wp-json/wp/v2/categories?include={quote(ids, safe=',')}"
            f"&per_page={max(len(ids.split(',')), 1)}&_fields={TAXONOMY_FIELDS}"
        )

    def episodes_path(self, item: ContentItem) -> str:
        """The series page that lists this item, which on this source is where episodes are named."""
        if not item.page_path.startswith(SERIES_PREFIX):
            raise AdapterError(f"{SOURCE}: {item.source_id} is not a series page")
        return item.page_path

    # -- pure parsing (the body in memory is the only input, never a stored page) ---

    def parse_listing(
        self,
        body: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        """Parse one listing response already in memory; ``now`` is unused, this source has no clock."""
        _ = now
        if _SHAPES.get(category, GRID) == ROWS:
            return parse_rows(body, category, series_names=self._names)
        return parse_cards(body, category)

    def parse_episodes(self, html: str, category: str = "korean-drama") -> list[ContentItem]:
        return parse_episode_block(html, category)

    # -- live work ----------------------------------------------------------

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        body = self.get(self.listing_path(category))
        if _SHAPES.get(category.key, GRID) == ROWS:
            self._load_names(term_ids(body))
        return self.proved_listing(body, category.key)

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{SOURCE}: empty search query")
        body = self.get(self.search_path(query.strip()))
        # A search hit is the source's own row for a series page, titled and linked but never dated,
        # so there is nothing here to look up in the taxonomy: the hit's own title is the series name.
        return parse_rows(body, SEARCH_CATEGORY, allow_empty=True)

    def fetch_episodes(self, item: ContentItem) -> list[ContentItem]:
        return self.parse_episodes(self.get(self.episodes_path(item)), item.category)

    def _load_names(self, terms: Iterable[int]) -> None:
        """One taxonomy request for the terms this response points at, for the ids not already known."""
        wanted = [term for term in dict.fromkeys(terms) if term not in self._names]
        if not wanted:
            return
        self._names.update(parse_taxonomy(self.get(self.taxonomy_path(wanted))))

    # -- playback is not ours -----------------------------------------------

    def play_path(self, item: ContentItem) -> str:
        raise AdapterUnsupported(f"{SOURCE}: {_REFUSAL}")

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        raise AdapterUnsupported(f"{SOURCE}: {_REFUSAL}")


_REFUSAL = (
    "an episode page carries no media URL: the player container is empty and the bundle that fills it "
    "is obfuscated JavaScript, so a plain HTTP client cannot resolve playback"
)
