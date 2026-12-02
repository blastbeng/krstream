"""The installer's service: install the release when Kodi starts, then run the real service.

Kodi starts a newly installed add-on's service at login, so a fresh install becomes the full add-on
without the user opening it first. After the files are written, the full add-on's service is
imported from disk and takes over; on the next start it is the one Kodi runs directly.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

import xbmc  # noqa: E402
from krstream.bootstrap import install_current  # noqa: E402


def main() -> None:
    try:
        outcome = install_current()
        if not outcome.installed:
            xbmc.log(
                f"[krstream installer] the release was not installed ({outcome.reason})",
                xbmc.LOGWARNING,
            )
    except Exception as error:  # noqa: BLE001 - a service must not crash-loop on a bad network
        xbmc.log(f"[krstream installer] installation failed: {error!r}", xbmc.LOGWARNING)

    from krstream.service import main as run_service  # the release is on disk now

    run_service()


if __name__ == "__main__":
    main()
