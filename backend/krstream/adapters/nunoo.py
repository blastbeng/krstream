"""Primary B lane: the rotating front of a Korean community platform, read live over plain HTTP.

The full request chain was proven by the spike (see ``docs/en/spike-nunoo.md``): the front
serves server-rendered HTML to an anonymous plain HTTP client — listing, program pages, search —
and each program page embeds the platform's player over one ``iframe`` on the platform's backend
host. That embed page, too, is server-rendered: it carries the media URL in its body, so no
browser is needed anywhere in the chain and nothing needs to be kept alive: the media address
carries no signature, no query string and no expiry, and the same request answered the same
address every time it was asked.

Both hosts are runtime data. The front rotates its domain often and the backend host sits behind
that front, so the discovery step finds the front address and this module learns the backend host
from the pages themselves — never from a constant, never from a per-source setting.

What the request budget looks like per poll: one request per browse lane, plus up to
``STAMP_BUDGET`` lookups on the lane the source itself marks as new, because only the program
page carries a date — the grid carries a badge and nothing else. A card is stamped with the date
the source itself puts on its newest episode entry, and only that date; a row the lookup did not
reach stays undated. The repeats answer ``304`` through the shared client's conditional GET.

Playback is direct. The media edges sit behind a referer allowlist and every pull zone allowlists
its own origin: a request that names no referer is refused with ``403``, the player host is accepted
by some zones and refused by others, and the zone's own origin was served by both zones measured on
2026-12-03. Resolve therefore presents the media origin first, keeps the player origin as the
fallback the probe falls back to when a zone rejects it, and never names a constant — no cookie, no
session and no account is involved either. The embed page itself is referer-conditioned too
(measured 2026-12-19): the front's own referer selects the live pull zone, while a request without
it can be handed a suspended one, so the adapter sends the front as referer on that hop.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

from krstream.adapters.base import AdapterError, SourceAdapter, SourceGone
from krstream.htmltree import Node, parse_html
from krstream.models import Category, ContentItem, ResolvedStream, classify_kind


def urllib_path(href: str) -> str:
    """The path and query of a link the source printed, host-free, as the finder decided the host."""
    parts = urlsplit(href)
    if not parts.scheme and not parts.netloc:
        return href if href.startswith("/") else f"/{href}"
    return parts.path + (f"?{parts.query}" if parts.query else "")


def absolute_image(base_url: str, url: str) -> str:
    """The image address the source printed, made absolute against the front serving it now.

    The grid prints its covers as a mix of absolute addresses and root-relative paths, and the
    front rotates: resolving here, on every poll, is what keeps a stored poster URL pointing at the
    host the source uses today (§9.2a.2). An empty or missing address stays empty: no image means
    no poster, never a stand-in.
    """
    if not url:
        return ""
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"{base_url}{url}"
    return url


SOURCE = "nunoo"

# The page that carries this source's own browse navigation. The sections are read from it on every
# poll; the front moves its domain often, the path shapes below are the platform's, and the list of
# sections is the source's, never ours.
CATEGORIES_PATH = "/"

# One browse link as the source prints it: the all-content lane and the section lanes share a page.
_CATEGORY_LINK = re.compile(r"program_list\.php(?:\?section=(?P<section>[A-Za-z0-9_]+))?$")

SEARCH_CATEGORY = "search"

# The source's own search route, asked with a GET and the parameter its form uses.
SEARCH_PATH = "/nnnn/search.php"
SEARCH_PARAM = "stx"

PROGRAM_ROUTE = "/all/program_view.php"

# Cards per lane that get a program-page lookup per poll. The lookup is what turns a grid card
# into a row the novelty feed can answer for; the grid itself carries no date.
STAMP_BUDGET = 3

# How many players the program page is asked for when the one it named first does not answer.
# The platform hands out a different player per page load, and one of them regularly points at a
# pull zone that no longer exists (measured: a suspended CDN zone answers 403 HTML to every
# referer), so a dead answer is replaced by asking the page again — never the same player twice.
MEDIA_LOOKUPS = 3

_DATE_IN_TITLE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
# An episode printed without a date still carries its own number in the title ("제14회").
_EPISODE_NO = re.compile(r"제\s*(\d+)\s*회")
# The month bucket the platform files a programme under, printed in the cover path it serves.
_COVER_FOLDER = re.compile(r"/uploads/movie/(?P<year>\d{2})(?P<month>\d{2})/")
_EMBED_SRC = re.compile(r'<iframe[^>]+src="(?P<url>[^"]+)"', re.IGNORECASE)
_MEDIA_URL = re.compile(r'var\s+hls_url\s*=\s*"(?P<url>[^"]+)"')
_NEW_BADGE = "new-badge"
_GRID = "movie-list"
_RESULT_BLOCK = "info"


def parse_stamp(value: str) -> datetime | None:
    """An absolute date the source itself printed, taken as that day at midnight UTC."""
    match = _DATE_IN_TITLE.search(value)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return None


def posted_from_cover(url: str) -> datetime | None:
    """The month the source filed a programme, read from the bucket its own cover path names.

    The browse grid prints no date, but every programme's cover sits under
    ``/uploads/movie/YYMM/`` — the month the platform added it. That is chronology the grid
    otherwise does not carry, so it is stored as ``posted_at``: it orders a catalogue and never
    feeds the novelty feed, where only the dates the source actually printed belong.
    """
    if not url:
        return None
    match = _COVER_FOLDER.search(urlsplit(url).path)
    if match is None:
        return None
    month = int(match.group("month"))
    if not 1 <= month <= 12:
        return None
    return datetime(2000 + int(match.group("year")), month, 1, tzinfo=UTC)


def _first(node: Node, tag: str, cls: str | None = None) -> Node | None:
    for child in node.iter():
        if child.tag == tag and (cls is None or cls in child.classes):
            return child
    return None


def _program_id(href: str) -> str:
    match = re.search(r"program_view\.php\?id=(\d+)", href)
    return match.group(1) if match else ""


def parse_cards(html: str, category: str) -> list[ContentItem]:
    """Parse one server-rendered browse grid: cards, in the order the source lists them.

    The grid carries no date — it carries a badge the source puts on recent uploads — so nothing
    here is dated; the adapter stamps a bounded number of them through a program-page lookup.
    """
    tree = parse_html(html)
    grids = [node for node in tree.iter() if node.tag == "ul" and _GRID in node.classes]
    if not grids:
        raise SourceGone(f"{SOURCE}: no {_GRID} grid in a browse response")
    items: list[ContentItem] = []
    for grid in grids:
        for position, li in enumerate(grid.find_all("li")):
            link = li.find("a")
            if link is None or not _program_id(link.attr("href")):
                continue
            strong = _first(li, "strong")
            title = strong.clean_text() if strong is not None else ""
            if not title:
                continue
            img = li.find("img")
            items.append(
                ContentItem(
                    source=SOURCE,
                    source_id=_program_id(link.attr("href")),
                    title=title,
                    series_title=title,
                    category=category,
                    page_path=link.attr("href"),
                    data_target="new" if any(_NEW_BADGE in n.classes for n in li.iter()) else "",
                    thumb_url=img.attr("src") if img is not None else "",
                    rank=position,
                )
            )
    return items


def parse_episodes(html: str, category: str = "all") -> list[ContentItem]:
    """Parse the episode list a program page renders server-side.

    Each entry is one ``li`` the source itself filters on, linked with its own ``epi_id``. The
    title it prints is either the series name plus an absolute date or the series name plus the
    episode number ("제14회") — both are the source's own words. An entry whose title carries no
    date is still an episode and is kept: dropping it would hide most of a programme's run behind
    a formatting detail. The date, when printed, is the source's; the number, when printed, is the
    source's; neither is invented.
    """
    return parse_program(html, category)[1]


def parse_program(html: str, category: str = "all") -> tuple[str, list[ContentItem]]:
    """The synopsis and the episode list of one program page, from ONE parse of its body.

    A page carries hundreds of episodes and the synopsis is page-level metadata, not per-entry
    text: rebuilding the tree once per episode made a single long-running programme cost hundreds
    of full parses and kept a poll busy for minutes. One tree answers both.
    """
    tree = parse_html(html)
    description = _description_from(tree)
    items: list[ContentItem] = []
    for li in tree.iter():
        if li.tag != "li" or not li.attr("data-filter"):
            continue
        h2 = li.find("h2")
        link = h2.find("a") if h2 is not None else None
        if link is None or "epi_id=" not in link.attr("href"):
            continue
        title = link.clean_text()
        if not title:
            continue
        stamp = parse_stamp(title)
        number = _EPISODE_NO.search(title)
        series = _EPISODE_NO.sub("", _DATE_IN_TITLE.sub("", title)).strip()
        img = li.find("img")
        epi = re.search(r"epi_id=(\d+)", link.attr("href"))
        items.append(
            ContentItem(
                source=SOURCE,
                source_id=epi.group(1) if epi else "",
                title=title,
                series_title=series,
                category=category,
                page_path=link.attr("href"),
                episode_no=int(number.group(1)) if number else None,
                episode_label=f"{int(number.group(1))}회" if number else None,
                date_label=stamp.date().isoformat() if stamp else None,
                published_at=stamp,
                thumb_url=img.attr("src") if img is not None else "",
                description=description,
            )
        )
    return description, items


def _description_from(tree: Node) -> str:
    for meta in tree.iter():
        if meta.tag != "meta":
            continue
        key = (meta.attr("property") or meta.attr("name")).strip().lower()
        if key not in ("og:description", "description"):
            continue
        text = " ".join(meta.attr("content").split())
        if text:
            return text
    return ""


def parse_description(html: str) -> str:
    """The synopsis the program page publishes, read from the metadata it prints for every card.

    The source puts the same text in ``og:description`` and in ``meta[name=description]``; the
    first non-empty one is returned, unchanged. A page that carries neither yields an empty string
    — the element then has no description, which is a fact about the source, not a blank to fill.
    """
    return _description_from(parse_html(html))


def _overview(node: Node) -> str:
    """The synopsis a search result block prints under the title, when it prints one."""
    for child in node.iter():
        if child.tag == "div" and "overview" in child.classes:
            paragraph = _first(child, "p")
            text = paragraph.clean_text() if paragraph is not None else child.clean_text()
            if text:
                return text
    return ""


def parse_search(html: str) -> list[ContentItem]:
    """Parse one server-rendered search answer. The source answers Korean input natively.

    Its result blocks name the series, the source's own genre label and a synopsis; none of them
    carries a date, so search rows are listed undated, like the browse grid.
    """
    tree = parse_html(html)
    blocks = [
        node
        for node in tree.iter()
        if node.tag == "div" and _RESULT_BLOCK in node.classes and _first(node, "img") is not None
    ]
    items: list[ContentItem] = []
    for block in blocks:
        link = None
        for heading in block.iter():
            if heading.tag != "h2":
                continue
            anchor = heading.find("a")
            if anchor is not None and "program_view" in anchor.attr("href"):
                link = anchor
                break
        if link is None:
            continue
        title = link.clean_text()
        if not title:
            continue
        img = block.find("img")
        items.append(
            ContentItem(
                source=SOURCE,
                source_id=_program_id(link.attr("href")),
                title=title,
                series_title=title,
                category=SEARCH_CATEGORY,
                page_path=link.attr("href"),
                thumb_url=img.attr("src") if img is not None else "",
                description=_overview(block),
            )
        )
    return items


def media_origins(media_url: str, embed_url: str | None = None) -> list[str]:
    """The referers an edge of this platform's CDN may accept, most likely first.

    Measured on 2026-12-03: each pull zone allowlists its own origin, while the player host is
    accepted by some zones (the one serving the ``e133`` pool answered it) and refused with ``403``
    by others (``e128``). The media origin is therefore the first candidate and the player origin
    is the fallback the probe uses when a zone rejects it. Both come from the addresses the source
    itself printed, never from a constant, so a rotation carries over by itself.
    """
    origins: list[str] = []
    for candidate in (media_url, embed_url):
        if not candidate:
            continue
        parts = urlsplit(candidate)
        if not parts.scheme or not parts.netloc:
            continue
        origin = f"{parts.scheme}://{parts.netloc}/"
        if origin not in origins:
            origins.append(origin)
    return origins


def media_headers(media_url: str, embed_url: str | None = None) -> dict[str, str]:
    """The referer an edge of this platform's CDN accepts for the media it serves."""
    origins = media_origins(media_url, embed_url)
    return {"Referer": origins[0]} if origins else {}


def parse_embed_page(html: str, embed_url: str | None = None) -> ResolvedStream:
    """Read the media URL out of the platform's embed page — server-rendered, no browser needed.

    The page prints the address the player is built around, majority plain ``.mp4`` on the
    platform's CDN, sometimes a plain playlist; either way it is not DRM and it carries no
    signature, no query and no expiry. The edge's referer condition travels with the answer, so the
    client and the router's probe both present it.
    """
    match = _MEDIA_URL.search(html)
    if match is None:
        raise SourceGone(f"{SOURCE}: embed page carries no media URL")
    url = match.group("url")
    return ResolvedStream(url=url, headers=media_headers(url, embed_url), is_direct=True)


class NunooAdapter(SourceAdapter):
    name = SOURCE
    # The family's name as the contract lists it (§9.1), not the rotating front: the address the
    # finder resolves is shown beside it, so a rotation is visible without renaming the row.
    display_name = "nuunuu"
    origin = "primary"
    enabled = True
    fetches_categories = True
    categories_page = CATEGORIES_PATH
    # Every browse grid is paginated (measured 2026-12-06: the all-content lane prints 288 pages of
    # 30 programmes, each section more than a hundred pages). Page one of a section was the whole
    # catalogue the poll ever saw; the rest is walked over successive polls, newest pages first.
    paginates = True
    pages_per_poll = 40
    # "전체보기" is a view of everything, not a genre: reading it must not relabel what a section
    # already classified.
    universal_category = "all"

    def parse_categories(self, body: str) -> list[Category]:
        """The sections this source links on its own front page, in the order it prints them.

        Only links that address a browse page qualify: the same page also carries sort filters and
        pagination, and those are not categories. A section's key is the value the source itself
        uses in the query string, so nothing is invented here.
        """
        tree = parse_html(body)
        found: dict[str, Category] = {}
        for anchor in tree.find_all("a"):
            href = urllib_path(anchor.attr("href") or "")
            match = _CATEGORY_LINK.search(href)
            if match is None:
                continue
            title = " ".join(anchor.clean_text().split())
            if not title:
                continue
            section = match.group("section")
            key = section or "all"
            if key in found:
                continue
            found[key] = Category(
                key=key,
                title=title,
                path=href,
                kind=classify_kind(title),
            )
        if not found:
            raise SourceGone(f"{SOURCE}: the front page carries no browse navigation")
        return list(found.values())

    def search_path(self, query: str) -> str:
        return f"{SEARCH_PATH}?{SEARCH_PARAM}={quote(query, safe='')}"

    def play_path(self, item: ContentItem) -> str:
        """The page that carries this item's player: its own entry, or its program's default."""
        if not item.page_path:
            raise AdapterError(f"{SOURCE}: item {item.source_id} has no page path")
        return item.page_path

    # -- pure parsing (the body in memory is the only input, never a stored page) ---

    def _absolute_covers(self, items: list[ContentItem]) -> list[ContentItem]:
        """Resolve every cover against the front that serves it now, on each poll (§9.2a.2)."""
        base = self.base_url
        covers = []
        for item in items:
            cover = absolute_image(base, item.thumb_url or "")
            covers.append(
                replace(
                    item,
                    thumb_url=cover,
                    posted_at=item.posted_at or posted_from_cover(cover),
                )
            )
        return covers

    def parse_listing(
        self,
        html: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        _ = now
        return self._absolute_covers(parse_cards(html, category))

    def parse_episodes(self, html: str, category: str = "all") -> list[ContentItem]:
        return self._absolute_covers(parse_episodes(html, category))

    def parse_search(self, html: str) -> list[ContentItem]:
        return self._absolute_covers(parse_search(html))

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        return parse_embed_page(html)

    def describe(self, item: ContentItem) -> str:
        """Read one programme's own synopsis from its page, live, on the poll's budget.

        The browse grid carries no synopsis, only the program page does; the poller asks for the
        pages whose description is still missing, a bounded number per cycle, and stores what the
        source publishes. A page that has none answers an empty string, which is stored as such.
        """
        return self.enrich(item)[0]

    def enrich(self, item: ContentItem) -> tuple[str, list[ContentItem]]:
        """The synopsis and the run's own episode list, from one read of the programme's page.

        The grid lists a programme once and never lists its episodes; the programme page prints
        both the synopsis and the episodes the source itself offers. Reading it once for the
        metadata pass therefore also fills the episode list, which is otherwise reachable only for
        the handful of cards the poll stamps. Episodes are filed under the card's series title
        because that is the programme the caller opened.
        """
        if not item.page_path:
            return "", []
        body = self.get(self.play_path(item))
        description, entries = parse_program(body, item.category or "all")
        entries = self._absolute_covers(entries)
        if item.series_title:
            entries = [replace(entry, series_title=item.series_title) for entry in entries]
        return description, entries

    # -- live work ----------------------------------------------------------

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        items = self.proved_listing(self.get(self.listing_path(category)), category.key)
        stamped = 0
        for index, item in enumerate(list(items)):
            if stamped >= STAMP_BUDGET:
                break
            if item.data_target != "new":
                continue
            entries = self.parse_episodes(self.get(self.play_path(item)), category.key)
            stamped += 1
            if not entries:
                continue
            # The source stamps its newest episode; that is the card's publish time. The stamped
            # entries join the lane's rows, so the episode list the API serves is the source's own,
            # not a reconstruction — and they are filed under the card's series, which is the only
            # identity the caller can open. The entries' own titles carry the year-less name, so
            # leaving them apart would list one programme twice.
            items[index] = replace(
                item,
                published_at=entries[0].published_at or item.published_at,
                date_label=entries[0].date_label or item.date_label,
                description=entries[0].description or item.description,
            )
            items.extend(
                replace(entry, series_title=item.series_title) if item.series_title else entry
                for entry in entries
            )
        return items

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{SOURCE}: empty search query")
        return self.parse_search(self.get(self.search_path(query.strip())))

    def resolve(self, item: ContentItem) -> ResolvedStream:
        """Two live hops per click: the page that carries the embed, then the embed itself.

        The address the embed page prints is the media's, and the allowlist is the pull zone's, so
        the referer is decided empirically: the media origin first, the player origin next — both
        read from what the source printed, never a constant. The player itself is chosen by the
        program page, which names a different one on each load: when the media a player names does
        not answer (a pull zone that was suspended is common), the *page* is asked again for
        another player, uncached and a bounded number of times. Asking the same embed again only
        repeats a dead address. The last player's answer is returned when none answers, so the
        route ladder still gets its chance through a proxy.
        """
        page = self.get(self.play_path(item))
        match = _EMBED_SRC.search(page)
        if match is None:
            raise SourceGone(f"{SOURCE}: page for {item.source_id} carries no player embed")
        embed_url = match.group("url")
        embed_headers = self._embed_headers()
        stream = parse_embed_page(self.get(embed_url, headers=embed_headers), embed_url)
        alternatives: list[ResolvedStream] = []
        for _attempt in range(MEDIA_LOOKUPS):
            for origin in media_origins(stream.url, embed_url):
                candidate = replace(stream, headers={"Referer": origin})
                if self.media_answers(candidate):
                    return self._with_alternatives(candidate, alternatives)
            if stream.url not in {alt.url for alt in alternatives}:
                alternatives.append(replace(stream, via="alternative:embed"))
            page = self.get(self.play_path(item), fresh=True)
            match = _EMBED_SRC.search(page)
            if match is None:
                return self._with_alternatives(stream, alternatives)
            embed_url = match.group("url")
            stream = parse_embed_page(
                self.get(embed_url, fresh=True, headers=embed_headers), embed_url
            )
        return self._with_alternatives(stream, alternatives)

    @staticmethod
    def _with_alternatives(
        stream: ResolvedStream, alternatives: list[ResolvedStream]
    ) -> ResolvedStream:
        kept = tuple(alt for alt in alternatives if alt.url != stream.url)
        return replace(stream, alternatives=kept) if kept else stream

    def _embed_headers(self) -> dict[str, str]:
        """The referer the player host expects on its own embed page, as a browser sends it.

        Measured live on 2026-12-19: the embed page is header-conditioned. Asked with no referer
        it named a pull zone the CDN had suspended; asked with the front's referer it named the
        live pool. The value is the front the finder resolved right now, never a constant.
        """
        return {"Referer": f"{self.base_url.rstrip('/')}/"}


__all__ = ["NunooAdapter", "parse_cards", "parse_embed_page", "parse_episodes", "parse_search"]
