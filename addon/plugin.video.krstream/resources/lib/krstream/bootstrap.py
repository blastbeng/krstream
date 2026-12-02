"""The installer bootstrap: turn this add-on into the release published now, once.

``krstream-installer.zip`` is not the add-on: it is a small add-on with the same id that downloads
the current release over HTTPS and writes it over itself. Kodi starts its service at login and the
user can also open it from the add-on list; either way this module runs first, and after it the
full add-on's own modules are already on disk and can be imported.

The bootstrap is in the full add-on too (it is a few lines and shares the updater), so a later
release can be installed by the very same code path the bootstrap uses.
"""

from __future__ import annotations

import xbmc
import xbmcaddon
import xbmcvfs

from krstream.selfupdate import ADDON_ID, Outcome, install_latest


def profile_dir(addon) -> str:
    raw = addon.getAddonInfo("profile")
    try:
        return xbmcvfs.translatePath(raw)
    except AttributeError:  # very old Kodi exposed it on xbmc
        return xbmc.translatePath(raw)


def _log(message: str, level: int = xbmc.LOGINFO) -> None:
    xbmc.log(f"[krstream installer] {message}", level)


def install_current(*, addon=None) -> Outcome:
    """Force the published release over this add-on; returns the updater's outcome.

    Raises ``SelfUpdateError`` when the release cannot be read or written. The caller decides what
    to show: from the plugin, a message; from the service, a log line.
    """
    installed = addon if addon is not None else xbmcaddon.Addon(ADDON_ID)
    from krstream.state import Cursor

    cursor = Cursor(profile_dir(installed))
    _log(f"installing the published release over {installed.getAddonInfo('version')}")
    return install_latest(installed, cursor, force=True, log=_log)
