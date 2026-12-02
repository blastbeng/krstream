"""The installer bootstrap: place the bundled add-on over itself, once, then disappear.

``krstream-installer.zip`` is one artifact carrying two things: this small add-on (krstream's own
id, the entry points Kodi starts) and the version-matched ``plugin.video.krstream`` payload under
``resources/payload``. Installing fetches nothing: the add-on travels inside the zip, so a box with
no useful network still gets a complete install.

The first start — Kodi's service at login, or the user opening the add-on — validates the payload
(same id, the installer's version, no path escaping), writes it over this add-on's directory,
removes the payload copy, drops stale bytecode, asks Kodi to rescan local add-ons and enables the
add-on. A persisted flag then makes every later start a no-op, even if this file is somehow still
the one running.
"""

from __future__ import annotations

import os
import shutil

import xbmc
import xbmcaddon
import xbmcvfs

from krstream.selfupdate import ADDON_ID, PAYLOAD_PATH, Outcome, install, read_package

DONE_KEY = "installer_done"
VERSION_KEY = "installer_version"


def _translate(path: str) -> str:
    if not path.startswith("special://"):
        return path
    try:
        return xbmcvfs.translatePath(path)
    except AttributeError:  # very old Kodi exposed it on xbmc
        return xbmc.translatePath(path)


def profile_dir(addon) -> str:
    return _translate(addon.getAddonInfo("profile"))


def _log(message: str, level: int = xbmc.LOGINFO) -> None:
    xbmc.log(f"[krstream installer] {message}", level)


def _payload_file(root: str) -> str:
    return os.path.join(root, *PAYLOAD_PATH.split("/"))


def _drop_payload(root: str) -> None:
    """The bundled copy has served its purpose; it is the largest thing the installer wrote."""
    shutil.rmtree(os.path.join(root, "resources", "payload"), ignore_errors=True)


def install_current(*, addon=None) -> Outcome:
    """Install the bundled payload over this add-on; returns what actually happened.

    Raises ``SelfUpdateError`` when the payload cannot be read or written. The caller decides what
    to show: from the plugin, one message; from the service, a log line.
    """
    installed = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
    from krstream.state import Cursor

    version = (installed.getAddonInfo("version") or "").strip()
    cursor = Cursor(profile_dir(installed))
    if cursor.get(DONE_KEY):
        _log("already installed; nothing to do")
        return Outcome(False, version, "already")

    root = _translate(installed.getAddonInfo("path") or "").rstrip("/")
    if not root:
        raise RuntimeError("the add-on directory is unknown")
    bundle = _payload_file(root)
    if not os.path.isfile(bundle):
        # This is the full add-on already: a later start imports the real modules and never
        # reaches this function, but a stale entry point must not fail on a missing payload.
        _log("no bundled payload; this is the full add-on", xbmc.LOGWARNING)
        return Outcome(False, version, "already")

    with open(bundle, "rb") as handle:
        payload = handle.read()
    files = read_package(payload, version)
    written = install(files, root)
    _drop_payload(root)
    cursor.set(**{DONE_KEY: True, VERSION_KEY: version})
    xbmc.executebuiltin(f"EnableAddon({ADDON_ID})")
    xbmc.executebuiltin("UpdateLocalAddons")
    _log(f"installed {version}: {written} files, no network used")
    return Outcome(True, version, "installed")
