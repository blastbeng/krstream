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
# A plain host answers or refuses quickly; a relay may spend its own budget proving a route before
# the first byte, so it gets a longer window than the player's own open of the same address.
TIMEOUT = 6.0
RELAY_TIMEOUT = 12.0
RELAY_KINDS = frozenset({"relay", "relay-proxy", "relay-vpn", "relay-vpn-proxy", "relay-alt"})
USER_AGENT = "krstream"


def timeout_for(method: dict) -> float:
    """How long this way to play may take before the answer is "not known", per its kind."""
    kind = method.get("kind")
    if isinstance(kind, str) and kind in RELAY_KINDS:
        return RELAY_TIMEOUT
    if isinstance(method.get("relay_token"), str) and method.get("relay_token"):
        return RELAY_TIMEOUT
    return TIMEOUT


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


def _is_error_page(status: int, content_type: str, body: bytes) -> bool:
    """Whether the answer is a page about the failure rather than the stream itself.

    A media host behind a block or a dead proxy often answers 200 with its own HTML error page.
    Handing that to Kodi produces the "unable to play" dialog the probe exists to prevent, so the
    first bytes are checked: a manifest (``#EXTM3U`` / ``<MPD``) and media bytes pass, a text page
    does not.
    """
    if status < 200 or status >= 400 or not body:
        return True
    kind = (content_type or "").lower()
    if "text/html" in kind:
        return True
    head = body.lstrip()[:512].lower()
    if head.startswith(b"<"):
        return not (head.startswith(b"<?xml") or b"<mpd" in head)
    return head.startswith((b"{", b"["))  # a JSON error object is not a manifest or a segment


def answers(method: dict, *, timeout: float | None = None) -> bool:
    """Whether this way to play returns playable bytes; ``True`` when it cannot be judged.

    Only a refusal is a verdict: a refused status, a refused connection or a page about the
    failure. A timeout means the answer did not arrive in time, and handing the route over is the
    only way left to learn whether it plays — treating a slow relay as dead is what made a click
    give up on the route that would have carried the stream.
    """
    url = method.get("url") if isinstance(method.get("url"), str) else ""
    if not url:
        return False
    if timeout is None:
        timeout = timeout_for(method)
    headers = {"Range": RANGE, "User-Agent": USER_AGENT}
    handed = method.get("headers") if isinstance(method.get("headers"), dict) else {}
    for name, value in handed.items():
        if isinstance(name, str) and isinstance(value, str):
            headers[name] = value
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with _opener(method).open(request, timeout=timeout) as answer:
            body = answer.read(4096)
            headers = getattr(answer, "headers", None)
            content_type = ""
            if headers is not None:
                getter = getattr(headers, "get", None)
                if getter is not None:
                    content_type = getter("content-type", "") or getter("Content-Type", "") or ""
            return not _is_error_page(int(getattr(answer, "status", 200)), content_type, body)
    except urllib.error.HTTPError:
        # Any refused status is a refusal: the player would show its dialog for it.
        return False
    except TimeoutError:
        # The route is slower than this probe, not dead: the player gets the same address and the
        # service replaces it only if it really does not play.
        return True
    except urllib.error.URLError as error:
        reason = getattr(error, "reason", None)
        # A timeout wrapped in URLError says the same: the answer did not arrive in time. A refused
        # connection is a refusal, and so is a name that does not resolve.
        return isinstance(reason, TimeoutError) or "timed out" in str(reason).lower()
    except Exception:  # noqa: BLE001 - an unexpected failure is not a verdict
        return True
