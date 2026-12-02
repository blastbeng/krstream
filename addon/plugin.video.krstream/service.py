"""Entry point Kodi runs for the add-on's service: the half of a click that outlives the script."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "lib"))

from krstream.service import main  # noqa: E402

if __name__ == "__main__":
    main()
