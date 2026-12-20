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
# A year is how the sources disambiguate two runs of one show; it is not part of the name. Only a
# trailing one is folded, and only when it stands alone, so a title that ends in a year of its own
# ("1987") keeps it: there the digits are the whole last word.
_TRAILING_YEAR = re.compile(r"[(\[]\s*(?:19|20)\d{2}\s*[)\]]\s*$")
_BARE_YEAR = re.compile(r"(?:^|\s)(?:19|20)\d{2}$")


def normalize_title(title: str) -> str:
    """Collapse whitespace so the same series seen twice maps to the same key."""
    return _WHITESPACE.sub(" ", title).strip()


def _compact(text: str) -> str:
    """Drop every gap: Korean titles are printed with or without spaces for the same show."""
    return _WHITESPACE.sub("", text)


def match_key(title: str) -> str:
    """The key two sources' spellings of one title share, for answering "where else is this?".

    Not the identity a series is stored under — that stays source-local — only the comparison the
    cross-provider chooser makes. Case, spacing and a trailing year ("파이널 테이블 (2026)" against
    "파이널 테이블") fold away; everything else must still agree.
    """
    text = normalize_title(title)
    # A year is only ever dropped when a name is left behind: "1987" is a title, not a suffix.
    without_bracket = _TRAILING_YEAR.sub("", text).strip()
    if without_bracket:
        text = without_bracket
    without_bare = _BARE_YEAR.sub("", text).strip()
    if without_bare:
        text = without_bare
    return _compact(text).casefold()


def series_key(source: str, series_title: str) -> str:
    """Stable, source-local identifier for a series, derived from its normalized title."""
    digest = hashlib.sha1(f"{source}\x00{_compact(series_title)}".encode()).hexdigest()
    return digest[:16]


KIND_MOVIE = "movie"
KIND_TV = "tvshow"
KIND_OTHER = "other"

# The vocabulary the sources themselves use in their own navigation, used only to group a live
# category list into the type menus the client draws. It never filters anything: a category whose
# label matches no word below is still listed, under "other". The order matters — "극장판 영화" is a
# film even though it also says 애니메이션.
_KIND_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (KIND_MOVIE, ("영화", "극장", "movie", "film")),
    (
        KIND_TV,
        (
            "드라마",
            "연예",
            "오락",
            "예능",
            "시사",
            "교양",
            "다큐",
            "방송",
            "뉴스",
            "키즈",
            "여행",
            "탐방",
            "drama",
            "variety",
            "entertainment",
            "documentary",
        ),
    ),
)


def classify_kind(title: str) -> str:
    """Which of the client's type menus a live category belongs to, from the source's own label.

    A hint, never a rule: the category is listed whatever this returns, because the source exposes
    it and hiding a category the source published would be the service deciding for the user.
    """
    lowered = title.lower()
    for kind, words in _KIND_WORDS:
        if any(word.lower() in lowered for word in words):
            return kind
    return KIND_OTHER


@dataclass(frozen=True, slots=True)
class Category:
    """One browse section the source itself exposes right now.

    ``key`` is the stable slug used in URLs and in the database, ``title`` is the label the source
    printed, ``path`` is where the source links it (runtime data, never a constant) and ``kind`` is
    the type menu it groups under.
    """

    key: str
    title: str
    path: str = ""
    kind: str = KIND_OTHER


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
    # The synopsis the source itself publishes for the element (§9.2a). Empty means the source
    # published none; it is never generated, translated or replaced by the title.
    description: str = ""
    date_label: str | None = None
    published_hint: str | None = None
    published_at: datetime | None = None
    # The moment the source itself filed the element, when it prints one that is not a release
    # date — the month bucket its own cover path carries. It orders a catalogue whose grid carries
    # no date and stays out of the novelty feed: a new date column would make an archive read today
    # look like today's release.
    posted_at: datetime | None = None
    uploader: str | None = None
    # Where the source itself put this row on the page it was read from, zero-based. It is the only
    # popularity signal a listing gives us, so "popular" means "the sources list it high", never a
    # number this service invented.
    rank: int | None = None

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

    ``proxy`` is a route the *client* may be told to use for the direct rung, never a rewrite of
    ``url``. A route that needs our own egress is not described here: the resolve answer mints a
    relay method instead (§9.2b), and the bytes then pass through this service. ``via`` says how
    the answer travels — the source directly, or a named route.
    """

    url: str
    headers: dict[str, str] = field(default_factory=dict)
    expires_at: datetime | None = None
    is_direct: bool = True
    drm: dict[str, str] | None = None
    subtitles: tuple[Subtitle, ...] = ()
    proxy: dict[str, object] | None = None
    via: str = "direct"
    # Other media addresses the source itself offered for this same item, in the order the source
    # published them: another manifest flavour, rendition, mirror host, player embed, address family
    # or TLS name. The ladder offers each one in the same way after its own rungs (§9.2b.1).
    alternatives: tuple[ResolvedStream, ...] = ()
