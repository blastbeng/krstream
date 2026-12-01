"""The add-on's own language: three shipped catalogues, one setting, one rule.

The setting (``language``) is an enum: ``auto``, ``en``, ``ko``, ``it``. ``auto`` follows the
language Kodi itself is using; an explicit value wins over it. The catalogues are the committed
strings.po files the add-on ships, parsed here so the override can work: Kodi's own
``getLocalizedString`` always follows Kodi, so it cannot be the single source when the add-on is
asked to speak another of the three. One rule closes the gaps: anything we cannot place among
the three shipped languages — a Kodi language we do not have, a catalogue entry we are missing —
reads in English.

Kodi renders the settings screen itself, in Kodi's language; that screen is the one surface the
override cannot reach. Everything the add-on draws — menus, list labels, dialogs, notifications —
goes through here.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

# This module lives in resources/lib/krstream/; the catalogues sit in resources/language/.
LANGUAGE_DIR = Path(__file__).resolve().parents[2] / "language"

SHIPPED = {"en": "en_gb", "ko": "ko_kr", "it": "it_it"}
DEFAULT = "en_gb"

_BLOCK = re.compile(
    r'msgctxt "(#\d+)"\s*\nmsgid "(.*?)"\s*\nmsgstr "(.*?)"(?=\s*\n\s*\n|\s*\Z)',
    re.S,
)


def resolve(setting: str, kodi_language: str = "") -> str:
    """Which catalogue the add-on reads, given the setting and Kodi's own language."""
    choice = (setting or "").strip().lower()
    if choice in SHIPPED:
        return SHIPPED[choice]
    # auto (empty, unknown — the fallback is the same): follow Kodi when we ship it.
    follow = (kodi_language or "").strip().lower()
    return SHIPPED.get(follow, DEFAULT)


@lru_cache(maxsize=3)
def catalog(language: str) -> dict[str, str]:
    """Read one catalogue into {string id: text}. The source language stores its text in the
    msgid and keeps msgstr empty; the translated ones store it in msgstr."""
    path = LANGUAGE_DIR / f"resource.language.{language}" / "strings.po"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    entries: dict[str, str] = {}
    for context, msgid, msgstr in _BLOCK.findall(text):
        label = msgstr or msgid
        if label:
            entries[context.lstrip("#")] = label
    return entries


def lookup(setting: str, number: int, kodi_language: str = "") -> str:
    """The text for a string id in the language the rules resolve to; empty when not found, so
    the caller can fall back the way it always did."""
    entry = catalog(resolve(setting, kodi_language)).get(str(number))
    if not entry and resolve(setting, kodi_language) != DEFAULT:
        entry = catalog(DEFAULT).get(str(number))
    return entry or ""
