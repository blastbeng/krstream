"""kiwidisk: the interface plus a stub, nothing more.

The service behind this name sells its Android TV tier as a paid monthly subscription; its free tier
covers content the viewer already downloaded. That is not the lane this project automates, so the
module exists to complete the adapter interface and to read credential names from the environment —
it is not sold as working, and it will not be, without an account the operator owns.

What the stub does and does not do, stated once so no test has to guess:

- it boots **disabled** (``enabled = False``): the poll loop schedules nothing for it;
- it speaks to no network: an injected fetch is stored and never called;
- the only thing it reads is the two environment variables named in ``krstream.config`` — the
  credential names are configuration knowledge and stay there, this module never repeats them;
- every capability the API can ask for raises ``AdapterUnsupported`` with the same plain reason,
  because an honest refusal beats an empty list that looks like a result;
- the single method that answers is the credential reader, and it answers about credentials without
  ever returning one.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import datetime

from krstream.adapters.base import (
    AdapterError,
    AdapterUnsupported,
    Fetcher,
    SourceAdapter,
)
from krstream.config import CREDENTIAL_ENV_VARS
from krstream.models import Category, ContentItem, ResolvedStream

SOURCE = "kiwidisk"

# What a caller hears whenever it asks this lane to do something. Kept in one place so every refusal
# in the module says the same thing.
NOT_IMPLEMENTED = f"{SOURCE} is a parked lane: interface plus disabled stub, paid tier"

# The variable names this lane reads, taken from the one module that knows variable names.
CREDENTIAL_VARS = CREDENTIAL_ENV_VARS[SOURCE]
USERNAME_VAR, PASSWORD_VAR = CREDENTIAL_VARS


class KiwidiskAdapter(SourceAdapter):
    """The lane, present in the registry and disabled on purpose."""

    name = SOURCE
    display_name = "kiwidisk"
    origin = "api"
    enabled = False
    # A paid platform with one address of its own. The stub never sends anything to it: this is
    # where a future implementation would talk, and it is not a rotating front.
    platform_url = "https://kiwidisk.com"

    def __init__(
        self,
        base_url: str,
        fetch: Fetcher | None = None,
        credentials: Mapping[str, str] | None = None,
        *,
        probe=None,
    ) -> None:
        super().__init__(base_url, fetch, probe=probe)
        # Read once, at build time, from the variables the config names. Nothing is ever sent
        # anywhere by this class, so reading them costs nothing and proves the wiring works.
        self._credentials = (
            dict(credentials) if credentials is not None else _read_env_credentials()
        )

    # -- credentials: the one thing this stub does --------------------------

    def read_credentials(self) -> dict[str, object]:
        """Report what the environment holds, naming the variables, never their values.

        The username is the operator's own account name and is returned so a status line can confirm
        it read the right one; the password is reported as present or absent only, and no log line
        prints either value.
        """
        return {
            "username": self._credentials.get(USERNAME_VAR, ""),
            "password_set": bool(self._credentials.get(PASSWORD_VAR, "")),
            "env_vars": list(CREDENTIAL_VARS),
            "paid_tier": True,
            "enabled": self.enabled,
        }

    def require_credentials(self, env: Mapping[str, str] | None = None) -> dict[str, str]:
        """The credentials the lane would need, or a loud error naming the variables.

        An empty value is not an error elsewhere in the config, and it is not one here either while
        the lane is disabled. It becomes one the moment a caller asks to use the lane.
        """
        values = dict(self._credentials) if env is None else dict(env)
        missing = [key for key in CREDENTIAL_VARS if not values.get(key, "").strip()]
        if missing:
            raise AdapterError(
                f"{SOURCE} is a paid tier: {', '.join(missing)} is empty on this machine "
                "(credentials live outside the repository, mode 600)"
            )
        return {key: values[key].strip() for key in CREDENTIAL_VARS}

    # -- the interface, refused honestly ------------------------------------

    def lanes(self) -> Sequence[Category]:
        """No lanes. The poll loop stops here and asks for nothing else."""
        return ()

    def listing_path(self, category: Category) -> str:
        raise AdapterUnsupported(NOT_IMPLEMENTED)

    def parse_listing(
        self,
        html: str,
        category: str,
        *,
        now: datetime | None = None,
    ) -> list[ContentItem]:
        raise AdapterUnsupported(NOT_IMPLEMENTED)

    def parse_play_page(self, html: str, item: ContentItem | None = None) -> ResolvedStream:
        raise AdapterUnsupported(NOT_IMPLEMENTED)

    def play_path(self, item: ContentItem) -> str:
        raise AdapterUnsupported(NOT_IMPLEMENTED)

    def resolve(self, item: ContentItem) -> ResolvedStream:
        raise AdapterUnsupported(NOT_IMPLEMENTED)

    def search(self, query: str) -> list[ContentItem]:
        raise AdapterUnsupported(NOT_IMPLEMENTED)


def _read_env_credentials() -> dict[str, str]:
    """Read the two variables named by the config. An empty value stays empty."""
    return {key: os.environ.get(key, "").strip() for key in CREDENTIAL_VARS}
