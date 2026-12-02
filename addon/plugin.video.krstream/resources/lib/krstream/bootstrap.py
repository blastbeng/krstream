"""The installer bootstrap: place the bundled add-on beside itself, once, then step aside.

``krstream-installer.zip`` is one artifact carrying two add-ons: a small installer with its own id
(``plugin.video.krstream.installer``, the entry points Kodi starts) and the version-matched
``plugin.video.krstream`` payload under ``resources/payload``. Installing fetches nothing, so a box
with no useful network still gets a complete install.

The payload is written into the sibling ``plugin.video.krstream`` directory, never over the running
installer's own directory. That keeps Kodi's replace-a-directory step — which Windows refuses while
the directory's files are loaded — out of the install path, and it is also the directory the
add-on's own updater writes to afterwards.

The first start — Kodi's service at login, or the user opening the add-on — validates the payload
(same id, the installer's version, no path escaping), writes it, removes the bundled copy, drops
stale bytecode, asks Kodi to rescan local add-ons and enables the add-on. A persisted flag then
makes every later start of the same installer version a no-op.
"""

from __future__ import annotations

import os
import shutil
from contextlib import suppress
from xml.etree import ElementTree

import xbmc
import xbmcaddon
import xbmcvfs

from krstream.selfupdate import (
    ADDON_ID,
    INSTALLER_ID,
    PAYLOAD_PATH,
    Outcome,
    install,
    is_newer,
    read_package,
)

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


def addons_dir(addon) -> str:
    """The add-ons directory that holds both the installer and the add-on it installs."""
    path = _translate(addon.getAddonInfo("path") or "").rstrip("/")
    return os.path.dirname(path) if path else ""


def target_dir(addon) -> str:
    """Where the add-on lives: a sibling of the installer, always under Kodi's add-ons directory."""
    root = addons_dir(addon)
    return os.path.join(root, ADDON_ID) if root else ""


def installed_version(path: str) -> str:
    """The version of the add-on already in ``path``, or "" when there is none readable."""
    try:
        with open(os.path.join(path, "addon.xml"), "rb") as handle:
            return (ElementTree.fromstring(handle.read()).get("version") or "").strip()
    except (OSError, ElementTree.ParseError):
        return ""


def _payload_file(root: str) -> str:
    return os.path.join(root, *PAYLOAD_PATH.split("/"))


def _drop_payload(root: str) -> None:
    """The bundled copy has served its purpose; it is the largest thing the installer wrote."""
    shutil.rmtree(os.path.join(root, "resources", "payload"), ignore_errors=True)


def install_current(*, addon=None) -> Outcome:
    """Install the bundled payload beside the installer; returns what actually happened.

    Raises ``SelfUpdateError`` when the payload cannot be read or written. The caller decides what
    to show: from the plugin, one message; from the service, a log line.
    """
    installer = addon if addon is not None else xbmcaddon.Addon(INSTALLER_ID)
    from krstream.state import Cursor

    version = (installer.getAddonInfo("version") or "").strip()
    cursor = Cursor(profile_dir(installer))
    if cursor.get(DONE_KEY) and cursor.get(VERSION_KEY) == version:
        _log("already installed; nothing to do")
        return Outcome(False, version, "already")

    root = _translate(installer.getAddonInfo("path") or "").rstrip("/")
    if not root:
        raise RuntimeError("the add-on directory is unknown")
    bundle = _payload_file(root)
    if not os.path.isfile(bundle):
        # Nothing to install: this installer has already run, or this is the full add-on.
        _log("no bundled payload; nothing to install", xbmc.LOGWARNING)
        return Outcome(False, version, "already")

    target = target_dir(installer)
    if not target:
        raise RuntimeError("the add-ons directory is unknown")
    current = installed_version(target)
    if current and is_newer(current, version):
        _log(f"installed {current} is newer than this installer's {version}; left untouched")
        with suppress(Exception):
            cursor.set(**{DONE_KEY: True, VERSION_KEY: version})
        return Outcome(False, current, "already")

    with open(bundle, "rb") as handle:
        payload = handle.read()
    files = read_package(payload, version)
    written = install(files, target)
    _drop_payload(root)
    with suppress(Exception):  # the add-on is installed; losing the flag only costs a retry
        cursor.set(**{DONE_KEY: True, VERSION_KEY: version})
    xbmc.executebuiltin(f"EnableAddon({ADDON_ID})")
    xbmc.executebuiltin("UpdateLocalAddons")
    _log(f"installed {version} into {target}: {written} files, no network used")
    return Outcome(True, version, "installed")
