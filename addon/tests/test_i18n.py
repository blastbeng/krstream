"""The language rule, end to end: three catalogues, one setting, English as the floor.

The rule is the product one: an explicit setting wins over Kodi's language, ``auto`` follows
Kodi, and a language we do not ship reads in English. Everything here runs on the committed
catalogues — no network, no Kodi box.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

# The helpers the plug-in suite uses; pytest puts this directory on sys.path.
from test_plugin import FakeClient, make_plugin

from krstream import i18n

ADDON_ROOT = Path(__file__).resolve().parent.parent / "plugin.video.krstream"
SETTINGS_XML = ADDON_ROOT / "resources" / "settings.xml"


@pytest.fixture
def kodi_lang(kodi):
    """The xbmc stub, with its Kodi language put back the way the suite found it."""
    xbmc = kodi[0]
    yield xbmc
    xbmc.LANGUAGE = "en"


def test_resolve_prefers_the_setting_and_falls_back_to_english():
    # An explicit choice wins, whatever Kodi speaks.
    assert i18n.resolve("it", "ko") == "it_it"
    assert i18n.resolve("en", "it") == "en_gb"
    assert i18n.resolve("ko", "") == "ko_kr"
    # auto (or empty) follows Kodi when we ship the language...
    assert i18n.resolve("auto", "en") == "en_gb"
    assert i18n.resolve("auto", "ko") == "ko_kr"
    assert i18n.resolve("auto", "it") == "it_it"
    # ...and reads in English when we do not.
    assert i18n.resolve("auto", "fr") == "en_gb"
    assert i18n.resolve("auto", "") == "en_gb"
    assert i18n.resolve("", "ja") == "en_gb"


def test_catalogues_parse_and_agree_on_the_id_set():
    en = i18n.catalog("en_gb")
    ko = i18n.catalog("ko_kr")
    it = i18n.catalog("it_it")
    assert len(en) >= 43  # every shipped string parses, not just the first lines
    assert en.keys() == ko.keys() == it.keys()
    # The strings the settings screen and the menus just gained, in all three languages.
    for number in ("30037", "30038", "30039", "30040", "30041", "30042", "30043"):
        assert en[number] and ko[number] and it[number]
    assert en["30038"] == "Language"
    assert ko["30038"] == "언어"
    assert it["30038"] == "Lingua"


def test_lookup_serves_each_language_and_keeps_english_as_the_floor():
    assert i18n.lookup("it", 30001, "en") == "Novità dall'ultima visita"
    assert i18n.lookup("ko", 30001, "en") == "지난 방문 이후 새 항목"
    assert i18n.lookup("auto", 30001, "en") == "New since last visit"
    assert i18n.lookup("auto", 30001, "fr") == "New since last visit"


def test_plugin_menus_follow_the_language_setting(kodi, kodi_lang, addon):
    _, _, xbmcplugin = kodi
    # Explicit Italian beats the stub's English Kodi language.
    addon.setSetting("language", "it")
    make_plugin("", client=FakeClient(), addon=addon).run()
    labels = [item[1].label for item in xbmcplugin.DIRECTORIES[-1][1]]
    assert labels[:2] == ["Ultime novità", "Novità dall'ultima visita"]

    # auto with a Kodi language we do not ship: the menus read in English.
    addon.setSetting("language", "auto")
    kodi_lang.LANGUAGE = "fr"
    make_plugin("", client=FakeClient(), addon=addon).run()
    labels = [item[1].label for item in xbmcplugin.DIRECTORIES[-1][1]]
    assert labels[:2] == ["Latest additions", "New since last visit"]


def test_settings_xml_declares_the_language_enum():
    root = ET.parse(SETTINGS_XML).getroot()
    settings = {s.get("id"): s for s in root.iter("setting")}
    language = settings["language"]
    assert language.get("label") == "30038"
    assert language.get("help") == "30039"
    assert language.findtext("default") == "auto"
    options = list(language.iter("option"))
    assert [o.text for o in options] == ["auto", "en", "ko", "it"]
    option_labels = [o.get("label") for o in options]
    assert option_labels == ["30040", "30041", "30042", "30043"]
    # Every label the settings screen references resolves in all three catalogues.
    catalogues = [i18n.catalog(language_name) for language_name in ("en_gb", "ko_kr", "it_it")]
    for number in {language.get("label"), "30039", *option_labels}:
        assert all(catalogue.get(number) for catalogue in catalogues)
