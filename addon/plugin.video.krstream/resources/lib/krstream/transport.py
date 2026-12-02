"""The add-on's one HTTP transport: the Python standard library, and nothing else.

A Kodi add-on is installed from a zip onto a box that may carry no extra module at all, so the
client speaks HTTP through ``urllib`` — no ``script.module.requests``, no compiled dependency, on
LibreELEC and Android alike.

Proxies named in the environment are deliberately ignored for everything this module fetches. The
only thing in this process that may borrow a stream's route is the player itself (see
``kodiproxy``): the catalogue, the resolve calls and the self-update check always go direct.
"""

from __future__ import annotations

import json as jsonlib
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

JSON = "application/json"


class TransportError(RuntimeError):
    """No answer at all: a refusal with a status code is an answer and is returned as one."""


class Response:
    """The little of an HTTP answer the client needs, and nothing more."""

    def __init__(
        self, status_code: int, body: bytes, headers: dict[str, str] | None = None
    ) -> None:
        self.status_code = status_code
        self.content = body
        self.headers = dict(headers or {})

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", "replace")

    def json(self) -> Any:
        return jsonlib.loads(self.content.decode("utf-8"))


def _opener() -> urllib.request.OpenerDirector:
    # An empty ProxyHandler is what disables the environment's proxies: the borrowed stream route
    # must never become the route the add-on browses or updates through.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Session:
    """``request()`` and ``get()``, with the signature the client was already written against."""

    def __init__(self) -> None:
        self._opener = _opener()

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        headers: dict[str, str] | None = None,
        timeout: int | float = 15,
    ) -> Response:
        if params:
            joiner = "&" if urllib.parse.urlsplit(url).query else "?"
            url = f"{url}{joiner}{urllib.parse.urlencode(params)}"
        body = None
        outgoing = dict(headers or {})
        if json is not None:
            body = jsonlib.dumps(json).encode("utf-8")
            outgoing.setdefault("Content-Type", JSON)
        request = urllib.request.Request(url, data=body, headers=outgoing, method=method.upper())
        try:
            with self._opener.open(request, timeout=timeout) as answer:
                return Response(answer.status, answer.read(), dict(answer.headers.items()))
        except urllib.error.HTTPError as error:
            body = b""
            try:
                body = error.read()
            except Exception:  # noqa: BLE001 - a refused body is not worth failing over
                body = b""
            return Response(error.code, body, dict(error.headers.items()) if error.headers else {})
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise TransportError(str(error)) from error

    def get(self, url: str, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)
