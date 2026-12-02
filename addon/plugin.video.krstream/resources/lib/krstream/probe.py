"""Ask a route whether it answers before the player is handed a URL it will refuse.

The plugin process does not outlive ``setResolvedUrl``: from that moment Kodi owns the playback, so
a route refused there costs the user a failed playback and a dialog. One small range request asks
the same question — with the headers the resolve answer carries, through the proxy it names, and
with the certificate check the service relaxed for that host — and lets the plugin pick the next
method while it still can.

A refusal (an HTTP error status) and an unreachable host both mean "do not hand this over". A
timeout or an unexpected failure says nothing either way and is passed as playable, because a slow
answer is not evidence that the stream is broken.
"""

from __future__ import annotations

import ssl
import urllib.error
import urllib.request

RANGE = "bytes=0-2047"
TIMEOUT = 6.0
USER_AGENT = "krstream"


def _opener(method: dict) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = []
    hint = method.get("proxy") if isinstance(method.get("proxy"), dict) else None
    host = hint.get("host") if hint else None
    port = hint.get("port") if hint else None
    if isinstance(host, str) and host and isinstance(port, int) and 1 <= port <= 65535:
        address = f"http://{host}:{port}"
        handlers.append(urllib.request.ProxyHandler({"http": address, "https": address}))
    else:
        # No route was named: ask the source from here, never through the environment's proxy.
        handlers.append(urllib.request.ProxyHandler({}))
    tls = method.get("tls") if isinstance(method.get("tls"), dict) else None
    if tls is not None and tls.get("verify") is False:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers)


def answers(method: dict, *, timeout: float = TIMEOUT) -> bool:
    """Whether this way to play returns bytes; ``True`` when the answer cannot be judged."""
    url = method.get("url") if isinstance(method.get("url"), str) else ""
    if not url:
        return False
    headers = {"Range": RANGE, "User-Agent": USER_AGENT}
    handed = method.get("headers") if isinstance(method.get("headers"), dict) else {}
    for name, value in handed.items():
        if isinstance(name, str) and isinstance(value, str):
            headers[name] = value
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _opener(method).open(request, timeout=timeout) as answer:
            return 200 <= answer.status < 400 and bool(answer.read(2048))
    except urllib.error.HTTPError as error:
        return 200 <= error.code < 400
    except urllib.error.URLError as error:
        # A refused connection is a refusal; a timeout is not an answer.
        reason = getattr(error, "reason", None)
        return isinstance(reason, TimeoutError) or "timed out" in str(reason)
    except Exception:  # noqa: BLE001 - an unexpected failure is not a verdict
        return True
