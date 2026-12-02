"""Kodi's first call into the installer: write the bundled add-on, then run it.

``krstream-installer.zip`` carries this bootstrap and, inside it, the version-matched add-on under
``resources/payload``. Nothing is downloaded: the payload is installed over this add-on's directory
before the first menu, then the same invocation is handed to the real plugin. When the payload is
unreadable there is no plugin to run yet, so the user gets one honest sentence and the log keeps
the reason.
"""

import os
import sys

ADDON_ROOT = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(ADDON_ROOT, "resources", "lib", "krstream", "plugin.py")

sys.path.insert(0, os.path.join(ADDON_ROOT, "resources", "lib"))

import xbmc  # noqa: E402
import xbmcaddon  # noqa: E402
import xbmcgui  # noqa: E402
from krstream.bootstrap import install_current  # noqa: E402


def _explain(error: BaseException) -> None:
    try:
        addon = xbmcaddon.Addon("plugin.video.krstream")
        text = addon.getLocalizedString(30083) or "krstream could not install itself."
        xbmcgui.Dialog().ok(
            addon.getAddonInfo("name"),
            f"{text}\n\n{type(error).__name__}: {error}",
        )
    except Exception:  # noqa: BLE001 - there is nothing left to report with
        pass
    xbmc.log(f"[krstream installer] installation failed: {error!r}", xbmc.LOGERROR)


try:
    install_current()
    if not os.path.isfile(PLUGIN):
        raise RuntimeError("the bundled add-on was not written")
except Exception as error:  # noqa: BLE001 - the bootstrap is the last thing able to speak
    _explain(error)
    sys.exit(1)

from krstream.plugin import main  # noqa: E402 - the payload has just been written to disk

if __name__ == "__main__":
    main()
