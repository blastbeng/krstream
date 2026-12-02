"""The installer's service: place the bundled add-on when Kodi starts, then run the real service.

Kodi starts a newly installed add-on's service at login, so a fresh install becomes the full add-on
without the user opening it first. After the files are written — no network involved — the full
add-on's service is imported from disk and takes over; on the next start it is the one Kodi runs
directly.
"""

import os
import sys

ADDON_ROOT = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(ADDON_ROOT, "resources", "lib", "krstream", "plugin.py")

sys.path.insert(0, os.path.join(ADDON_ROOT, "resources", "lib"))

import xbmc  # noqa: E402
from krstream.bootstrap import install_current  # noqa: E402


def main() -> None:
    try:
        outcome = install_current()
        if not outcome.installed:
            xbmc.log(
                f"[krstream installer] files left untouched ({outcome.reason})",
                xbmc.LOGINFO,
            )
    except Exception as error:  # noqa: BLE001 - a service must not crash-loop on a bad payload
        xbmc.log(f"[krstream installer] installation failed: {error!r}", xbmc.LOGWARNING)

    if not os.path.isfile(PLUGIN):
        xbmc.log("[krstream installer] no add-on payload on disk; nothing to run", xbmc.LOGERROR)
        return

    from krstream.service import main as run_service  # the payload is on disk now

    run_service()


if __name__ == "__main__":
    main()
