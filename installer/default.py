"""Kodi's first call into the installer: place the bundled add-on, then open it.

``krstream-installer.zip`` carries this bootstrap and, inside it, the version-matched add-on under
``resources/payload``. Nothing is downloaded: the payload is written beside this add-on (its own
directory, never this one) and the real plugin is opened with a fresh invocation, so it runs as
itself and not under the installer's id. When the payload cannot be written there is no plugin to
open yet, so the user gets one honest sentence and the log keeps the reason.
"""

import os
import sys

ADDON_ROOT = os.path.dirname(os.path.abspath(__file__))

sys.path.insert(0, os.path.join(ADDON_ROOT, "resources", "lib"))

import xbmc  # noqa: E402
import xbmcaddon  # noqa: E402
import xbmcgui  # noqa: E402
from krstream.bootstrap import install_current  # noqa: E402
from krstream.selfupdate import ADDON_ID, INSTALLER_ID  # noqa: E402

PLUGIN = "plugin://" + ADDON_ID + "/"


def _explain(error: BaseException) -> None:
    try:
        addon = xbmcaddon.Addon(INSTALLER_ID)
        text = addon.getLocalizedString(30083) or "krstream could not install itself."
        xbmcgui.Dialog().ok(
            addon.getAddonInfo("name"),
            f"{text}\n\n{type(error).__name__}: {error}",
        )
    except Exception:  # noqa: BLE001 - there is nothing left to report with
        pass
    xbmc.log(f"[krstream installer] installation failed: {error!r}", xbmc.LOGERROR)


def _open_addon() -> None:
    """Hand the click to the installed add-on.

    ``Container.Update`` re-points this window at the real plugin, so the listing the user sees is
    the add-on's own, rendered under its own id and its own handle. ``RunPlugin`` cannot do that: a
    plugin started that way gets no container and can never call ``endOfDirectory``.
    """
    has_addon = getattr(xbmc, "getCondVisibility", None)
    if has_addon is not None:
        try:
            if not has_addon(f"System.HasAddon({ADDON_ID})"):
                xbmc.log("[krstream installer] the add-on is not loaded yet", xbmc.LOGWARNING)
                return
        except Exception:  # noqa: BLE001 - the builtin below is still worth trying
            pass
    xbmc.executebuiltin(f'Container.Update("{PLUGIN}")')


try:
    install_current()
except Exception as error:  # noqa: BLE001 - the bootstrap is the last thing able to speak
    _explain(error)
    sys.exit(1)

if __name__ == "__main__":
    _open_addon()
