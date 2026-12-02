"""Turn API payloads into rows the plugin can render.

Pure functions, no Kodi imports: what a menu looks like can be tested without a box.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Row:
    label: str
    params: dict[str, str] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)
    art: dict[str, str] = field(default_factory=dict)
    playable: bool = False


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) else None


def _item_art(item: dict) -> dict[str, str]:
    thumb = _text(item.get("thumb_url")) or _text(item.get("poster_url"))
    return {"thumb": thumb, "icon": thumb} if thumb else {}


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
            "title": label,
            "also": encode_carriers(others),
        }
    return {
        "action": "play",
        "source": source,
        "id": _text(item.get("source_id")),
        "title": label,
    }


def _play_row(item: dict, *, label: str | None = None, chooser: bool = False) -> Row:
    series_title = _text(item.get("series_title"))
    hint = _text(item.get("published_hint"))
    parts = [part for part in (series_title, hint) if part]
    title = label or _text(item.get("title")) or _text(item.get("source_id"))
    info: dict[str, Any] = {
        "title": title,
        "mediatype": "episode",
        "plot": " · ".join(parts),
    }
    episode = _number(item.get("episode_no"))
    if episode is not None:
        info["episode"] = episode
    aired = _text(item.get("published_at"))
    if aired:
        info["aired"] = aired[:10]
    others = carriers(item)
    if others:
        note = f"also on: {', '.join(entry['display_name'] for entry in others)}"
        info["plot"] = f"{info['plot']} · {note}".strip(" ·")
    return Row(
        label=title,
        params=_play_params(item, label=title, chooser=chooser),
        info=info,
        art=_item_art(item),
        playable=True,
    )


def new_rows(payload: dict, *, chooser: bool = True) -> list[Row]:
    return [
        _play_row(item, chooser=chooser)
        for item in payload.get("items") or []
        if isinstance(item, dict)
    ]


def episode_rows(payload: dict, *, source: str, series_title: str = "") -> list[Row]:
    rows = []
    for item in payload.get("episodes") or []:
        if not isinstance(item, dict):
            continue
        item = {**item, "source": item.get("source") or source, "series_title": series_title}
        label = _text(item.get("episode_label")) or _text(item.get("title"))
        if series_title and label:
            label = f"{series_title} {label}"
        rows.append(_play_row(item, label=label or None))
    return rows


def source_rows(payload: dict) -> list[Row]:
    """The sources themselves: the ``Channels`` menu, named the way the service names them."""
    rows = []
    for entry in payload.get("sources") or []:
        if not isinstance(entry, dict) or not entry.get("enabled", True):
            continue
        name = _text(entry.get("name"))
        display = _text(entry.get("display_name")) or name
        address = _text(entry.get("address"))
        origin = _text(entry.get("origin"))
        notes = [part for part in (address, origin) if part]
        rows.append(
            Row(
                label=display,
                params={"action": "types", "source": name},
                info={"title": display, "plot": " · ".join(notes)},
            )
        )
    return rows


def type_rows(payload: dict, *, source: str, labels: dict[int, str] | None = None) -> list[Row]:
    """The types one source exposes now: All, plus whichever of movie / TV / other it lists.

    The kinds are read from the categories the last poll stored, so a source that starts listing a
    new kind of section grows a new entry by itself.
    """
    kinds: list[str] = []
    for group in payload.get("sources") or []:
        if not isinstance(group, dict) or _text(group.get("source")) != source:
            continue
        for entry in group.get("categories") or []:
            if not isinstance(entry, dict):
                continue
            kind = _text(entry.get("kind"))
            if kind and kind not in kinds:
                kinds.append(kind)
    names = labels or {}
    rows = [
        Row(
            label=names.get(30057, "All"),
            params={"action": "type_menu", "source": source, "kind": ""},
        )
    ]
    for kind, number in (("movie", 30058), ("tvshow", 30059), ("other", 30062)):
        if kind in kinds:
            rows.append(
                Row(
                    label=names.get(number, kind),
                    params={"action": "type_menu", "source": source, "kind": kind},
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
    """The menu inside a type: the aggregated views first, then one entry per provider.

    ``carriers`` maps each source to its display name and the kinds it lists live, so a provider
    appears under a type menu only while it actually publishes that kind — the menu follows the
    sources, never a list written down here.
    """
    text = labels or {}
    rows = [
        Row(
            label=text.get(30060, "Recently added"),
            params={"action": "series", "kind": kind, "sort": "recent"},
        ),
        Row(label=text.get(30002, "Categories"), params={"action": "categories", "kind": kind}),
        Row(
            label=text.get(30061, "Popular"),
            params={"action": "series", "kind": kind, "sort": "popular"},
        ),
    ]
    for name in sorted(carriers):
        entry = carriers[name]
        if kind and kind not in entry.get("kinds", set()):
            continue
        rows.append(
            Row(
                label=entry.get("display") or name,
                params={
                    "action": "series",
                    "source": name,
                    "kind": kind,
                    "sort": "recent",
                },
            )
        )
    return rows


def category_rows(payload: dict, *, kind: str | None = None) -> list[Row]:
    rows = []
    for group in payload.get("sources") or []:
        if not isinstance(group, dict):
            continue
        source = _text(group.get("source"))
        display = _text(group.get("display_name")) or source
        for entry in group.get("categories") or []:
            if not isinstance(entry, dict):
                continue
            if kind and _text(entry.get("kind")) != kind:
                continue
            title = _text(entry.get("title")) or _text(entry.get("key"))
            rows.append(
                Row(
                    label=f"{display} · {title}",
                    params={
                        "action": "series",
                        "category": _text(entry.get("key")),
                        "source": source,
                    },
                    info={"plot": "source: " + display},
                )
            )
    return rows


def series_rows(payload: dict, *, chooser: bool) -> list[Row]:
    rows = []
    for entry in payload.get("series") or []:
        if not isinstance(entry, dict):
            continue
        count = _number(entry.get("episodes"))
        notes = [
            part for part in (_text(entry.get("category")), _text(entry.get("source"))) if part
        ]
        plot = " · ".join(notes)
        if count is not None:
            plot = f"{plot} · {count} episode(s)".strip(" ·")
        title = _text(entry.get("title")) or _text(entry.get("source_id"))
        others = carriers(entry)
        if others:
            plot = f"{plot} · also on: {', '.join(e['display_name'] for e in others)}".strip(" ·")
        params = {
            "action": "episodes",
            "series_id": _text(entry.get("source_id")),
            "source": _text(entry.get("source")),
            "title": title,
        }
        if chooser and others:
            params = {
                "action": "choose",
                "source": _text(entry.get("source")),
                "id": "",
                "series_id": _text(entry.get("source_id")),
                "title": title,
                "also": encode_carriers(others),
            }
        rows.append(
            Row(
                label=title,
                params=params,
                info={"title": title, "mediatype": "tvshow", "plot": plot},
                art=_item_art(entry),
            )
        )
    return rows


def chooser_rows(params: dict[str, str], *, names: dict[str, str]) -> list[Row]:
    """One row per source that carries the picked title, the source it came from first.

    A row whose source also has the very item that was clicked plays it; any other row opens that
    source's episode list for the same series, because the item there has its own id.
    """
    source = _text(params.get("source"))
    series_id = _text(params.get("series_id"))
    item_id = _text(params.get("id"))
    title = _text(params.get("title"))
    rows = [
        Row(
            label=names.get(source, source),
            params={
                "action": "from",
                "source": source,
                "series_id": series_id,
                "id": item_id,
                "title": title,
            },
            info={"title": title, "plot": names.get(source, source)},
        )
    ]
    seen = {source}
    for entry in decode_carriers(_text(params.get("also"))):
        if entry["source"] in seen:
            continue
        seen.add(entry["source"])
        rows.append(
            Row(
                label=entry["display_name"],
                params={
                    "action": "from",
                    "source": entry["source"],
                    "series_id": entry["series_id"],
                    "id": "",
                    "title": title,
                },
                info={"title": title, "plot": entry["display_name"]},
            )
        )
    return rows


def search_rows(payload: dict, *, chooser: bool = True) -> list[Row]:
    seen: set[tuple[str, str]] = set()
    rows = []
    for group in ("items", "live"):
        for item in payload.get(group) or []:
            if not isinstance(item, dict) or not item.get("source_id"):
                continue
            key = (_text(item.get("source")), _text(item.get("source_id")))
            if key in seen:
                continue
            seen.add(key)
            rows.append(_play_row(item, chooser=chooser))
    return rows


def source_status_rows(payload: dict) -> list[Row]:
    """The health rows behind Settings: what each adapter last did, for troubleshooting."""
    rows = []
    for entry in payload.get("adapters") or []:
        if not isinstance(entry, dict):
            continue
        lines = []
        if entry.get("last_poll_at"):
            lines.append("last poll: " + _text(entry.get("last_poll_at")))
        if entry.get("breaker_state"):
            lines.append("circuit: " + _text(entry.get("breaker_state")))
        if entry.get("last_error"):
            lines.append("error: " + _text(entry.get("last_error")))
        if not entry.get("enabled", True):
            lines.append("disabled")
        rows.append(
            Row(
                label=_text(entry.get("name")) or "?",
                info={"title": _text(entry.get("name")), "plot": "\n".join(lines)},
            )
        )
    return rows
