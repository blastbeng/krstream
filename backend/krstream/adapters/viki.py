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

Playback is deliberately not this adapter's job. Streams on this source are DRM protected and the
community add-on on the box already owns them, so this module lists, searches and reports what is
new, and refuses a ``resolve`` loudly instead of pretending.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter, SourceGone
from krstream.models import KIND_MOVIE, KIND_OTHER, KIND_TV, Category, ContentItem, ResolvedStream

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

    # -- playback is not ours -----------------------------------------------

    def play_path(self, item: ContentItem) -> str:
        raise AdapterUnsupported(
            f"{self.name}: playback stays with the community add-on on the box"
        )

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        raise AdapterUnsupported(
            f"{self.name}: playback stays with the community add-on on the box"
        )


def _fallback_title(episode_number: int | None) -> str:
    """A row the source gives no name for but numbers: better a bare episode number than nothing."""
    return f"Episode {episode_number}" if episode_number is not None else ""
