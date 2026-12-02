"""Kodi's first call into the installer: become the published add-on, then run it.

``krstream-installer.zip`` carries only this bootstrap and the few modules the download needs. It
installs the current release over its own directory before the first menu, then hands the same
invocation to the real plugin. When the download fails there is no plugin to run yet, so the user
gets one honest sentence and the log gets the reason.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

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
    outcome = install_current()
    if not outcome.installed:
        raise RuntimeError(f"the published release was not installed ({outcome.reason})")
except Exception as error:  # noqa: BLE001 - the bootstrap is the last thing able to speak
    _explain(error)
    sys.exit(1)

from krstream.plugin import main  # noqa: E402 - the release has just been written to disk

if __name__ == "__main__":
    main()
