"""The adapter contract every source module implements.

The poll loop and the API talk to this interface only. A source module owns three things: how to
address a page (paths), how to read a page it already has (pure parsers, testable on captures) and
how to ask the network for a page (through an injected callable, so tests never touch the network).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from krstream.models import Category, ContentItem, ResolvedStream

# A callable that performs one GET and returns the decoded body. The hardened HTTP client with
# conditional GET, backoff and the circuit breaker is injected by the poll loop.
Fetcher = Callable[[str], str]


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


class SourceAdapter(ABC):
    """One third-party source, live at runtime."""

    name: str = ""
    enabled: bool = True

    def __init__(self, base_url: str, fetch: Fetcher | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._fetch = fetch

    # -- addressing ---------------------------------------------------------

    @abstractmethod
    def categories(self) -> Sequence[Category]:
        """Categories this adapter can list, in display order."""

    @abstractmethod
    def listing_path(self, category: str) -> str:
        """Path of the page that lists one category."""

    # -- pure parsing (fixture territory) -----------------------------------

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

    def fetch_listing(self, category: str) -> list[ContentItem]:
        return self.parse_listing(self.get(self.listing_path(category)), category)

    @abstractmethod
    def play_path(self, item: ContentItem) -> str:
        """Path of the page that carries this item's media URL."""

    def resolve(self, item: ContentItem) -> ResolvedStream:
        return self.parse_play_page(self.get(self.play_path(item)), item)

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

    def get(self, path: str) -> str:
        if self._fetch is None:
            raise AdapterError(f"{self.name}: no HTTP client injected")
        return self._fetch(self.absolute_url(path))


def utcnow() -> datetime:
    return datetime.now(UTC)
