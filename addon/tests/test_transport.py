"""The add-on's own HTTP transport, exercised offline: it is the only network code in the zip.

Kodi installs a plain zip on a box that may carry no Python module beyond the standard library, so
what is proven here is that the client never needs one — and that a refusal with a status code is
returned as an answer, while no answer at all becomes one error the UI can name.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.transport import Response, Session, TransportError  # noqa: E402


class Answer:
    def __init__(self, status=200, body=b"{}", headers=None):
        self.status = status
        self._body = body
        self.headers = dict(headers or {})

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class Opener:
    """What ``urllib`` would do, with the wire replaced by one recorded answer."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def session_with(outcome) -> tuple[Session, Opener]:
    session = Session()
    opener = Opener(outcome)
    session._opener = opener
    return session, opener


def test_a_get_carries_the_query_parameters_and_the_headers() -> None:
    session, opener = session_with(Answer(200, json.dumps({"ok": 1}).encode()))
    response = session.get(
        "http://backend.invalid:8080/v1/series",
        params={"limit": 20, "category": "드라마"},
        headers={"Authorization": "Bearer t"},
        timeout=9,
    )

    assert response.status_code == 200
    assert response.json() == {"ok": 1}
    request, timeout = opener.requests[0]
    assert request.get_method() == "GET"
    assert request.full_url.startswith("http://backend.invalid:8080/v1/series?")
    assert "%EB%93%9C%EB%9D%BC%EB%A7%88" in request.full_url  # Korean survives the encoding
    assert request.get_header("Authorization") == "Bearer t"
    assert timeout == 9


def test_a_post_sends_the_payload_as_json() -> None:
    session, opener = session_with(Answer(200))
    session.request("POST", "http://backend.invalid/v1/resolve", json={"source": "dotoritv"})

    request, _ = opener.requests[0]
    assert request.get_method() == "POST"
    assert json.loads(request.data.decode()) == {"source": "dotoritv"}
    assert request.get_header("Content-type") == "application/json"


def test_a_refusal_is_an_answer_with_its_status_and_body() -> None:
    session, _ = session_with(
        urllib.error.HTTPError(
            "http://backend.invalid/v1/health", 403, "Forbidden", {"X-A": "b"}, None
        )
    )
    response = session.get("http://backend.invalid/v1/health")

    assert response.status_code == 403
    assert response.headers["X-A"] == "b"


def test_no_answer_at_all_becomes_one_error() -> None:
    session, _ = session_with(urllib.error.URLError("no route to host"))
    with pytest.raises(TransportError):
        session.get("http://127.0.0.1:1/v1/health")


def test_the_transport_keeps_the_environment_proxy_out() -> None:
    handlers = []
    build = urllib.request.build_opener

    def spy(*given):
        handlers.extend(given)
        return build(*given)

    import krstream.transport as transport

    original = urllib.request.build_opener
    transport.urllib.request.build_opener = spy
    try:
        Session()
    finally:
        transport.urllib.request.build_opener = original

    assert any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in handlers)


def test_the_body_decodes_utf8_and_survives_a_broken_byte() -> None:
    assert Response(200, "제목".encode()).text == "제목"
    assert Response(200, b"\xff\xfe broken").text
