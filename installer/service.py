"""The installer's service: place the bundled add-on when Kodi starts, then step aside.

Kodi starts a newly installed add-on's service at login, so a fresh install becomes the full add-on
without the user opening it first. Installing is all this service does — no network, no prompt, no
restart. Running the add-on's own service from here as well would only duplicate the background job
Kodi starts for the add-on itself.
"""

import os
import sys

ADDON_ROOT = os.path.dirname(os.path.abspath(__file__))

sys.path.insert(0, os.path.join(ADDON_ROOT, "resources", "lib"))

import xbmc  # noqa: E402
from krstream.bootstrap import install_current  # noqa: E402


def main() -> None:
    try:
        outcome = install_current()
    except Exception as error:  # noqa: BLE001 - a service must not crash-loop on a bad payload
        xbmc.log(f"[krstream installer] installation failed: {error!r}", xbmc.LOGWARNING)
        return

    if outcome.installed:
        xbmc.log(
            f"[krstream installer] installed {outcome.version}; Kodi starts it as its own add-on",
            xbmc.LOGINFO,
        )
    else:
        xbmc.log(f"[krstream installer] nothing to do ({outcome.reason})", xbmc.LOGINFO)


if __name__ == "__main__":
    main()
