"""Entry point Kodi calls for every plugin invocation."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

from krstream.plugin import main  # noqa: E402 - path set above, Kodi has no package install

if __name__ == "__main__":
    main()
