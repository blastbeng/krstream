from __future__ import annotations

import ssl
import sys
import urllib.error
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream import probe  # noqa: E402

URL = "https://e8.source.invalid/A/20261201/x.m3u8"


class _Answer:
    def __init__(self, status: int, body: bytes = b"#EXTM3U\n"):
        self.status = status
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        return False


def _probe(monkeypatch, method, *, answer=None, error=None):
    seen = {}

    class Opener:
        def open(self, request, timeout=None):
            seen["request"] = request
            seen["timeout"] = timeout
            if error is not None:
                raise error
            return answer

    def build(*handlers):
        seen["handlers"] = handlers
        return Opener()

    monkeypatch.setattr(probe.urllib.request, "build_opener", build)
    return probe.answers(method), seen


def _method(**extra):
    return {"url": URL, "headers": {}, "proxy": None, "tls": None, **extra}


def test_a_route_that_returns_bytes_answers(monkeypatch):
    answered, seen = _probe(monkeypatch, _method(), answer=_Answer(206))
    assert answered is True
    assert seen["request"].get_header("Range") == probe.RANGE
    assert seen["request"].get_header("User-agent") == probe.USER_AGENT


def test_the_headers_the_service_carries_travel_with_the_question(monkeypatch):
    method = _method(headers={"Referer": "https://source.invalid/view/PLAY.php"})
    _answered, seen = _probe(monkeypatch, method, answer=_Answer(200))
    assert seen["request"].get_header("Referer") == "https://source.invalid/view/PLAY.php"


def test_a_refused_route_does_not_answer(monkeypatch):
    answered, _ = _probe(monkeypatch, _method(), answer=_Answer(403))
    assert answered is False


def test_an_unreachable_host_does_not_answer(monkeypatch):
    error = urllib.error.URLError(ConnectionRefusedError(111, "refused"))
    answered, _ = _probe(monkeypatch, _method(), error=error)
    assert answered is False


def test_a_slow_answer_is_handed_over_anyway(monkeypatch):
    """A timeout is not a refusal: the route may be slow and still play, and the player decides.

    Skipping it was the bug: a relay proving a fresh route takes longer than a plain host, so a
    click that treated slowness as death never handed over the route that would have played.
    """
    answered, _ = _probe(monkeypatch, _method(), error=urllib.error.URLError(TimeoutError()))
    assert answered is True


def test_a_relay_route_gets_the_longer_window(monkeypatch):
    """The relay spends its own budget before the first byte; a plain host does not."""
    _answered, seen = _probe(monkeypatch, _method(kind="relay-proxy"), answer=_Answer(200))
    assert seen["timeout"] == probe.RELAY_TIMEOUT
    _answered, seen = _probe(monkeypatch, _method(kind="direct"), answer=_Answer(200))
    assert seen["timeout"] == probe.TIMEOUT


def test_an_html_error_page_is_not_a_stream(monkeypatch):
    """A 200 that is really the host's error page must not reach the player as if it were media."""
    page = _Answer(200, b"<!DOCTYPE html><html><body>forbidden</body></html>")
    answered, _ = _probe(monkeypatch, _method(), answer=page)
    assert answered is False


def test_a_manifest_is_still_an_answer(monkeypatch):
    answered, _ = _probe(
        monkeypatch, _method(), answer=_Answer(200, b"#EXTM3U\n#EXT-X-VERSION:3\n")
    )
    assert answered is True


def test_a_named_route_is_asked_through_the_proxy_it_names(monkeypatch):
    method = _method(proxy={"host": "203.0.113.7", "port": 8080, "type": "http"})
    _answered, seen = _probe(monkeypatch, method, answer=_Answer(200))
    proxies = [handler.proxies for handler in seen["handlers"] if hasattr(handler, "proxies")]
    assert {"http": "http://203.0.113.7:8080", "https": "http://203.0.113.7:8080"} in proxies


def test_a_direct_route_is_asked_without_any_proxy(monkeypatch):
    _answered, seen = _probe(monkeypatch, _method(), answer=_Answer(200))
    proxies = [handler.proxies for handler in seen["handlers"] if hasattr(handler, "proxies")]
    assert proxies == [{}]


def test_a_relaxed_certificate_is_skipped_for_that_address(monkeypatch):
    method = _method(tls={"verify": False})
    _answered, seen = _probe(monkeypatch, method, answer=_Answer(200))
    handlers = [h for h in seen["handlers"] if isinstance(h, probe.urllib.request.HTTPSHandler)]
    assert handlers, "the relaxed host needs its own TLS handler"
    assert handlers[0]._context.verify_mode == ssl.CERT_NONE


def test_a_plain_host_keeps_the_certificate_check(monkeypatch):
    _answered, seen = _probe(monkeypatch, _method(), answer=_Answer(200))
    assert not [h for h in seen["handlers"] if isinstance(h, probe.urllib.request.HTTPSHandler)]


def test_an_empty_body_is_not_an_answer(monkeypatch):
    answered, _ = _probe(monkeypatch, _method(), answer=_Answer(200, b""))
    assert answered is False
