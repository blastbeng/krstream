"""The media lane's transport, and the vocabulary its failures are reported in.

Two callers share it: the *probe* fetch the route ladder in :mod:`krstream.proxyrouter` performs — a
small, budgeted request that proves a route carries our content — and the relay's upstream fetch in
:mod:`krstream.relay`, which streams the bytes to a client that asked for that method. The transport
only reads; nothing is written to disk, and a body is abandoned when its caller stops reading.

This module is not mounted on the API by itself: the relay is the one surface that serves a body,
and it owns the capability token, the manifest rewriting and the caps.
"""

from __future__ import annotations

import io
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

# A probe reads a playlist or the first bytes of a segment; a whole video is never held here.
MAX_BUFFERED_BYTES = 1024 * 1024


class MediaProxyError(RuntimeError):
    """The media fetch failed: no cache, no stored page, no silent fallback."""


@dataclass(frozen=True, slots=True)
class MediaResponse:
    """A probe answer: status, headers and an open, readable body."""

    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: io.BufferedIOBase | None = None

    def read(self, limit: int = MAX_BUFFERED_BYTES) -> bytes:
        if self.body is None:
            return b""
        return self.body.read(limit)

    def close(self) -> None:
        if self.body is not None:
            self.body.close()


# url, headers, timeout -> a media response. Injected in tests; the default talks to the network.
RawTransport = Callable[[str, dict[str, str], int], MediaResponse]


# What the TLS layer says when the certificate, not the route, is the obstacle: expired, self-signed,
# issued for another name, or signed by a chain this box does not trust.
TLS_VERIFICATION_MARKERS = (
    "certificate_verify_failed",
    "certificate verify failed",
    "certificate has expired",
    "self-signed certificate",
    "self signed certificate",
    "hostname mismatch",
    "doesn't match",
    "unable to get local issuer certificate",
    "unable to get issuer certificate",
    "unknown ca",
)


def is_tls_verification_error(message: str) -> bool:
    """Whether a transport failure is the origin's certificate and nothing else.

    Such a failure says nothing about the route: a proxy that carried the request and handed back a
    rejected certificate worked exactly as intended. The router uses this to stop counting a broken
    certificate against a proxy, and to decide whether relaxing verification could help.
    """
    lowered = message.lower()
    return any(marker in lowered for marker in TLS_VERIFICATION_MARKERS)


def _default_transport(proxy_url: str | None, verify_tls: bool = True) -> RawTransport:
    """The transport production uses: straight out, or through the operator's proxy.

    ``verify_tls=False`` speaks to a host whose certificate cannot be validated (typically an expired
    one): the address was minted by this service from the source's own page, carries public video and
    no credential, so an operator may accept the media lane without a valid chain — the router does
    it on its own only when verification is what blocked the stream, and only as a second pass.
    """
    handlers: list[object] = [
        ProxyHandler({} if not proxy_url else {"http": proxy_url, "https": proxy_url})
    ]
    if not verify_tls:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        handlers.append(HTTPSHandler(context=context))
    opener = build_opener(*handlers)

    def transport(url: str, headers: dict[str, str], timeout: int) -> MediaResponse:
        try:
            response = opener.open(Request(url, headers=headers), timeout=timeout)
        except HTTPError as error:
            # A refusal is an answer, not a transport failure: urllib raises on 4xx/5xx, but 403 and
            # 451 are how a media edge says this network is not welcome, and the ladder learns from
            # that only if the status reaches it. The body is left readable, like any other answer.
            return MediaResponse(error.status, dict(error.headers), error)
        except OSError as error:  # urllib.error.URLError and every socket error live under OSError
            reason = getattr(error, "reason", None) or error
            raise MediaProxyError(f"media fetch failed: {reason}") from error
        return MediaResponse(response.status, dict(response.headers), response)

    return transport
