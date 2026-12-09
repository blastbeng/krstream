"""krstream backend: pluggable source adapters over one SQLite file.

The package is deliberately dependency-free where it can be: parsing runs on the standard
library's ``html.parser`` so the same code works in CI, in the container and in tests.
"""

__version__ = "0.36.19"
