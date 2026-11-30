"""Adapter registry.

Adding a source means adding one module here. The poll loop and the API look adapters up by name
and never import a concrete class themselves.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from krstream.adapters.base import (
    AdapterError,
    AdapterHealth,
    AdapterUnsupported,
    Fetcher,
    SourceAdapter,
    SourceGone,
)
from krstream.adapters.primary import PrimaryAdapter
from krstream.adapters.secondary import SecondaryAdapter
from krstream.adapters.viki import VikiAdapter

ADAPTERS: dict[str, type[SourceAdapter]] = {
    PrimaryAdapter.name: PrimaryAdapter,
    SecondaryAdapter.name: SecondaryAdapter,
    VikiAdapter.name: VikiAdapter,
}

__all__ = [
    "ADAPTERS",
    "AdapterError",
    "AdapterHealth",
    "AdapterUnsupported",
    "Fetcher",
    "SourceAdapter",
    "SourceGone",
    "build_adapters",
]


def build_adapters(
    base_urls: Mapping[str, str],
    fetch: Fetcher | None = None,
    enabled: Iterable[str] | None = None,
) -> dict[str, SourceAdapter]:
    """Instantiate the configured adapters.

    ``enabled`` is the operator's list; an adapter without a base URL is skipped rather than
    instantiated with an empty address, so a half-filled environment file fails loudly in
    ``/v1/health`` instead of producing requests to nowhere.
    """
    wanted = set(enabled) if enabled is not None else set(ADAPTERS)
    built: dict[str, SourceAdapter] = {}
    for name in wanted:
        factory = ADAPTERS.get(name)
        if factory is None:
            raise AdapterError(f"unknown adapter {name!r}")
        base_url = base_urls.get(name)
        if not base_url:
            raise AdapterError(f"adapter {name!r} is enabled but has no base URL")
        built[name] = factory(base_url, fetch)
    return built
