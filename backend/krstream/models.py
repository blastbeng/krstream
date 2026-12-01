"""Normalized values that cross the adapter boundary.

Adapters turn a third-party page into these dataclasses; the poll loop and the API only ever see
them, so one source changing its markup can never leak into another source's code path.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime

_WHITESPACE = re.compile(r"\s+")


def normalize_title(title: str) -> str:
    """Collapse whitespace so the same series seen twice maps to the same key."""
    return _WHITESPACE.sub(" ", title).strip()


def series_key(source: str, series_title: str) -> str:
    """Stable, source-local identifier for a series, derived from its normalized title."""
    digest = hashlib.sha1(f"{source}\x00{normalize_title(series_title)}".encode()).hexdigest()
    return digest[:16]


@dataclass(frozen=True, slots=True)
class Category:
    key: str
    title: str


@dataclass(frozen=True, slots=True)
class ContentItem:
    """One episode (or one film) as listed by a source."""

    source: str
    source_id: str
    title: str
    series_title: str
    category: str
    page_path: str
    data_target: str = ""
    episode_no: int | None = None
    episode_label: str | None = None
    thumb_url: str | None = None
    date_label: str | None = None
    published_hint: str | None = None
    published_at: datetime | None = None
    uploader: str | None = None

    @property
    def series_key(self) -> str:
        return series_key(self.source, self.series_title)


@dataclass(frozen=True, slots=True)
class Subtitle:
    lang: str
    url: str


@dataclass(frozen=True, slots=True)
class ResolvedStream:
    """The answer to a click: a live URL plus the conditions attached to it.

    ``proxy`` is a route the *client* is told to use, never a rewrite of ``url``: the player asks
    the source for its own address through that proxy, so the stream never passes through this
    service. ``via`` says how the answer travels — the source directly, a named proxy route, or the
    service itself when a lane could not be handed off.
    """

    url: str
    headers: dict[str, str] = field(default_factory=dict)
    expires_at: datetime | None = None
    is_direct: bool = True
    drm: dict[str, str] | None = None
    subtitles: tuple[Subtitle, ...] = ()
    proxy: dict[str, object] | None = None
    via: str = "direct"
