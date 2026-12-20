"""The settings screen, held to the shape Kodi 21 actually reads.

Kodi drops a setting it cannot read without stopping: no Configure screen, and every
``getSetting()`` on it answers "was not found". 0.18.0 shipped a file in the old flat shape, so a
fresh install had no endpoint setting at all. The rules below are the ones in the Omega sources
(``CSettingsManager::Initialize`` walks ``section`` only; ``CSettingControlEdit::SetFormat`` accepts
``string``/``integer``/``number``/``ip``/``md5``/``urlencoded``; the default is a ``<default>``
element, not an attribute), and every label is checked against the three catalogues.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from krstream import i18n

ADDON_ROOT = Path(__file__).resolve().parent.parent / "plugin.video.krstream"
SETTINGS_XML = ADDON_ROOT / "resources" / "settings.xml"
LIB_ROOT = ADDON_ROOT / "resources" / "lib" / "krstream"

# Kodi 21 registers exactly these setting types for an add-on...
SETTING_TYPES = {"boolean", "integer", "number", "string", "path", "addon", "date", "time"}
# ...and these control formats, per control type (an unknown one makes the setting unreadable).
CONTROL_FORMATS = {
    "toggle": {"", "boolean"},
    "spinner": {"", "string", "integer", "number"},
    "edit": {"string", "integer", "number", "ip", "md5", "urlencoded"},
    "button": {""},
    "list": {"", "string", "integer"},
}
CATALOGUES = ("en_gb", "ko_kr", "it_it")


@pytest.fixture(scope="module")
def tree() -> ET.Element:
    return ET.parse(SETTINGS_XML).getroot()


def _settings(tree: ET.Element) -> dict[str, ET.Element]:
    return {setting.get("id"): setting for setting in tree.iter("setting")}


def test_the_section_level_exists_because_kodi_reads_sections_first(tree):
    # CSettingsManager::Initialize looks for <section> children and nothing else: a file whose
    # categories sit straight under <settings> loads zero settings and still reports success.
    assert tree.tag == "settings"
    assert tree.get("version") == "2"
    assert [child.tag for child in tree] == ["section"]
    section = tree[0]
    assert section.get("id") == "plugin.video.krstream"
    for category in section:
        assert category.tag == "category"
        rows = list(category)
        assert rows and all(row.tag == "group" for row in rows)
        for group in rows:
            assert group.get("id")
            assert all(row.tag == "setting" for row in group)


def test_every_setting_is_one_kodi_can_read(tree):
    settings = _settings(tree)
    assert len(settings) == len(list(tree.iter("setting"))), "duplicate setting id"
    for key, setting in settings.items():
        assert key and key == key.strip()
        assert setting.get("type") in SETTING_TYPES, f"{key}: type"
        control = setting.find("control")
        assert control is not None, f"{key}: no <control>, Kodi drops the setting"
        kind = control.get("type")
        assert kind in CONTROL_FORMATS, f"{key}: control type {kind!r}"
        assert control.get("format", "") in CONTROL_FORMATS[kind], f"{key}: control format"
        level = setting.find("level")
        assert level is not None and level.text in {"0", "1", "2", "3"}
        # The default is an element: an attribute is ignored, and an unreadable default is fatal.
        default = setting.find("default")
        assert default is not None, f"{key}: no <default> element"
        if setting.get("type") == "boolean":
            assert (default.text or "").lower() in {"true", "false"}
        elif setting.get("type") == "integer":
            int(default.text or "")
        elif setting.get("type") == "string":
            allow_empty = (setting.findtext("constraints/allowempty") or "false") == "true"
            assert default.text or allow_empty, f"{key}: empty default without <allowempty>"


def test_labels_and_help_are_numbers_that_all_three_catalogues_ship(tree):
    catalogues = [i18n.catalog(name) for name in CATALOGUES]
    numbers = set()
    for element in tree.iter():
        for attribute in ("label", "help"):
            value = element.get(attribute)
            if value is None:
                continue
            assert value.isdigit(), f"<{element.tag}> {attribute}={value!r} is not a label id"
            numbers.add(value)
        if element.tag == "heading":
            assert (element.text or "").isdigit()
            numbers.add(element.text)
    assert {"30010", "30011", "30012", "30013", "30014"} <= numbers
    for number in sorted(numbers):
        for catalogue in catalogues:
            assert catalogue.get(number), f"label {number} missing from a catalogue"


def test_the_enum_setting_keeps_its_four_languages(tree):
    language = _settings(tree)["language"]
    assert language.get("label") == "30038"
    assert language.findtext("default") == "auto"
    options = list(language.iter("option"))
    assert [option.text for option in options] == ["auto", "en", "ko", "it"]
    assert [option.get("label") for option in options] == ["30040", "30041", "30042", "30043"]


def test_every_setting_the_code_reads_is_declared(tree):
    declared = set(_settings(tree))
    required = {
        "backend_url",
        "auth_method",
        "api_key",
        "username",
        "password",
        "cache_ttl",
        "page_size",
        "device_id",
        "source_filter",
        "language",
        "verbose_logging",
        "reset_wizard",
        "self_update",
    }
    assert required <= declared
    # Anything new the code reads, so a setting cannot be read but never offered to the user.
    read = set()
    for module in LIB_ROOT.glob("*.py"):
        for found in re.finditer(r"_setting\(\s*\"([a-z_]+)\"", module.read_text("utf-8")):
            read.add(found.group(1))
        for found in re.finditer(r"^SETTING\s*=\s*\"([a-z_]+)\"", module.read_text("utf-8"), re.M):
            read.add(found.group(1))
    assert read <= declared, f"read but not declared: {sorted(read - declared)}"
