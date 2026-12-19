"""Who is calling, and whether the call arrived through the public entry (§16).

The reverse proxy in front of this service is a plain TLS terminator. It can be edited, left at
defaults, or replaced without changing any guarantee here, because the two access rules that
matter are decided in this module, from the request itself:

* a forwarded request is believed only when the peer is a proxy this deployment named
  (``KRSTREAM_TRUSTED_PROXIES``); forwarded headers from anyone else are ignored, and a request
  that carries them from an untrusted peer is treated as public rather than as LAN traffic;
* a request that arrived through the named proxy arrived through the public entry, so it is public
  whatever address the chain claims — the proxy is the internet door, and a private address
  pre-filled in ``X-Forwarded-For`` can never widen the LAN rule;
* a direct caller is LAN/VPN only when the peer address it came from is private or loopback.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from fastapi import Request

FORWARDED_HEADERS = (
    "x-forwarded-for",
    "x-forwarded-proto",
    "x-forwarded-host",
    "x-forwarded-port",
    "forwarded",
)


@dataclass(frozen=True, slots=True)
class Caller:
    """The decision about one request: where it came from and what it is therefore allowed."""

    peer: str
    client: str
    proxied: bool
    forwarded: bool
    trusted: bool
    public: bool
    scheme: str
    host: str
    port: str

    @property
    def entry_point(self) -> str:
        scheme = self.scheme or "http"
        default_port = "443" if scheme == "https" else "80"
        host = self.host or self.peer
        port = self.port
        if not port and host.count(":") == 1 and host.rsplit(":", 1)[1] == default_port:
            host = host.rsplit(":", 1)[0]
        if port == default_port:
            port = ""
        if port and ":" not in host:
            host = f"{host}:{port}"
        return f"{scheme}://{host}"


def networks(values: tuple[str, ...]) -> tuple[ipaddress._BaseNetwork, ...]:
    """Parse the configured trusted proxies once; a typo must fail the boot, not a request."""
    parsed = []
    for value in values:
        text = value.strip()
        if not text:
            continue
        parsed.append(ipaddress.ip_network(text, strict=False))
    return tuple(parsed)


def _address(host: str) -> ipaddress._BaseAddress | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def is_private(host: str) -> bool:
    """A private address is the LAN/VPN. A hostname proves nothing about the network."""
    address = _address(host)
    if address is None:
        return False
    return bool(address.is_private or address.is_loopback or address.is_link_local)


def is_trusted(host: str, trusted: tuple[ipaddress._BaseNetwork, ...]) -> bool:
    address = _address(host)
    if address is None:
        return False
    return any(address in network for network in trusted)


def _first(value: str) -> str:
    return (value or "").split(",")[0].strip()


def _forwarded_addresses(request: Request) -> list[str]:
    """Every address the forwarded chain names, left to right."""
    chain = [part.strip() for part in (request.headers.get("x-forwarded-for", "") or "").split(",")]
    if any(chain):
        return [part for part in chain if part]
    addresses: list[str] = []
    for element in (request.headers.get("forwarded", "") or "").split(","):
        for part in element.split(";"):
            key, _, value = part.partition("=")
            if key.strip().lower() != "for":
                continue
            candidate = value.strip().strip('"')
            if candidate.startswith("["):
                candidate = candidate[1:].split("]", 1)[0]
            elif candidate.count(":") == 1:
                candidate = candidate.rsplit(":", 1)[0]
            if candidate:
                addresses.append(candidate)
    return addresses


def _forwarded_client(request: Request, trusted: tuple[ipaddress._BaseNetwork, ...]) -> str:
    """The client our chain names: the rightmost address no trusted proxy vouched for.

    A proxy appends the address it saw to whatever the client sent, so a chain an internet client
    can pre-fill reads "forged, real". Reading from the right is what stops a forged entry from
    widening the LAN rule (§16.2, §16.3): the address believed is the last one that is not one of
    our own proxies, and the leftmost is used only when every hop is ours.
    """
    addresses = _forwarded_addresses(request)
    if not addresses:
        return ""
    for candidate in reversed(addresses):
        if not is_trusted(candidate, trusted):
            return candidate
    return addresses[0]


def forwarded_values(request: Request) -> tuple[str, str, str]:
    """The scheme, host and port a trusted proxy reports, empty where it says nothing."""
    scheme = _first(request.headers.get("x-forwarded-proto", ""))
    host = _first(request.headers.get("x-forwarded-host", ""))
    port = _first(request.headers.get("x-forwarded-port", ""))
    if not (scheme or host or port):
        standard = request.headers.get("forwarded", "")
        for part in standard.split(";") if standard else ():
            key, _, value = part.partition("=")
            value = value.strip().strip('"')
            if not value:
                continue
            if key.strip().lower() == "proto" and not scheme:
                scheme = value
            elif key.strip().lower() == "host" and not host:
                host = value
    return scheme, host, port


def caller(request: Request, trusted: tuple[ipaddress._BaseNetwork, ...]) -> Caller:
    """Classify one request. Pure, and the only place either access rule is decided."""
    peer = request.client.host if request.client is not None else ""
    forwarded = any(request.headers.get(name) for name in FORWARDED_HEADERS)
    trusted_peer = is_trusted(peer, trusted)
    if trusted_peer:
        # A request whose peer is the proxy this deployment named arrived through the public entry:
        # the proxy is the internet door. It is therefore public regardless of who the proxy says
        # its client was — a household address pre-filled in the chain buys nothing, and an unnamed
        # origin is public too (fail closed, §16.2, §16.4). LAN and VPN clients keep their rights by
        # talking to the backend directly, which is what "a direct connection" means.
        client = _forwarded_client(request, trusted)
        proxied = True
        public = True
    else:
        client = peer
        proxied = False
        # A peer that is not an address at all (a unix socket, the in-process test client) is not
        # something the internet can connect from: it is local by construction. An internet peer is
        # always an address, so this can never widen the rule for a public caller.
        public = False if _address(peer) is None else not is_private(peer)
        if forwarded:
            # We cannot prove where an untrusted forward came from, so it does not buy LAN access.
            public = True
    scheme, host, port = forwarded_values(request) if trusted_peer else ("", "", "")
    if not host:
        raw_host = request.headers.get("host", "") or ""
        if raw_host.startswith("["):
            host, _, rest = raw_host[1:].partition("]")
            port = rest.lstrip(":") if rest else ""
        elif raw_host.count(":") == 1:
            host, port = raw_host.split(":", 1)
        else:
            host = raw_host
            port = ""
    return Caller(
        peer=peer,
        client=client,
        proxied=proxied,
        forwarded=forwarded,
        trusted=trusted_peer,
        public=public,
        scheme=scheme or request.url.scheme,
        host=host,
        port=port,
    )


__all__ = [
    "Caller",
    "caller",
    "forwarded_values",
    "is_private",
    "is_trusted",
    "networks",
]
