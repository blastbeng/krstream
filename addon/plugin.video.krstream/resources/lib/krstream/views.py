"""Turn API payloads into rows the plugin can render.

Pure functions, no Kodi imports: what a menu looks like can be tested without a box.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

# A trailing "(2024)" in a series title is the year the source prints, not part of the name.
_YEAR = re.compile(r"\((\d{4})\)\s*$")


@dataclass(frozen=True)
class Row:
    label: str
    params: dict[str, str] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)
    art: dict[str, str] = field(default_factory=dict)
    playable: bool = False
    # The name of one bundled navigation icon ("news", "categories"...). Catalogue rows leave it
    # empty: their art is the source's poster URL, and nothing of ours may stand in for it.
    icon: str = ""
    # A second, quieter line under the title (the source a row came from, an episode count). It is
    # what keeps an aggregate screen readable without putting a prefix in front of every title.
    label2: str = ""


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) else None


def _item_art(item: dict) -> dict[str, str]:
    """The image the service reported for this element, passed through untouched (§9.2a).

    ``poster`` is the source's own absolute URL; ``thumb_url``/``poster_url`` keep an older
    backend understandable. When the service reports none, the row carries no art at all and
    Kodi's own default icon stays: never a placeholder, never another element's image.
    """
    thumb = (
        _text(item.get("poster")) or _text(item.get("thumb_url")) or _text(item.get("poster_url"))
    )
    return {"thumb": thumb, "poster": thumb, "icon": thumb} if thumb else {}


def _summary(item: dict) -> str:
    """The description the source publishes, shown whole; empty when the source has none."""
    return _text(item.get("description"))


def carriers(item: dict) -> list[dict]:
    """The other sources carrying the same title, as the service reported them."""
    found = item.get("also_on")
    if not isinstance(found, list):
        return []
    return [
        {
            "source": _text(entry.get("source")),
            "display_name": _text(entry.get("display_name")) or _text(entry.get("source")),
            "series_id": _text(entry.get("series_id")),
        }
        for entry in found
        if isinstance(entry, dict) and entry.get("source")
    ]


def _carrier_note(others: list[dict], text) -> str:
    """How many other sources carry the title: named when there is one, counted when more.

    "Also found on 1 other sources" is the kind of line that makes a menu feel unfinished; with
    a single carrier the source's own name says more and reads correctly in all three languages.
    """
    if not others:
        return ""
    if len(others) == 1:
        name = others[0]["display_name"] or others[0]["source"]
        return text.get(30119, "Also on %s") % name
    return text.get(30066, "Also found on %d other source(s)") % len(others)


def _chooser_identity(title: str, source: str, others: list[dict]) -> tuple[str, frozenset[str]]:
    """What two rows must share to be the same screen: the title and the sources it lives on.

    When one source carries a title another source carries too, the backend attaches the carriers
    to both rows, so a mixed listing would show the same title once per provider, each row opening
    the same chooser. Two such rows are one answer, not two.
    """
    names = {entry["source"] for entry in others if entry.get("source")}
    names.add(source)
    return (" ".join(title.split()).casefold(), frozenset(names))


def encode_carriers(entries: list[dict]) -> str:
    """The carrier list as one parameter: JSON survives names with separators in them."""
    return json.dumps(
        [
            [entry.get("source", ""), entry.get("display_name", ""), entry.get("series_id", "")]
            for entry in entries
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def decode_carriers(text: str) -> list[dict]:
    """Read back what :func:`encode_carriers` wrote; a broken value is an empty list, never a crash."""
    try:
        rows = json.loads(text)
    except (TypeError, ValueError):
        return []
    if not isinstance(rows, list):
        return []
    entries = []
    for row in rows:
        if isinstance(row, list) and row and isinstance(row[0], str):
            entries.append(
                {
                    "source": row[0],
                    "display_name": row[1] if len(row) > 1 and isinstance(row[1], str) else row[0],
                    "series_id": row[2] if len(row) > 2 and isinstance(row[2], str) else "",
                }
            )
    return entries


def _play_params(item: dict, *, label: str, chooser: bool) -> dict[str, str]:
    """Where a row goes when it is clicked.

    On a screen that mixes providers the row first asks which source to play from, carrying the
    answer the service gave with it; inside one provider's own menu there is nothing to ask.
    """
    source = _text(item.get("source"))
    series_id = _text(item.get("series_id"))
    others = carriers(item)
    if chooser and others:
        return {
            "action": "choose",
            "source": source,
            "id": _text(item.get("source_id")),
            "series_id": series_id,
            # The series' own title travels with the chooser: another source names its episodes
            # differently, and its episode list must be titled from its own series, not from the
            # episode row that was clicked here.
            "series": _text(item.get("series_title")),
            "title": label,
            "also": encode_carriers(others),
        }
    return {
        "action": "play",
        "source": source,
        "id": _text(item.get("source_id")),
        "title": label,
    }


def _play_title(item: dict) -> str:
    """What a row says for one item: its title, and the episode marker when it is not in there.

    Two episodes of one programme share a title, so the episode marker is what tells them apart —
    in the listing and in anything that compares two rows for being the same answer.
    """
    title = _text(item.get("title")) or _text(item.get("source_id"))
    episode_label = _text(item.get("episode_label"))
    if episode_label and episode_label not in title:
        title = f"{title} {episode_label}".strip()
    return title


def _play_row(
    item: dict,
    *,
    label: str | None = None,
    chooser: bool = False,
    labels: dict[int, str] | None = None,
    kind: str | None = None,
    source_label: str = "",
    secondary: str = "",
) -> Row:
    text = labels or {}
    series_title = _text(item.get("series_title"))
    hint = _text(item.get("published_hint"))
    title = label or _play_title(item)
    # The series title only adds something when the row's own title does not already say it.
    series_note = "" if not series_title or title.startswith(series_title) else series_title
    parts = [part for part in (series_note, hint) if part]
    summary = _summary(item)
    info: dict[str, Any] = {
        "title": title,
        "mediatype": "movie" if kind == "movie" else "episode",
        # The source's own synopsis, whole, and nothing else: when the source publishes no
        # description this element carries none (§9.2a: no fabricated plot, no title echo, no
        # synthetic blurb). The contextual notes are a second line, not a description.
        "plot": summary,
    }
    if kind != "movie":
        episode = _number(item.get("episode_no"))
        # A date stamped as the episode number is the source's upload day, not an episode.
        if episode is not None and 0 < episode < 100000:
            info["episode"] = episode
    aired = _text(item.get("published_at"))
    if aired:
        info["aired"] = aired[:10]
    others = carriers(item)
    params = _play_params(item, label=title, chooser=chooser)
    # Where the title stays clean, the source and the context live on the second line. An
    # aggregate screen is then read as "title — source", never as one long concatenated label —
    # and the series, the upload hint and the other carriers are context, not a description.
    quiet = " · ".join(
        part
        for part in (
            source_label,
            *parts,
            secondary,
            _carrier_note(others, text) if others else "",
        )
        if part
    )
    return Row(
        label=title,
        label2=quiet,
        params=params,
        info=info,
        art=_item_art(item),
        # A row that opens the source chooser is a menu, not a stream: marking it playable makes
        # Kodi hand the menu URL to the player instead of opening it.
        playable=params.get("action") == "play",
    )


def new_rows(
    payload: dict,
    *,
    chooser: bool = True,
    labels: dict[int, str] | None = None,
    names: dict[str, str] | None = None,
) -> list[Row]:
    display_names = names or {}
    rows = []
    for item in payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        source = _text(item.get("source"))
        rows.append(
            _play_row(
                item,
                chooser=chooser,
                labels=labels,
                source_label=display_names.get(source, ""),
            )
        )
    return rows


def episode_rows(
    payload: dict,
    *,
    source: str,
    series_title: str = "",
    kind: str | None = None,
    labels: dict[int, str] | None = None,
) -> list[Row]:
    rows = []
    for item in payload.get("episodes") or []:
        if not isinstance(item, dict):
            continue
        item = {**item, "source": item.get("source") or source, "series_title": series_title}
        label = _text(item.get("episode_label")) or _text(item.get("title"))
        # A film's only row, and any episode whose own title already names the series, is not
        # repeated; only a bare episode marker ("17-1화", a date) needs the series in front.
        if series_title and label and not label.startswith(series_title):
            label = f"{series_title} {label}"
        aired = _text(item.get("published_at"))
        secondary = _text(item.get("published_hint")) or aired[:10]
        rows.append(
            _play_row(
                item,
                label=label or None,
                kind=kind,
                labels=labels,
                secondary=secondary,
            )
        )
    return rows


def source_rows(payload: dict, *, labels: dict[int, str] | None = None) -> list[Row]:
    """The sources themselves: the ``Channels`` menu, named the way the service names them."""
    text = labels or {}
    note = text.get(30088, "Open this source's own menu.")
    rows = []
    for entry in payload.get("sources") or []:
        if not isinstance(entry, dict) or not entry.get("enabled", True):
            continue
        name = _text(entry.get("name"))
        display = _text(entry.get("display_name")) or name
        address = _text(entry.get("address"))
        # The address the finder proved now sits on the second line; the internal slug stays out
        # of the screen. The plot explains what opening the row does.
        rows.append(
            Row(
                label=display,
                label2=address,
                params={"action": "types", "source": name},
                info={"title": display, "plot": note},
                icon="source",
            )
        )
    return rows


def channel_rows(payload: dict, *, labels: dict[int, str] | None = None) -> list[Row]:
    """Channels: one aggregate entry, then every enabled source by its real name."""
    text = labels or {}
    all_sources = text.get(30079, "All sources")
    rows = [
        Row(
            label=all_sources,
            params={"action": "types"},
            info={
                "title": all_sources,
                "plot": text.get(
                    30087,
                    "Every enabled source together: recently added, categories and popular.",
                ),
            },
            icon="all",
        )
    ]
    rows.extend(source_rows(payload, labels=text))
    return rows


def type_rows(
    payload: dict,
    *,
    source: str,
    labels: dict[int, str] | None = None,
    allowed: set[str] | None = None,
) -> list[Row]:
    """The types one source exposes now: All, plus whichever of movie / TV / other it lists.

    The kinds are read from the categories the last poll stored, so a source that starts listing a
    new kind of section grows a new entry by itself. An empty ``source`` is the aggregate entry and
    reads every enabled source at once.
    """
    kinds: list[str] = []
    counts: dict[str, int] = {}
    total = 0
    for group in payload.get("sources") or []:
        if not isinstance(group, dict):
            continue
        name = _text(group.get("source"))
        if source and name != source:
            continue
        if allowed is not None and name not in allowed:
            continue
        for entry in group.get("categories") or []:
            if not isinstance(entry, dict):
                continue
            total += 1
            kind = _text(entry.get("kind"))
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
                if kind not in kinds:
                    kinds.append(kind)
    names = labels or {}

    def count_note(number: int) -> str:
        return _count_note(number, names)

    all_label = names.get(30057, "All")
    all_plot = names.get(
        30090 if source else 30108,
        "Everything this source lists." if source else "Everything every enabled source lists.",
    )
    rows = [
        Row(
            label=all_label,
            label2=count_note(total),
            params={"action": "type_menu", "source": source, "kind": ""},
            info={"title": all_label, "plot": all_plot},
            icon="all",
        )
    ]
    kinds_offered = (
        ("movie", 30058, 30091, "movie", "Films only."),
        ("tvshow", 30059, 30092, "tvshow", "Series and episodes only."),
        ("other", 30062, 30093, "sections", "The other sections this source publishes."),
    )
    for kind, label_number, plot_number, icon, default_plot in kinds_offered:
        if kind not in kinds:
            continue
        label = names.get(label_number, kind)
        rows.append(
            Row(
                label=label,
                label2=count_note(counts.get(kind, 0)),
                params={"action": "type_menu", "source": source, "kind": kind},
                info={"title": label, "plot": names.get(plot_number, default_plot)},
                icon=icon,
            )
        )
    return rows


def menu_rows(
    source: str,
    kind: str,
    carriers: dict[str, dict],
    *,
    labels: dict[int, str] | None = None,
) -> list[Row]:
    """The menu inside a type.

    Inside one provider the three views are that provider's own, and no other channel is listed:
    a menu reached through ``dotoritv`` stays inside ``dotoritv``. The aggregate entry
    (``source`` empty) is the only place where the same views span every source and one row per
    provider switches to that provider's own menu.

    ``carriers`` maps each source to its display name and the kinds it lists live, so a provider
    appears under an aggregate type menu only while it actually publishes that kind — the menu
    follows the sources, never a list written down here.
    """
    text = labels or {}
    scope = {"source": source} if source else {}
    sections_offered = (
        (
            30060,
            "Recently added",
            "recent",
            {"action": "series", "sort": "recent"},
            30094,
            "The newest additions first.",
        ),
        (
            30002,
            "Categories",
            "categories",
            {"action": "categories"},
            30095,
            "The source's own sections, exactly as it lists them today.",
        ),
        (
            30061,
            "Popular",
            "popular",
            {"action": "series", "sort": "popular"},
            30096,
            "What is watched most.",
        ),
    )
    rows = []
    for label_number, default_label, icon, extra, plot_number, default_plot in sections_offered:
        label = text.get(label_number, default_label)
        rows.append(
            Row(
                label=label,
                params={**extra, "kind": kind, **scope},
                info={"title": label, "plot": text.get(plot_number, default_plot)},
                icon=icon,
            )
        )
    if source:
        return rows
    provider_note = text.get(30097, "Open this source's own views.")
    for name in sorted(carriers, key=lambda entry: carriers[entry].get("display") or entry):
        entry = carriers[name]
        if kind and kind not in entry.get("kinds", set()):
            continue
        display = entry.get("display") or name
        # A provider row opens that provider's own three views for the same kind, instead of
        # jumping into "recently added" and losing the menu the user was standing in.
        rows.append(
            Row(
                label=display,
                params={"action": "type_menu", "source": name, "kind": kind},
                info={"title": display, "plot": provider_note},
                icon="source",
            )
        )
    return rows


def category_rows(
    payload: dict,
    *,
    kind: str | None = None,
    show_source: bool = True,
    allowed: set[str] | None = None,
    group_by_source: bool = False,
    labels: dict[int, str] | None = None,
) -> list[Row]:
    """The sections the sources list right now.

    Inside one provider the categories are listed as they are, the name not repeated. Across
    providers the screen groups them by source instead of printing "source · category" thirty
    times: one readable row per provider, its own list one click away.
    """
    text = labels or {}
    groups: list[tuple[str, str, list[dict]]] = []
    for group in payload.get("sources") or []:
        if not isinstance(group, dict):
            continue
        source = _text(group.get("source"))
        if allowed is not None and source not in allowed:
            continue
        display = _text(group.get("display_name")) or source
        entries = [
            entry
            for entry in group.get("categories") or []
            if isinstance(entry, dict) and (not kind or _text(entry.get("kind")) == kind)
        ]
        if entries:
            groups.append((source, display, entries))
    if group_by_source:
        rows = []
        for source, display, entries in groups:
            params = {"action": "categories", "source": source}
            if kind:
                params["kind"] = kind
            rows.append(
                Row(
                    label=display,
                    label2=_count_note(len(entries), text),
                    params=params,
                    info={
                        "title": display,
                        "plot": text.get(30113, "Open this source's categories."),
                    },
                    icon="categories",
                )
            )
        return rows
    rows = []
    for source, display, entries in groups:
        for entry in entries:
            title = _text(entry.get("title")) or _text(entry.get("key"))
            label = f"{display} · {title}" if show_source else title
            rows.append(
                Row(
                    label=label,
                    params={
                        "action": "series",
                        "category": _text(entry.get("key")),
                        "source": source,
                    },
                    info={"title": label, "plot": title},
                    icon="categories",
                )
            )
    return rows


def _count_note(number: int, text: dict[int, str]) -> str:
    """How many categories, said the way a person says it: one category, three categories."""
    if number <= 0:
        return ""
    if number == 1:
        return text.get(30114, "1 category")
    return text.get(30112, "%d categories") % number


def _episode_note(number: int, text: dict[int, str]) -> str:
    """How many episodes, with the singular spelled out instead of printed as "1 episodes"."""
    if number == 1:
        return text.get(30115, "1 episode")
    return text.get(30032, "%d episode(s)") % number


def series_rows(
    payload: dict,
    *,
    chooser: bool,
    kind: str | None = None,
    names: dict[str, str] | None = None,
    labels: dict[int, str] | None = None,
) -> list[Row]:
    text = labels or {}
    display_names = names or {}
    rows = []
    seen_choices: set[tuple[str, frozenset[str]]] = set()
    for entry in payload.get("series") or []:
        if not isinstance(entry, dict):
            continue
        source = _text(entry.get("source"))
        entry_kind = _text(entry.get("kind")) or (kind or "")
        count = _number(entry.get("episodes"))
        parts = []
        # The provider's real name only matters where more than one provider is on screen.
        if chooser:
            parts.append(display_names.get(source) or source)
        if count is not None and (entry_kind != "movie" or count > 1):
            parts.append(_episode_note(count, text))
        others = carriers(entry)
        summary = _summary(entry)
        carrier_note = _carrier_note(others, text) if others else ""
        # The source's synopsis and nothing else (§9.2a): the menu notes are context, so they
        # live on the second line and never stand in for a description the source did not publish.
        plot = summary
        if carrier_note:
            parts.append(carrier_note)
        title = _text(entry.get("title")) or _text(entry.get("source_id"))
        info: dict[str, Any] = {
            "title": title,
            "mediatype": "movie" if entry_kind == "movie" else "tvshow",
            "plot": plot,
        }
        # The year the title already prints is handed to Kodi as the year, so a skin can sort and
        # label it without parsing the title itself.
        year = _YEAR.search(title)
        if year:
            info["year"] = int(year.group(1))
        if chooser and others:
            identity = _chooser_identity(title, source, others)
            if identity in seen_choices:
                continue
            seen_choices.add(identity)
        params = {
            "action": "episodes",
            "series_id": _text(entry.get("source_id")),
            "source": source,
            "title": title,
        }
        if entry_kind:
            params["kind"] = entry_kind
        if chooser and others:
            params = {
                "action": "choose",
                "source": source,
                "id": "",
                "series_id": _text(entry.get("source_id")),
                "title": title,
                "series": title,
                "also": encode_carriers(others),
            }
            if entry_kind:
                params["kind"] = entry_kind
        rows.append(
            Row(
                label=title,
                label2=" · ".join(part for part in parts if part),
                params=params,
                info=info,
                art=_item_art(entry),
            )
        )
    return rows


def chooser_rows(
    params: dict[str, str],
    *,
    names: dict[str, str],
    labels: dict[int, str] | None = None,
) -> list[Row]:
    """One row per source that carries the picked title, the source it came from first.

    A row whose source also has the very item that was clicked plays it; any other row opens that
    source's episode list for the same series, because the item there has its own id. The plot says
    which of the two the row will do, so the choice is about the source and not about guessing.
    """
    text = labels or {}
    source = _text(params.get("source"))
    series_id = _text(params.get("series_id"))
    item_id = _text(params.get("id"))
    title = _text(params.get("title"))
    series = _text(params.get("series")) or title
    kind = _text(params.get("kind"))
    base = {"action": "from", "title": title, "series": series}
    if kind:
        base["kind"] = kind

    def note(display: str, plays: bool) -> str:
        if plays:
            return text.get(30098, "Play this title from %s.") % display
        return text.get(30099, "Open %s's episode list for this title.") % display

    own_name = names.get(source, source)
    rows = [
        Row(
            label=own_name,
            params={**base, "source": source, "series_id": series_id, "id": item_id},
            info={"title": own_name, "plot": note(own_name, bool(item_id))},
            icon="source",
        )
    ]
    seen = {source}
    for entry in decode_carriers(_text(params.get("also"))):
        # A source the service named without a series id has nothing this screen could open.
        if entry["source"] in seen or not entry["series_id"]:
            continue
        seen.add(entry["source"])
        rows.append(
            Row(
                label=entry["display_name"],
                params={
                    **base,
                    "source": entry["source"],
                    "series_id": entry["series_id"],
                    "id": "",
                },
                info={
                    "title": entry["display_name"],
                    "plot": note(entry["display_name"], False),
                },
                icon="source",
            )
        )
    return rows


def search_rows(
    payload: dict,
    *,
    chooser: bool = True,
    labels: dict[int, str] | None = None,
    names: dict[str, str] | None = None,
) -> list[Row]:
    display_names = names or {}
    seen: set[tuple[str, str]] = set()
    seen_choices: set[tuple[str, frozenset[str]]] = set()
    rows = []
    for group in ("items", "live"):
        for item in payload.get(group) or []:
            if not isinstance(item, dict) or not item.get("source_id"):
                continue
            key = (_text(item.get("source")), _text(item.get("source_id")))
            if key in seen:
                continue
            seen.add(key)
            # The same episode found in two sources is one search hit with a source chooser, not
            # two rows that open the same chooser.
            others = carriers(item)
            source = _text(item.get("source"))
            if chooser and others:
                identity = _chooser_identity(_play_title(item), source, others)
                if identity in seen_choices:
                    continue
                seen_choices.add(identity)
            rows.append(
                _play_row(
                    item,
                    chooser=chooser,
                    labels=labels,
                    source_label=display_names.get(source, ""),
                )
            )
    return rows


def source_status_rows(
    payload: dict,
    *,
    names: dict[str, str] | None = None,
    labels: dict[int, str] | None = None,
) -> list[Row]:
    """The health rows behind the Channels menu: what each adapter last did, for troubleshooting."""
    text = labels or {}
    display_names = names or {}
    rows = []
    for entry in payload.get("adapters") or []:
        if not isinstance(entry, dict):
            continue
        name = _text(entry.get("name"))
        lines = []
        if entry.get("last_poll_at"):
            lines.append(text.get(30026, "Last poll: %s") % _text(entry.get("last_poll_at")))
        if entry.get("last_ok_at"):
            lines.append(text.get(30080, "Last success: %s") % _text(entry.get("last_ok_at")))
        if entry.get("breaker_state"):
            lines.append(text.get(30027, "Circuit: %s") % _text(entry.get("breaker_state")))
        if entry.get("last_error"):
            lines.append(text.get(30028, "Last error: %s") % _text(entry.get("last_error")))
        if not entry.get("enabled", True):
            lines.append(text.get(30081, "Disabled"))
        label = display_names.get(name) or name or "?"
        # An informational row carries no action at all: it is read, not clicked, so a click can
        # never be handed to the player as an empty URL or reload the same screen.
        rows.append(
            Row(
                label=label,
                info={"title": label, "plot": "\n".join(lines)},
                icon="status",
            )
        )
    return rows
