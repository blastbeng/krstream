"""Viki lane: browse, search and a recent feed, straight from the third-party public API.

The request shapes are the ones the community add-on documented (see the attribution in the docs);
nothing is copied from its source. The parser knows only the response shapes recorded in the spike
report, so it reads a body already in memory and is exercised offline on pages built in code.

The client identifier this lane sends is a public client constant, and it is not written in this
repository or configured anywhere: it is read at runtime from the provider's own public web client —
the page its browser client ships, which names the identifier it signs with — and proved with a real
API request before use. The proved value is cached with a TTL and its provenance. There is no
operator path for it (§13.2b.4): the host environment and the secrets directory are not consulted,
so a rotation never needs a file edited on the host. A lane whose candidates are all refused reports
itself degraded instead of signing with a value compiled in here (see ``krstream.credentials``).

Playback goes through the source's own player page, on the same path every other lane takes (§9.2b):
the page names the stream the source would play, and the stream itself says what protects it. When
nothing does, the answer is the stream. When something does, the answer names the protection and
refuses: a licence address that only a signed app client is issued is not on any surface a browser
reaches, so there is no route for the client to carry — and this service never holds a key, asks for
one, or decrypts on the client's behalf (§10.3). The stream is therefore reported, never faked.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter, SourceGone
from krstream.models import (
    KIND_MOVIE,
    KIND_OTHER,
    KIND_TV,
    Category,
    ContentItem,
    ResolvedStream,
    Subtitle,
)

SOURCE = "viki"

# The credential name this lane asks the provider module for. The adapter never spells the value
# itself, and the host has no variable for it (§13.2b.4).
APP_ID_NAME = "app_id"

PER_PAGE = 40

SEARCH_ENDPOINT = "/v4/search.json"
VIDEOS_ENDPOINT = "/v4/videos.json"

# The identifiers the page of the provider's own web client carries. They are candidates only: the
# page also ships identifiers for its analytics and app links, so each one is proved by a real API
# request before the lane signs anything with it. Reading them here is what keeps the value out of
# this repository while the lane still works on a clean host (contract §13, strategy 2).
_APP_ID_IN_PAGE = re.compile(r'"(?:PUBLIC_)?APP_ID"\s*:\s*"([0-9A-Za-z]{4,32})"')
MAX_CANDIDATES = 6

# A category key doubles as the browse term, so there is one mapping to keep in sync and no table of
# translations to forget. The keys land in the database verbatim.
SEARCH_CATEGORY = "search"

# The browse lanes this lane asks the API for. The API addresses its catalogue by search term, so a
# lane here is a request shape rather than a category list read off a page: the lane is named by the
# term it uses, and the research log records the API's own container list as an open item.
_LANE_KINDS: tuple[tuple[str, str], ...] = (
    ("drama", KIND_TV),
    ("variety", KIND_TV),
    ("movie", KIND_MOVIE),
    ("recent", KIND_OTHER),
)

_LISTINGS: dict[str, tuple[str, dict[str, str]]] = {
    "drama": (SEARCH_ENDPOINT, {"term": "drama"}),
    "variety": (SEARCH_ENDPOINT, {"term": "variety"}),
    "movie": (SEARCH_ENDPOINT, {"term": "movie"}),
    "recent": (VIDEOS_ENDPOINT, {}),
    SEARCH_CATEGORY: (SEARCH_ENDPOINT, {}),
}

# Which language of a per-language titles dictionary this lane shows: Korean first, because the point
# of the project is Korean content and the API does carry Korean titles, then English.
TITLE_LANGUAGES = ("ko", "en")

# Response types this lane is willing to list.
ITEM_TYPES = frozenset({"series", "film", "episode", "trailer"})

_EPISODE_TYPES = frozenset({"episode", "trailer"})

# -- the player page the source publishes for an item ------------------------

# The provider's own player page for one video. Read on every click, never stored: the stream it
# names is signed and short-lived, and a catalogue row is not an address (§1).
PLAY_PATH = "videos/{id}"

# The stream the page embeds for the item: its queue carries one entry of type "video". The page
# prints that address JSON-escaped, so it is read back before it is used.
_EMBEDDED_STREAM = re.compile(r'"type"\s*:\s*"video"\s*,\s*"url"\s*:\s*"((?:[^"\\]|\\.)+)"')

# The subtitle tracks the same page lists. It prints them in two shapes (the item's own tracks and
# the player's track list), so both are read.
_SUBTITLE_TRACKS = (
    re.compile(
        r'"srclang"\s*:\s*"(?P<lang>[A-Za-z][A-Za-z-]{1,10})"[^{}]*?'
        r'"src"\s*:\s*"(?P<url>(?:[^"\\]|\\.)+)"'
    ),
    re.compile(
        r'"src"\s*:\s*"(?P<url>(?:[^"\\]|\\.)+)"[^{}]*?'
        r'"srclang"\s*:\s*"(?P<lang>[A-Za-z][A-Za-z-]{1,10})"'
    ),
)

# What a manifest says protects it, and the name a player knows each scheme by. The protection is
# the source's own statement about the stream; an identifier this table does not know is reported
# by that identifier rather than dropped, so the answer never claims a stream is clear when it is
# not. (§10: the answer differs from a clear one by this block alone.)
_KEY_SYSTEMS = {
    "com.apple.streamingkeydelivery": "fairplay",
    "com.microsoft.playready": "playready",
    "urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed": "widevine",
    "urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95": "playready",
    "urn:uuid:e2719d58-a985-b3c9-781a-b030af78d30e": "clearkey",
}

_EXT_X_KEY = re.compile(r"^#EXT-X-KEY:(?P<attrs>.+)$", re.M)
_EXT_X_VARIANT = re.compile(r"^#EXT-X-STREAM-INF:[^\n]*\n(?P<uri>[^#\s][^\n]*)$", re.M)
_ATTRIBUTE = re.compile(r'(?P<name>[A-Za-z0-9-]+)=(?:"(?P<quoted>[^"]*)"|(?P<bare>[^,]*))')
_SCHEME = re.compile(r'<ContentProtection\b[^>]*schemeIdUri="(?P<scheme>[^"]+)"')


def unescape(value: str) -> str:
    """A JSON-escaped string read back: the page prints ``\\u0026`` where the address has ``&``."""
    try:
        return json.loads(f'"{value}"')
    except (TypeError, ValueError):
        return value.replace("\\u0026", "&").replace("\\/", "/")


def embedded_stream(page: str) -> str:
    """The stream address the player page embeds for its item, decoded and absolute."""
    match = _EMBEDDED_STREAM.search(page)
    if match is None:
        raise SourceGone(f"{SOURCE}: the player page embeds no stream for this item")
    url = unescape(match.group(1))
    if not url.startswith(("http://", "https://")):
        raise SourceGone(f"{SOURCE}: the embedded stream address is not absolute")
    return url


def embedded_subtitles(page: str) -> tuple[Subtitle, ...]:
    """The subtitle tracks the page ships with the item, one per language, host-absolute."""
    found: dict[str, str] = {}
    for pattern in _SUBTITLE_TRACKS:
        for match in pattern.finditer(page):
            language = match.group("lang").lower()
            url = unescape(match.group("url"))
            if language in found or not url.startswith(("http://", "https://")):
                continue
            found[language] = url
    return tuple(Subtitle(lang=language, url=found[language]) for language in sorted(found))


def protected_key_systems(body: str) -> tuple[str, ...]:
    """Which key systems a manifest already in memory says protect it, in the order it prints them.

    An HLS key line and a DASH ``ContentProtection`` are the same fact in two shapes, so both are
    read here and the answer is one ordered list. ``METHOD=NONE`` and DASH's generic ``cenc``
    signalling carry no key system of their own, so they say nothing about what the client needs.
    """
    systems: list[str] = []
    for match in _EXT_X_KEY.finditer(body):
        attributes = {
            attribute.group("name").upper(): (
                attribute.group("quoted")
                if attribute.group("quoted") is not None
                else attribute.group("bare").strip()
            )
            for attribute in _ATTRIBUTE.finditer(match.group("attrs"))
        }
        if attributes.get("METHOD", "").upper() in ("", "NONE"):
            continue
        scheme = (attributes.get("KEYFORMAT") or attributes.get("METHOD", "")).lower()
        systems.append(_KEY_SYSTEMS.get(scheme, scheme))
    for match in _SCHEME.finditer(body):
        scheme = match.group("scheme").lower()
        if "mp4protection:2011" in scheme or "dashif.org" in scheme:
            continue
        systems.append(_KEY_SYSTEMS.get(scheme, scheme))
    return tuple(dict.fromkeys(systems))


def _query(params: Mapping[str, str]) -> str:
    """The query string exactly as the request carries it: parameters sorted."""
    return "&".join(f"{key}={quote(str(value), safe='')}" for key, value in sorted(params.items()))


def _titles(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    titles = entry.get("titles")
    return titles if isinstance(titles, dict) else {}


def pick_title(entry: Mapping[str, Any]) -> str:
    """The title this lane shows for one response entry, or an empty string when it has none."""
    titles = _titles(entry)
    for language in TITLE_LANGUAGES:
        value = titles.get(language)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for language in sorted(titles):
        value = titles[language]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def pick_description(entry: Mapping[str, Any]) -> str:
    """The synopsis the API publishes for one entry, in the same language order as its title.

    Viki ships a ``descriptions`` dictionary keyed by language. The source's own text is passed
    through unchanged; when the entry carries none, the answer is an empty string, never a title
    echo (§9.2a).
    """
    descriptions = entry.get("descriptions")
    if not isinstance(descriptions, dict):
        return ""
    for language in TITLE_LANGUAGES:
        value = descriptions.get(language)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for language in sorted(descriptions):
        value = descriptions[language]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def parse_timestamp(value: Any) -> datetime | None:
    """Read the API's ISO-8601 stamps; anything unreadable becomes ``None``, never a guess."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _image_url(entry: Mapping[str, Any]) -> str | None:
    images = entry.get("images")
    if not isinstance(images, dict):
        return None
    for key in ("poster", "atv_cover"):
        block = images.get(key)
        if isinstance(block, dict) and isinstance(block.get("url"), str) and block["url"]:
            return block["url"]
    thumbnails = images.get("thumbnails")
    if isinstance(thumbnails, dict):
        for key in sorted(thumbnails):
            block = thumbnails[key]
            if isinstance(block, dict) and isinstance(block.get("url"), str) and block["url"]:
                return block["url"]
    return None


def _number(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _api_path(entry: Mapping[str, Any]) -> str:
    """The resource path of one entry, kept host-free so the configured base URL decides the host."""
    url = entry.get("url")
    api = url.get("api") if isinstance(url, dict) else None
    if not isinstance(api, str) or not api:
        return ""
    return urlsplit(api).path


class VikiAdapter(SourceAdapter):
    name = SOURCE
    display_name = "viki"
    origin = "api"
    enabled = True
    # The platform's own API endpoint: an official API does not rotate, so there is nothing to find.
    platform_url = "https://api.viki.io"
    # The platform's own web client: the page that names the identifier its browser client signs
    # with. Read at runtime, proved before use, never copied into this file.
    web_client_url = "https://www.viki.com/"
    # Built by the registry with the credential provider; the id itself is never stored in the file.
    needs_credentials = True
    credential_names: tuple[str, ...] = (APP_ID_NAME,)

    def __init__(self, base_url, fetch=None, credentials=None, *, probe=None) -> None:
        super().__init__(base_url, fetch, probe=probe)
        self.credentials = credentials

    def lanes(self) -> list[Category]:
        """The lanes this lane asks for. Their path is computed per request, with the credential.

        Nothing about a credential is stored in a category row: the row carries the lane's key and
        kind, and ``listing_path`` builds the request when it is actually made.
        """
        return [Category(key=key, title=key, kind=kind) for key, kind in _LANE_KINDS]

    # -- the client id, proved before first use ------------------------------

    def app_id(self) -> str:
        """The client id this lane sends: read from the provider's public client, never configured.

        The provider's own web client names the identifier it signs with, so the lane reads it there
        instead of asking the operator for it; nothing is trusted until a real API request accepts
        it, and the proved value is cached with a TTL.
        """
        if self.credentials is None:
            raise AdapterUnsupported(
                f"{self.name}: the client id comes from the credential provider; none was configured"
            )
        credential = self.credentials.get(
            self.name,
            APP_ID_NAME,
            verify=self._accepts,
            discover=self.discover_app_ids,
            # A public client constant has no operator path (§13.2b.4): even when the host
            # environment happens to carry a matching name, it is not consulted.
            host_secret=False,
        )
        if credential is None:
            raise AdapterError(
                f"{self.name}: no client id the provider accepts is available "
                "(neither the host secret nor the public web client answered); "
                "the lane reports itself degraded until one is"
            )
        return credential.value

    def discover_app_ids(self) -> list[str]:
        """Candidates the provider's public web client carries, in the order it prints them.

        Candidates, not answers: the page also ships identifiers for its analytics, so the credential
        provider proves each one with a real request and keeps the first that is accepted. A page
        that cannot be read yields nothing, which the lane reports as degraded rather than guessing.
        """
        try:
            page = self.get(self.web_client_url)
        except AdapterError:
            return []
        found: list[str] = []
        for candidate in _APP_ID_IN_PAGE.findall(page):
            if candidate not in found:
                found.append(candidate)
            if len(found) >= MAX_CANDIDATES:
                break
        return found

    def _accepts(self, candidate: str) -> bool:
        """Prove a client id with one real request: only an answered listing counts."""
        body = self.get(f"{VIDEOS_ENDPOINT}?{_query({'app': candidate, 'per_page': '1'})}")
        try:
            data = json.loads(body)
        except (TypeError, ValueError):
            return False
        if not isinstance(data, dict) or data.get("error"):
            return False
        entries = data.get("response")
        return isinstance(entries, list) and bool(entries)

    # -- addressing ---------------------------------------------------------

    def listing_endpoint(self, category: str) -> str:
        if category not in _LISTINGS:
            raise AdapterError(f"{self.name}: unknown category {category!r}")
        return _LISTINGS[category][0]

    def listing_params(self, category: str, *, term: str | None = None) -> dict[str, str]:
        """The parameters of one browse request: the client id, the page size, the browse term."""
        endpoint = self.listing_endpoint(category)
        params = {"app": self.app_id(), "per_page": str(PER_PAGE)}
        params.update(_LISTINGS[category][1])
        if term is not None:
            if endpoint != SEARCH_ENDPOINT:
                raise AdapterError(f"{self.name}: {category!r} does not take a search term")
            params["term"] = term
        return params

    def listing_path(self, category: Category) -> str:
        """The listing request for one live lane: deterministic, so it is asserted offline."""
        return f"{self.listing_endpoint(category.key)}?{_query(self.listing_params(category.key))}"

    # -- pure parsing (the body in memory is the only input, never a stored page) ---

    def parse_listing(
        self,
        body: str,
        category: str,
        *,
        now: datetime | None = None,
        empty_ok: bool = False,
    ) -> list[ContentItem]:
        """Parse one API body already in memory; ``now`` is unused, this source stamps absolute times.

        An empty list is a broken lane when a browse request returns it — the front moved, or the
        identifier stopped being accepted — but a plain answer to a query, so ``empty_ok`` is what a
        search passes: no hits is a result, never an error the user has to read.
        """
        _ = now
        try:
            data = json.loads(body)
        except (TypeError, ValueError) as error:
            raise SourceGone(
                f"{self.name}: the {category} response is not JSON ({error})"
            ) from error
        if isinstance(data, dict):
            refused = data.get("error")
            if refused:
                raise SourceGone(f"{self.name}: the API refused the {category} request: {refused}")
            entries = data.get("response")
        else:
            entries = data
        if not isinstance(entries, list):
            raise SourceGone(f"{self.name}: no item list in the {category} response")
        if not entries:
            if empty_ok:
                return []
            raise SourceGone(f"{self.name}: the {category} response is an empty list")

        items: dict[str, ContentItem] = {}
        for entry in entries:
            item = self._to_item(entry, category)
            if item is not None and item.source_id not in items:
                items[item.source_id] = item
        if not items:
            raise SourceGone(f"{self.name}: items listed but none usable in {category}")
        return list(items.values())

    def _to_item(self, entry: Any, category: str) -> ContentItem | None:
        if not isinstance(entry, dict):
            return None
        kind = entry.get("type")
        if kind not in ITEM_TYPES:
            return None
        if entry.get("blocked"):
            # The source says it will not serve this row, so this lane does not offer it either.
            return None
        source_id = entry.get("id")
        if not isinstance(source_id, str) or not source_id:
            return None

        container = entry.get("container") if isinstance(entry.get("container"), dict) else {}
        own_title = pick_title(entry)
        parent_title = pick_title(container) if container else ""
        episode_number = _number(entry.get("number"))
        is_episode = kind in _EPISODE_TYPES

        if is_episode:
            series_title = parent_title or own_title
            title = own_title or parent_title or _fallback_title(episode_number)
        else:
            series_title = own_title or parent_title
            title = own_title or parent_title
        if not title or not series_title:
            return None

        label = None
        if is_episode:
            label = own_title or _fallback_title(episode_number)

        return ContentItem(
            source=self.name,
            source_id=source_id,
            title=title,
            series_title=series_title,
            category=category,
            page_path=_api_path(entry),
            data_target=str(container.get("id") or "") if container else "",
            episode_no=episode_number,
            episode_label=label,
            thumb_url=_image_url(entry) or (_image_url(container) if container else None),
            description=pick_description(entry)
            or (pick_description(container) if container else ""),
            date_label=None,
            published_hint=None,
            published_at=parse_timestamp(entry.get("updated_at"))
            or parse_timestamp(entry.get("created_at")),
            uploader=entry.get("author") if isinstance(entry.get("author"), str) else None,
        )

    # -- live work ----------------------------------------------------------

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return self.proved_listing(self.get(self.listing_path(category)), category.key)

    def search_request_path(self, query: str) -> str:
        """The search request for one query, signed with the lane's proved client id."""
        return (
            f"{SEARCH_ENDPOINT}?{_query(self.listing_params(SEARCH_CATEGORY, term=query.strip()))}"
        )

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{self.name}: empty search query")
        body = self.get(self.search_request_path(query))
        return self.parse_listing(body, SEARCH_CATEGORY, empty_ok=True)

    # -- playback: the source's own player page ------------------------------

    def play_path(self, item: ContentItem) -> str:
        """The player page of one item, on the provider's own web client.

        The catalogue also lists container rows — a series, a film — which have no player page of
        their own: they are what an episode belongs to, and asking for a page for one would fetch a
        different resource and read it as a stream. Refused here instead.
        """
        if not item.source_id.endswith("v"):
            raise AdapterUnsupported(
                f"{self.name}: {item.source_id} is a series rather than an episode; "
                "the lane plays the episodes it lists"
            )
        # The page belongs to the web client, not to the API the catalogue is read from: the
        # adapter's base is the API host, so the path is joined onto the web client's address.
        return urljoin(self.web_client_url, PLAY_PATH.format(id=item.source_id))

    def media_headers(self) -> dict[str, str]:
        """What the player page's own buttons would send, so the client sends it too."""
        return {
            "Referer": self.web_client_url,
            "Origin": self.web_client_url.rstrip("/"),
        }

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        """The stream one player page names, with the subtitle tracks it ships (§9.2a is metadata;
        this is the stream itself, so no image and no description is touched here)."""
        _ = item
        return ResolvedStream(
            url=embedded_stream(html),
            headers=self.media_headers(),
            is_direct=True,
            subtitles=embedded_subtitles(html),
        )

    def resolve(self, item: ContentItem) -> ResolvedStream:
        """The click: the page names the stream, and the stream says what protects it.

        One path for every item, whether the source protects it or not: the answer is the stream
        when nothing protects it, and a refusal that names the protection when something does. A
        refusal is the honest answer here — the licence address this source issues is signed for an
        app client, no browser surface publishes that client's pair, and a key is never something
        this service holds or asks for (§10.3, §13.2b.4). The lane therefore reports the stream, it
        never invents a route for it, and the client shows the designed message.
        """
        stream = self.parse_play_page(self.get(self.play_path(item)), item)
        systems = self.read_protection(stream.url)
        if not systems:
            return stream
        raise AdapterUnsupported(
            f"{self.name}: the stream is protected ({', '.join(systems)}) and the licence address "
            "is issued only to a signed app client, so the player has no licence route"
        )

    def read_protection(self, url: str) -> tuple[str, ...]:
        """What the manifest at ``url`` says protects the stream: one extra read, inside the budget.

        A master playlist names its variants rather than its keys, so a master that says nothing is
        asked one level deeper, through the first variant it lists. Both reads are the same small,
        cached request the rest of the lane makes (§15.5).
        """
        body = self.get(url)
        systems = protected_key_systems(body)
        if systems:
            return systems
        variant = _EXT_X_VARIANT.search(body)
        if variant is not None:
            return protected_key_systems(self.get(urljoin(url, variant.group("uri").strip())))
        return ()


def _fallback_title(episode_number: int | None) -> str:
    """A row the source gives no name for but numbers: better a bare episode number than nothing."""
    return f"Episode {episode_number}" if episode_number is not None else ""
