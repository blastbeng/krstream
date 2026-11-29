"""Turn API payloads into rows the plugin can render.

Pure functions, no Kodi imports: what a menu looks like can be tested without a box.
"""

from __future__ import annotations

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


def _play_row(item: dict, *, label: str | None = None) -> Row:
    series_title = _text(item.get("series_title"))
    hint = _text(item.get("published_hint"))
    parts = [part for part in (series_title, hint) if part]
    info: dict[str, Any] = {
        "title": label or _text(item.get("title")),
        "mediatype": "episode",
        "plot": " · ".join(parts),
    }
    episode = _number(item.get("episode_no"))
    if episode is not None:
        info["episode"] = episode
    aired = _text(item.get("published_at"))
    if aired:
        info["aired"] = aired[:10]
    title = label or _text(item.get("title")) or _text(item.get("source_id"))
    return Row(
        label=title,
        params={
            "action": "play",
            "source": _text(item.get("source")),
            "id": _text(item.get("source_id")),
            "title": title,
        },
        info=info,
        art=_item_art(item),
        playable=True,
    )


def new_rows(payload: dict) -> list[Row]:
    return [_play_row(item) for item in payload.get("items") or [] if isinstance(item, dict)]


def episode_rows(payload: dict, *, source: str, series_title: str = "") -> list[Row]:
    rows = []
    for item in payload.get("episodes") or []:
        if not isinstance(item, dict):
            continue
        item = dict(item)
        item.setdefault("source", source)
        label = _text(item.get("episode_label")) or _text(item.get("title"))
        if series_title and label:
            label = f"{series_title} {label}"
        rows.append(_play_row(item, label=label or None))
    return rows


def category_rows(payload: dict) -> list[Row]:
    rows = []
    for group in payload.get("sources") or []:
        if not isinstance(group, dict):
            continue
        source = _text(group.get("source"))
        for entry in group.get("categories") or []:
            if not isinstance(entry, dict):
                continue
            title = _text(entry.get("title")) or _text(entry.get("key"))
            rows.append(
                Row(
                    label=title,
                    params={
                        "action": "series",
                        "category": _text(entry.get("key")),
                        "source": source,
                    },
                    info={"plot": "source: " + source},
                )
            )
    return rows


def series_rows(payload: dict) -> list[Row]:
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
        rows.append(
            Row(
                label=_text(entry.get("title")) or _text(entry.get("source_id")),
                params={
                    "action": "episodes",
                    "series_id": _text(entry.get("source_id")),
                    "source": _text(entry.get("source")),
                    "series_title": _text(entry.get("title")),
                },
                info={"title": _text(entry.get("title")), "mediatype": "tvshow", "plot": plot},
                art=_item_art(entry),
            )
        )
    return rows


def search_rows(payload: dict) -> list[Row]:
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
            rows.append(_play_row(item))
    return rows


def source_rows(payload: dict) -> list[Row]:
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
