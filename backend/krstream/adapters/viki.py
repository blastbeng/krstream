"""Viki lane: browse, search and a recent feed, straight from the third-party public API.

The request shape and the signature scheme are the ones published in the community add-on this lane
mirrors (see the attribution in the documentation); nothing is copied from its source. Everything the
parser knows about responses is derived from the shapes recorded in the spike report, so the parser
is pure: it reads a body that is already in memory and is exercised offline on pages built in code.

Playback is deliberately not this adapter's job. Streams on this source are DRM protected and the
community add-on on the box already owns them, so this module lists, searches and reports what is
new, and refuses a ``resolve`` loudly instead of pretending.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter, SourceGone
from krstream.models import Category, ContentItem, ResolvedStream

SOURCE = "viki"

# The public client values published in the community add-on's source. They identify the client
# software, not a person, which is why they can live in a public repository at all: a user account,
# if one is ever needed, stays on the machine that runs the stack.
APP_ID = "100005a"
APP_SECRET = (
    "d96704b180208dbb2efa30fe44c48bd8690441af9f567ba8fd710a72badc85198f7472"  # secret-check: allow
)
DEVICE_ID = "86085977d"
APP_VERSION = "6.11.3"

PER_PAGE = 40

SEARCH_ENDPOINT = "/v4/search.json"
VIDEOS_ENDPOINT = "/v4/videos.json"

# A category key doubles as the browse term, so there is one mapping to keep in sync and no table of
# translations to forget. The keys land in the database verbatim.
SEARCH_CATEGORY = "search"
CATEGORIES: tuple[Category, ...] = (
    Category("drama", "드라마"),
    Category("variety", "예능"),
    Category("movie", "영화"),
    Category("recent", "최신"),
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
    """The query string exactly as the signature is computed over it: parameters sorted."""
    return "&".join(f"{key}={quote(str(value), safe='')}" for key, value in sorted(params.items()))


def sign_string(path: str, params: Mapping[str, str], timestamp: str) -> str:
    """The exact string that gets signed: the path, its sorted query, then ``&t=<timestamp>``."""
    return f"{path}?{_query(params)}&t={timestamp}"


def signature(string: str) -> str:
    """HMAC-SHA1 of a request string with the public client secret, as the scheme describes it."""
    return hmac.new(APP_SECRET.encode(), string.encode(), hashlib.sha1).hexdigest()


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
    categories_order = CATEGORIES
    # The platform's own API endpoint, not a rotating front: there is nothing to discover for it,
    # and the public app credentials this adapter signs with are published in its catalogue.
    platform_url = "https://api.viki.io"

    def categories(self) -> Sequence[Category]:
        return CATEGORIES

    # -- addressing ---------------------------------------------------------

    def listing_endpoint(self, category: str) -> str:
        if category not in _LISTINGS:
            raise AdapterError(f"{self.name}: unknown category {category!r}")
        return _LISTINGS[category][0]

    def listing_params(self, category: str, *, term: str | None = None) -> dict[str, str]:
        """The parameters of one browse request: the public app id, the page size, the browse term."""
        endpoint = self.listing_endpoint(category)
        params = {"app": APP_ID, "per_page": str(PER_PAGE)}
        params.update(_LISTINGS[category][1])
        if term is not None:
            if endpoint != SEARCH_ENDPOINT:
                raise AdapterError(f"{self.name}: {category!r} does not take a search term")
            params["term"] = term
        return params

    def listing_path(self, category: str) -> str:
        """The unsigned listing request: deterministic, so it can be asserted offline."""
        return f"{self.listing_endpoint(category)}?{_query(self.listing_params(category))}"

    def signed_path(
        self,
        category: str,
        *,
        term: str | None = None,
        timestamp: str | None = None,
    ) -> str:
        """The listing request with ``t`` and the signature appended, as the scheme describes it.

        The community add-on sends the timestamp and the signature as headers. The shared HTTP client
        handed to this adapter sends no extra headers, so they ride in the query string, which the
        source accepts the same way.
        """
        endpoint = self.listing_endpoint(category)
        params = self.listing_params(category, term=term)
        moment = timestamp or str(int(time.time()))
        canonical = sign_string(endpoint, params, moment)
        return f"{canonical}&sign={signature(canonical)}"

    # -- pure parsing (the body in memory is the only input, never a stored page) ---

    def parse_listing(
        self,
        body: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        """Parse one API body already in memory; ``now`` is unused, this source stamps absolute times."""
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
            date_label=None,
            published_hint=None,
            published_at=parse_timestamp(entry.get("updated_at"))
            or parse_timestamp(entry.get("created_at")),
            uploader=entry.get("author") if isinstance(entry.get("author"), str) else None,
        )

    # -- live work ----------------------------------------------------------

    def fetch_listing(self, category: str) -> list[ContentItem]:
        return self.proved_listing(self.get(self.signed_path(category)), category)

    def search(self, query: str) -> list[ContentItem]:
        if not query.strip():
            raise AdapterError(f"{self.name}: empty search query")
        body = self.get(self.signed_path(SEARCH_CATEGORY, term=query.strip()))
        return self.parse_listing(body, SEARCH_CATEGORY)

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
