"""The adapter contract every source module implements.

The poll loop and the API talk to this interface only. A source module owns three things: how to
address a page (paths), how to read a page it already has (pure parsers, testable on pages built in
code) and
how to ask the network for a page (through an injected callable, so tests never touch the network).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from krstream.models import Category, ContentItem, ResolvedStream

# A callable that performs one GET and returns the decoded body. The hardened HTTP client with
# conditional GET, backoff and the circuit breaker is injected by the poll loop.
Fetcher = Callable[[str], str]

# A callable that says whether a media address the source just named answers at all: one small,
# bounded direct request, no cache, no client. A source that hands out its media from a pool of
# equivalent edges needs it, because the source itself may name a dead one.
MediaProbe = Callable[[str, Mapping[str, str], int], bool]


class AdapterError(RuntimeError):
    """A source failed in a way that must be reported, never papered over."""


class AdapterUnsupported(AdapterError):
    """The adapter does not implement this capability (e.g. search on a listing-only source)."""


class SourceGone(AdapterError):
    """The page shape changed or the item no longer exists."""


@dataclass(frozen=True, slots=True)
class AdapterHealth:
    name: str
    enabled: bool
    last_poll_at: datetime | None = None
    last_ok_at: datetime | None = None
    last_error: str | None = None
    breaker_state: str = "closed"


class HostSource(Protocol):
    """Anything that can say where a source is serving right now (see ``krstream.discovery``)."""

    def host_for(self, name: str) -> str: ...

    def invalidate(self, name: str, reason: str = "") -> None: ...


class SourceAdapter(ABC):
    """One third-party source, live at runtime.

    ``base_url`` is either an address, which is what tests hand an adapter, or the resolver that
    finds the current front on the web — because a third-party source moves and nothing here may
    name its host. The address is read through a property, so a rotation is picked up by the next
    request without rebuilding the adapter.
    """

    name: str = ""
    # What the source is called in public, as the client labels it: the identifier is a slug, the
    # display name is the real one (§9.1).
    display_name: str = ""
    # Where the source came from: a committed primary, a lane promoted by research, an official API.
    origin: str = "research"
    enabled: bool = True
    # A platform with one canonical address of its own carries it here: there is nothing to discover
    # for an official API endpoint, and no environment variable names it either.
    platform_url: str = ""

    # A source whose browse grids are paginated says so here. Page 1 is the newest and is read on
    # every poll; the poll then walks a bounded number of deeper pages per cycle and remembers where
    # it stopped, so the archive is filled over successive polls instead of in one burst (§15.5).
    paginates: bool = False
    # Pages beyond page 1 this lane may walk in one poll.
    pages_per_poll: int = 0
    # The lane that means "everything this source has". A row read there must never relabel a series
    # that one of the source's own sections already classified.
    universal_category: str = ""

    @property
    def label(self) -> str:
        """The human-visible name: the real one when declared, the identifier otherwise."""
        return self.display_name or self.name

    def __init__(
        self,
        base_url: str | HostSource,
        fetch: Fetcher | None = None,
        *,
        probe: MediaProbe | None = None,
    ) -> None:
        if isinstance(base_url, str):
            self._address = base_url.rstrip("/")
            self._hosts: HostSource | None = None
        else:
            self._address = ""
            self._hosts = base_url
        self._fetch = fetch
        self._probe = probe

    @property
    def base_url(self) -> str:
        if self._hosts is None:
            return self._address
        return self._hosts.host_for(self.name)

    @property
    def known_base_url(self) -> str:
        """The address already known, without asking the finder to search the web.

        Health and breaker reporting read this: a status answer must never wait on a discovery
        cycle, and an unknown front is simply reported as no known address.
        """
        if self._hosts is None:
            return self._address
        lookup = getattr(self._hosts, "known", None)
        if lookup is None:
            return ""
        try:
            return str(lookup().get(self.name) or "")
        except Exception:  # noqa: BLE001 - reporting must not fail on a resolver edge
            return ""

    def forget_host(self, reason: str = "") -> None:
        """Drop the remembered front: the next request discovers where the source is now."""
        if self._hosts is not None:
            self._hosts.invalidate(self.name, reason)

    # -- addressing ---------------------------------------------------------

    # Where the source publishes its own category navigation. A source whose categories are read
    # live sets ``fetches_categories``; one whose lanes are fixed API requests declares them in
    # ``lanes()`` instead, because there is no page to read a list from.
    categories_page: str = "/"
    fetches_categories: bool = False

    def lanes(self) -> Sequence[Category]:
        """Browse lanes this adapter asks for itself, when the source publishes no list to read."""
        return ()

    def parse_categories(self, body: str) -> list[Category]:
        """Read the source's own category navigation out of a page already in memory."""
        raise AdapterUnsupported(f"{self.name}: the category list is not parsed for this source")

    def fetch_categories(self) -> list[Category]:
        """What the source exposes as categories right now: read live, never a stored list."""
        if not self.fetches_categories:
            return list(self.lanes())
        return self.parse_categories(self.get(self.categories_page))

    def listing_path(self, category: Category) -> str:
        """Path of the page that lists one category, as the source itself links it."""
        if not category.path:
            raise AdapterError(f"{self.name}: category {category.key!r} carries no path")
        return category.path

    def page_path(self, category: Category, page: int) -> str:
        """Address of one page of a browse grid, in the shape the platform itself uses.

        Both paginated lanes address pages with a ``page`` query parameter on the same path the
        source links; the separator is the only difference between them, so it is derived and never
        configured per source.
        """
        path = self.listing_path(category)
        separator = "&" if "?" in path else "?"
        return f"{path}{separator}page={page}"

    # -- pure parsing (source-side shapes) ----------------------------------

    @abstractmethod
    def parse_listing(
        self,
        html: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        """Parse a listing page already in memory. Raises ``SourceGone`` when the shape is gone."""

    @abstractmethod
    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        """Parse the page that carries the media URL."""

    # -- live work ----------------------------------------------------------

    def fetch_listing(self, category: Category) -> list[ContentItem]:
        return self.proved_listing(self.get(self.listing_path(category)), category.key)

    def proved_listing(self, body: str, category: str) -> list[ContentItem]:
        """Parse a listing already fetched; a lane with no cards is the poller's call, not a verdict.

        A page that answers and is not the lane is one way a front moves; a section the source
        currently publishes empty is another thing entirely, and it looks the same from one page.
        Forgetting the address here would send every empty lane through a fresh web discovery on
        every poll, so the poller retires a front only when all of its lanes came back without
        cards while the pages still answered.
        """
        return self.parse_listing(body, category)

    @abstractmethod
    def play_path(self, item: ContentItem) -> str:
        """Path of the page that carries this item's media URL."""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return self.parse_play_page(self.get(self.play_path(item)), item)

    def describe(self, item: ContentItem) -> str:
        """The description the source publishes for this element, read live.

        Lanes whose listing already carries the synopsis (viki) and lanes that publish none
        (dotoritv) need no extra request and keep this default: an empty answer. The poller uses it
        to fill the elements whose description is still missing, a bounded number per cycle, so the
        catalogue converges on the source's own text without a burst of requests (§9.2a, §15.5).
        """
        return ""

    def enrich(self, item: ContentItem) -> tuple[str, list[ContentItem]]:
        """Everything one page of this element carries, read live once (§9.2a, §15.5).

        A lane whose programme page prints both the synopsis and the episode list fills the
        catalogue with the read the metadata pass already spends, instead of a second request per
        programme. Lanes without such a page keep the default: the synopsis only, episodes none.
        """
        return self.describe(item), []

    def media_answers(self, stream: ResolvedStream, timeout: int = 4) -> bool:
        """Whether the address the source just named answers at all, asked directly and briefly.

        A source that serves its media from a pool of equivalent edges may name one that is down
        for this network today; the source's own next answer can name another. Without a probe
        injected (tests, a lane that does not need it) the address is taken as it comes.
        """
        if self._probe is None:
            return True
        try:
            return bool(self._probe(stream.url, dict(stream.headers), timeout))
        except Exception:  # noqa: BLE001 - a probe that cannot run proves nothing
            return True

    def search(self, query: str) -> list[ContentItem]:
        raise AdapterUnsupported(f"{self.name}: search is not implemented")

    # -- helpers ------------------------------------------------------------

    def absolute_url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        if path.startswith("//"):
            return f"https:{path}"
        if path.startswith("/"):
            return f"{self.base_url}{path}"
        return f"{self.base_url}/{path}"

    def get(
        self,
        path: str,
        *,
        fresh: bool = False,
        headers: Mapping[str, str] | None = None,
    ) -> str:
        if self._fetch is None:
            raise AdapterError(f"{self.name}: no HTTP client injected")
        url = self.absolute_url(path)
        try:
            if headers:
                # A header-conditioned answer (a referer the source itself named) cannot silently
                # lose the header: dropping it would ask for a refusal and then report it as the
                # source's verdict.
                try:
                    return self._fetch(url, fresh=fresh, headers=dict(headers))  # type: ignore[call-arg]
                except TypeError as error:
                    raise AdapterError(
                        f"{self.name}: injected fetcher cannot send request headers"
                    ) from error
            if fresh:
                # A cached page cannot name a different address than the one just refused. The
                # shared client understands the keyword; a test's plain callable does not.
                try:
                    return self._fetch(url, fresh=True)  # type: ignore[call-arg]
                except TypeError:
                    pass
            return self._fetch(url)
        except AdapterError as error:
            # A page that stopped answering is the signal that the front moved: forget it here, so
            # the next request discovers where the source is now instead of retrying a dead domain.
            # A plain 400/404/410/422 from a healthy host (a page past an archive's end, a removed
            # item) is not a moved front and must not cost a discovery cycle.
            if _retire_front(error):
                self.forget_host(str(error)[:120])
            raise


def _retire_front(error: AdapterError) -> bool:
    """Whether this failure says the host itself is gone rather than answering a refusal."""
    status = getattr(error, "status", None)
    if isinstance(status, int):
        return status >= 500 or status in (401, 403, 429)
    return True


def utcnow() -> datetime:
    return datetime.now(UTC)
