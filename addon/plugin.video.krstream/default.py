"""Entry point Kodi calls for every plugin invocation."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

RELEASES = "https://blastbeng.github.io/krstream/repo/"
FALLBACK = "This build cannot start on this Kodi. Install krstream-installer.zip from " + RELEASES


def _explain(error: BaseException) -> None:
    """Say on screen why this build cannot start, then leave.

    Kodi shows nothing when an add-on fails while importing, and a build that cannot import cannot
    run its own updater either: without a message the user has a traceback in the log and no way to
    learn that a fresh install is the cure.
    """
    import traceback

    try:
        import xbmc
        import xbmcaddon
        import xbmcgui

        xbmc.log(f"[krstream] startup failed: {type(error).__name__}: {error}", xbmc.LOGERROR)
        xbmc.log(traceback.format_exc(), xbmc.LOGERROR)
        addon = xbmcaddon.Addon()
        text = addon.getLocalizedString(30054) or FALLBACK
        xbmcgui.Dialog().ok(
            addon.getAddonInfo("name"), f"{text}\n\n{type(error).__name__}: {error}"
        )
    except Exception:  # noqa: BLE001 - there is nothing left to report with
        pass
    finally:
        sys.exit(1)


try:
    from krstream.plugin import main  # noqa: E402 - path set above, Kodi has no package install
except Exception as error:  # noqa: BLE001 - the entry point is the last place able to speak
    _explain(error)
else:
    if __name__ == "__main__":
        main()
