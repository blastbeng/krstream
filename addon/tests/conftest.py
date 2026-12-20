"""Stand-in Kodi modules, so the add-on can be exercised without a box.

Kodi's Python modules exist only inside Kodi. The stubs below record what the plugin asks the UI to
do, which is enough to check menus, URLs and the resolve-to-play hand-over.
"""

from __future__ import annotations

import json
import sys
import tempfile
import types
from pathlib import Path

import pytest

ADDON_ROOT = Path(__file__).resolve().parent.parent / "plugin.video.krstream"
LIB_ROOT = ADDON_ROOT / "resources" / "lib"
REPO_ROOT = ADDON_ROOT.parent.parent
# ``special://`` paths are Kodi's, not the filesystem's, so a test that lets the add-on write (the
# self-update unpacks a package) writes here instead of into the working tree.
SPECIAL_ROOT = Path(tempfile.mkdtemp(prefix="krstream-tests-"))


def _reset() -> None:
    xbmc = sys.modules["xbmc"]
    xbmc.LOG.clear()
    xbmc.BUILTINS.clear()
    xbmc.JSONRPC.clear()
    xbmc.KODI_SETTINGS.clear()
    xbmc.KODI_SETTINGS.update(
        {
            "network.usehttpproxy": False,
            "network.httpproxytype": 0,
            "network.httpproxyserver": "",
            "network.httpproxyport": 8080,
        }
    )
    xbmcgui = sys.modules["xbmcgui"]
    xbmcgui.NOTIFICATIONS.clear()
    xbmcgui.DIALOGS.clear()
    xbmcgui.SELECT_ANSWERS.clear()
    xbmcgui.INPUT_ANSWERS.clear()
    xbmcplugin = sys.modules["xbmcplugin"]
    xbmcplugin.DIRECTORIES.clear()
    xbmcplugin.CONTENTS.clear()
    xbmcplugin.END_OF_DIRECTORY.clear()
    xbmcplugin.RESOLVED.clear()
    xbmcaddon = sys.modules["xbmcaddon"]
    xbmcaddon.SETTINGS.clear()
    xbmcaddon.SETTINGS.update(
        {
            "backend_url": "http://backend.invalid:8080",
            "page_size": "50",
            "self_update": "true",
        }
    )
    xbmcaddon.INFO.clear()
    xbmcaddon.INFO.update(
        {
            "version": "0.18.0",
            "path": "special://xbmc/addons/plugin.video.krstream",
        }
    )
    xbmcvfs = sys.modules["xbmcvfs"]
    xbmcvfs.FILES.clear()


def _build_xbmc() -> types.ModuleType:
    module = types.ModuleType("xbmc")
    module.LOGDEBUG = 0
    module.LOGINFO = 1
    module.LOGWARNING = 2
    module.LOGERROR = 3
    module.LOG = []
    module.BUILTINS = []
    module.KEYBOARD_TEXT = {"value": "", "confirmed": True}
    module.ISO_639_1 = 0
    module.LANGUAGE = "en"

    def getLanguage(format=module.ISO_639_1, translate=False):
        return module.LANGUAGE

    module.getLanguage = getLanguage

    def log(message, level=module.LOGINFO):
        module.LOG.append((level, message))

    def executebuiltin(command):
        module.BUILTINS.append(command)

    class Keyboard:
        def __init__(self, default="", heading=""):
            self._text = default

        def doModal(self):
            self._text = module.KEYBOARD_TEXT["value"]
            self.confirmed = module.KEYBOARD_TEXT["confirmed"]

        def isConfirmed(self):
            return getattr(self, "confirmed", False)

        def getText(self):
            return self._text

    module.log = log
    module.executebuiltin = executebuiltin
    module.Keyboard = Keyboard
    module.JSONRPC = []
    # Kodi's own global proxy settings, which is what the hand-off borrows for one stream.
    module.KODI_SETTINGS = {}

    def executeJSONRPC(request):
        call = json.loads(request)
        module.JSONRPC.append(call)
        method = call.get("method")
        params = call.get("params") or {}
        setting = params.get("setting")
        if method not in ("Settings.GetSettingValue", "Settings.SetSettingValue"):
            return json.dumps(
                {"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "no such method"}}
            )
        if setting not in module.KODI_SETTINGS:
            return json.dumps(
                {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "no such setting"}}
            )
        if method == "Settings.GetSettingValue":
            return json.dumps(
                {"jsonrpc": "2.0", "id": 1, "result": {"value": module.KODI_SETTINGS[setting]}}
            )
        module.KODI_SETTINGS[setting] = params.get("value")
        return json.dumps({"jsonrpc": "2.0", "id": 1, "result": True})

    module.executeJSONRPC = executeJSONRPC
    return module


def _build_xbmcgui() -> types.ModuleType:
    module = types.ModuleType("xbmcgui")
    module.NOTIFICATION_INFO = "info"
    module.NOTIFICATION_ERROR = "error"
    module.NOTIFICATIONS = []
    # Keyboard types Kodi exposes; the wizard asks for the password one to mask the field.
    module.INPUT_ALPHANUM = 0
    module.INPUT_PASSWORD = 5

    class VideoInfoTag:
        def __init__(self):
            self.data = {}

        def setTitle(self, value):
            self.data["title"] = value

        def setPlot(self, value):
            self.data["plot"] = value

        def setMediaType(self, value):
            self.data["mediatype"] = value

        def setEpisode(self, value):
            self.data["episode"] = value

        def setAired(self, value):
            self.data["aired"] = value

    class ListItem:
        def __init__(self, label="", path=""):
            self.label = label
            self.label2 = ""
            self.path = path
            self.art = {}
            self.info = {}
            self.properties = {}
            self.subtitles = []
            self.content_lookup = None
            self.tag = VideoInfoTag()

        def getPath(self):
            return self.path

        def setLabel2(self, label):
            self.label2 = label

        def setArt(self, art):
            self.art.update(art)

        def setProperty(self, key, value):
            self.properties[key] = value

        def setSubtitles(self, subtitles):
            self.subtitles = list(subtitles)

        def setContentLookup(self, enable):
            self.content_lookup = bool(enable)

        def setInfo(self, kind, info):
            self.info.update(info)

        def getVideoInfoTag(self):
            return self.tag

    class Dialog:
        def notification(self, heading, message, icon=None, time=5000):
            module.NOTIFICATIONS.append((heading, message, icon))

        def ok(self, heading, message):
            module.DIALOGS.append((heading, message))

        def select(self, heading, options, autoclose=0, preselect=-1, useDetails=False):
            module.DIALOGS.append(("select", heading, list(options), preselect))
            if module.SELECT_ANSWERS:
                return module.SELECT_ANSWERS.pop(0)
            return preselect if preselect >= 0 else -1

        def input(self, heading, defaultt="", type=0, option=0, autoclose=0, default=None):
            module.DIALOGS.append(("input", heading, defaultt))
            if module.INPUT_ANSWERS:
                return module.INPUT_ANSWERS.pop(0)
            # Nothing scripted: behave like a confirmed prefilled field.
            return defaultt

    module.DIALOGS = []
    # Scripted answers for Dialog.select / Dialog.input, consumed in call order by the tests.
    module.SELECT_ANSWERS = []
    module.INPUT_ANSWERS = []

    module.ListItem = ListItem
    module.VideoInfoTag = VideoInfoTag
    module.Dialog = Dialog
    return module


def _build_xbmcplugin() -> types.ModuleType:
    module = types.ModuleType("xbmcplugin")
    module.SORT_METHOD_UNSORTED = 0
    module.DIRECTORIES = []
    module.CONTENTS = []
    module.END_OF_DIRECTORY = []
    module.RESOLVED = []

    def addDirectoryItems(handle, items, total=0):
        module.DIRECTORIES.append((handle, list(items), total))

    def setContent(handle, content):
        module.CONTENTS.append(content)

    def addSortMethod(handle, method):
        pass

    def endOfDirectory(handle, succeeded=True, cacheToDisc=True):
        module.END_OF_DIRECTORY.append((handle, succeeded))

    def setResolvedUrl(handle, succeeded, item):
        module.RESOLVED.append((handle, succeeded, item))

    module.addDirectoryItems = addDirectoryItems
    module.setContent = setContent
    module.addSortMethod = addSortMethod
    module.endOfDirectory = endOfDirectory
    module.setResolvedUrl = setResolvedUrl
    return module


def _build_xbmcaddon() -> types.ModuleType:
    module = types.ModuleType("xbmcaddon")
    module.SETTINGS = {}
    # ``getAddonInfo`` answers from here, so a test can say which version it is running and where.
    module.INFO = {}

    class Addon:
        def __init__(self, addon_id=None):
            self.addon_id = addon_id or "plugin.video.krstream"

        def getSetting(self, key):
            return module.SETTINGS.get(key, "")

        def setSetting(self, key, value):
            module.SETTINGS[key] = value

        def getAddonInfo(self, key):
            if key == "profile":
                return "special://profile/addon_data/plugin.video.krstream/"
            return module.INFO.get(key, self.addon_id)

        def getLocalizedString(self, number):
            return f"<{number}>"

    module.Addon = Addon
    return module


def _build_xbmcvfs() -> types.ModuleType:
    module = types.ModuleType("xbmcvfs")
    module.FILES = {}

    class File:
        def __init__(self, path, mode="r"):
            self.path = path
            self.mode = mode
            self._buffer = ""
            if mode == "r":
                self._buffer = module.FILES.get(path, "")

        def read(self):
            return self._buffer

        def write(self, text):
            module.FILES[self.path] = text

        def close(self):
            pass

    def translatePath(path):
        text = str(path)
        if text.startswith("special://"):
            return str(SPECIAL_ROOT / text[len("special://") :].lstrip("/"))
        return path

    def mkdirs(path):
        return True

    module.File = File
    module.translatePath = translatePath
    module.mkdirs = mkdirs
    return module


# Installed at import time: test modules import the add-on at module level, before any fixture runs.
if "xbmc" not in sys.modules:
    sys.modules["xbmc"] = _build_xbmc()
    sys.modules["xbmcgui"] = _build_xbmcgui()
    sys.modules["xbmcplugin"] = _build_xbmcplugin()
    sys.modules["xbmcaddon"] = _build_xbmcaddon()
    sys.modules["xbmcvfs"] = _build_xbmcvfs()
if str(LIB_ROOT) not in sys.path:
    sys.path.insert(0, str(LIB_ROOT))


@pytest.fixture(autouse=True)
def clean_state():
    _reset()
    # The plugin checks for an update at launch, and its default fetch is the network: answer it here,
    # so a test that walks a menu does not phone the published repository and write a package to disk.
    # A test that means to exercise the updater injects its own fetch, so it is not answered for.
    selfupdate = sys.modules.get("krstream.selfupdate")
    original = getattr(selfupdate, "_fetch", None) if selfupdate is not None else None
    if selfupdate is not None:
        selfupdate._fetch = lambda url: b"0.0.0\n"
    yield
    if selfupdate is not None:
        selfupdate._fetch = original


@pytest.fixture
def kodi():
    return sys.modules["xbmc"], sys.modules["xbmcgui"], sys.modules["xbmcplugin"]


@pytest.fixture
def addon():
    return sys.modules["xbmcaddon"].Addon("plugin.video.krstream")
