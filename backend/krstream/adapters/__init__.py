"""Adapter registry.

Adding a source means adding one module here. The poll loop and the API look adapters up by name
and never import a concrete class themselves.

An adapter is built with either the address a test hands it or the resolver that finds the source's
current front on the web. Nothing in this repository names a third-party host: a source whose front
moves declares a discovery rule (``krstream.discovery``), and a platform with one canonical address
of its own carries that address on the adapter class.
"""

from __future__ import annotations

from collections.abc import Iterable

from krstream.adapters.base import (
    AdapterError,
    AdapterHealth,
    AdapterUnsupported,
    Fetcher,
    HostSource,
    SourceAdapter,
    SourceGone,
)
from krstream.adapters.dotoritv import DotoritvAdapter
from krstream.adapters.dramacool import DramacoolAdapter
from krstream.adapters.kiwidisk import KiwidiskAdapter
from krstream.adapters.nunoo import NunooAdapter
from krstream.adapters.viki import VikiAdapter

ADAPTERS: dict[str, type[SourceAdapter]] = {
    DotoritvAdapter.name: DotoritvAdapter,
    NunooAdapter.name: NunooAdapter,
    DramacoolAdapter.name: DramacoolAdapter,
    VikiAdapter.name: VikiAdapter,
    KiwidiskAdapter.name: KiwidiskAdapter,
}

__all__ = [
    "ADAPTERS",
    "AdapterError",
    "AdapterHealth",
    "AdapterUnsupported",
    "Fetcher",
    "HostSource",
    "SourceAdapter",
    "SourceGone",
    "build_adapters",
]


def build_adapters(
    enabled: Iterable[str] | None = None,
    fetch: Fetcher | None = None,
    hosts: HostSource | None = None,
    credentials=None,
    probe=None,
) -> dict[str, SourceAdapter]:
    """Instantiate the configured adapters.

    ``enabled`` is the operator's list; with no list given, the adapters that ship enabled are
    built and a parked one is built only when somebody names it. ``hosts`` is the resolver that
    finds a source's current front: an adapter that has no address of its own cannot be built
    without it, and says so instead of producing requests to nowhere.
    """
    if enabled is None:
        wanted = {name for name, factory in ADAPTERS.items() if factory.enabled}
    else:
        wanted = set(enabled)
    built: dict[str, SourceAdapter] = {}
    for name in wanted:
        factory = ADAPTERS.get(name)
        if factory is None:
            raise AdapterError(f"unknown adapter {name!r}")
        address = factory.platform_url or hosts
        if not address:
            raise AdapterError(f"adapter {name!r} has neither an address nor a discovery rule")
        extra = {}
        if probe is not None:
            # A media address a source names from a pool of edges is confirmed before it is handed
            # on; the probe is the small direct request that answers whether this edge is up.
            extra["probe"] = probe
        if credentials is not None and getattr(factory, "needs_credentials", False):
            # The lane asks for its client id at request time; nothing is built into the module.
            extra["credentials"] = credentials
        built[name] = factory(address, fetch, **extra)  # type: ignore[arg-type]
    return built
