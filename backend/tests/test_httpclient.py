from __future__ import annotations

import pytest

from krstream.httpclient import (
    CircuitOpen,
    FetchError,
    HttpClient,
    TransportResponse,
    make_fetcher,
    redact,
)

URL = "https://source.invalid/cat/drama"


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class Transport:
    """Scripted transport: records every request and answers from a queue."""

    def __init__(self, *responses: TransportResponse | Exception) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, str]] = []

    def __call__(self, url: str, headers: dict[str, str], timeout: int) -> TransportResponse:
        self.calls.append(headers)
        answer = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_client(transport: Transport, clock: FakeClock, **kwargs) -> HttpClient:
    return HttpClient(
        user_agent="krstream/test",
        transport=transport,
        clock=clock,
        sleep=lambda seconds: None,
        **kwargs,
    )


def page(body: str = "<html>ok</html>", **headers: str) -> TransportResponse:
    return TransportResponse(200, headers, body)


def test_a_fresh_page_is_reused_from_cache() -> None:
    clock = FakeClock()
    transport = Transport(page())
    client = make_client(transport, clock, cache_seconds=600)

    assert client.get(URL) == "<html>ok</html>"
    assert client.get(URL) == "<html>ok</html>"
    assert len(transport.calls) == 1


def test_expiry_forces_a_conditional_get_and_a_304_reuses_the_body() -> None:
    clock = FakeClock()
    transport = Transport(
        page(
            "<html>one</html>", ETag='"abc"', **{"Last-Modified": "Sat, 29 Nov 2026 10:00:00 GMT"}
        ),
        TransportResponse(304),
    )
    client = make_client(transport, clock, cache_seconds=60)

    client.get(URL)
    clock.advance(61)
    assert client.get(URL) == "<html>one</html>"
    assert transport.calls[1]["If-None-Match"] == '"abc"'
    assert transport.calls[1]["If-Modified-Since"].startswith("Sat, 29 Nov 2026")
    assert len(transport.calls) == 2


def test_server_error_is_retried_once_then_succeeds() -> None:
    clock = FakeClock()
    transport = Transport(TransportResponse(503), page("<html>late</html>"))
    client = make_client(transport, clock, max_retries=1)

    assert client.get(URL) == "<html>late</html>"
    assert len(transport.calls) == 2


def test_a_rate_limit_is_not_retried_in_the_same_call() -> None:
    """Asking again after "slow down" only re-arms the refusal: one request, then the breaker."""
    clock = FakeClock()
    transport = Transport(TransportResponse(429), page())
    client = make_client(transport, clock, max_retries=2)

    with pytest.raises(FetchError, match="HTTP 429"):
        client.get(URL)
    assert len(transport.calls) == 1


def test_client_error_is_not_retried() -> None:
    clock = FakeClock()
    transport = Transport(TransportResponse(404), page())
    client = make_client(transport, clock, max_retries=2)

    with pytest.raises(FetchError, match="HTTP 404"):
        client.get(URL)
    assert len(transport.calls) == 1


def test_breaker_opens_after_repeated_failures_and_recovers_after_the_cooldown() -> None:
    clock = FakeClock()
    answers = [500, 500, 200]
    calls: list[dict[str, str]] = []

    def transport(url: str, headers: dict[str, str], timeout: int) -> TransportResponse:
        calls.append(headers)
        status = answers.pop(0)
        return page("<html>back</html>") if status == 200 else TransportResponse(status)

    client = make_client(
        transport,
        clock,
        max_retries=0,
        breaker_failures=2,
        breaker_reset_seconds=60,
    )

    with pytest.raises(FetchError):
        client.get(URL)
    with pytest.raises(FetchError):
        client.get(URL)
    assert client.breaker_snapshot()[0]["state"] == "open"
    assert len(calls) == 2

    with pytest.raises(CircuitOpen):
        client.get(URL)
    assert len(calls) == 2

    clock.advance(61)
    assert client.get(URL) == "<html>back</html>"
    assert client.breaker_snapshot()[0]["state"] == "closed"


def test_one_host_failing_does_not_block_another() -> None:
    clock = FakeClock()
    transport = Transport(TransportResponse(500), page("<html>fine</html>"))
    client = make_client(transport, clock, max_retries=0, breaker_failures=1)

    with pytest.raises(FetchError):
        client.get(URL)
    assert client.get("https://other.invalid/cat/drama") == "<html>fine</html>"
    states = {entry["host"]: entry["state"] for entry in client.breaker_snapshot()}
    assert states == {"source.invalid": "open", "other.invalid": "closed"}


def test_the_user_agent_is_honest_and_never_empty() -> None:
    clock = FakeClock()
    transport = Transport(page())
    client = make_client(transport, clock)

    client.get(URL)
    assert transport.calls[0]["User-Agent"] == "krstream/test"
    assert "Accept" in transport.calls[0]


def test_redact_hides_urls() -> None:
    assert redact("GET https://source.invalid/x failed") == "GET <url> failed"
    assert redact(None) is None


def test_the_landing_address_is_reported_and_kept_with_the_cached_page() -> None:
    """A redirect's target is the answer's address: the caller learns where it really went."""
    clock = FakeClock()
    transport = Transport(
        TransportResponse(200, {}, "<html>the new front</html>", "https://new.invalid/grid")
    )
    client = make_client(transport, clock)

    assert client.get_with_url(URL) == ("<html>the new front</html>", "https://new.invalid/grid")
    clock.advance(10)
    assert client.get_with_url(URL) == ("<html>the new front</html>", "https://new.invalid/grid")
    assert len(transport.calls) == 1


def test_an_answer_with_no_redirect_reports_the_address_that_was_asked() -> None:
    clock = FakeClock()
    client = make_client(Transport(page()), clock)

    assert client.get_with_url(URL) == ("<html>ok</html>", URL)


def test_a_request_with_extra_headers_is_never_served_from_cache() -> None:
    clock = FakeClock()
    transport = Transport(page("<html>one</html>"), page("<html>two</html>"))
    client = make_client(transport, clock, cache_seconds=600)

    assert client.get(URL) == "<html>one</html>"
    assert client.get(URL, headers={"Referer": "https://source.invalid/ep"}) == "<html>two</html>"
    assert len(transport.calls) == 2
    assert transport.calls[1]["Referer"] == "https://source.invalid/ep"


def test_fresh_and_headers_bypass_the_cache_through_the_adapter_fetcher() -> None:
    clock = FakeClock()
    seen: list[tuple[str, dict[str, str]]] = []
    bodies = ["<html>cached</html>", "<html>fresh</html>", "<html>refered</html>"]

    def transport(url: str, headers: dict[str, str], timeout: int) -> TransportResponse:
        seen.append((url, dict(headers)))
        return page(bodies.pop(0))

    client = HttpClient(
        user_agent="krstream/test",
        transport=transport,
        clock=clock,
        sleep=lambda seconds: None,
        cache_seconds=600,
    )
    fetch = make_fetcher(client)

    assert fetch(URL) == "<html>cached</html>"
    assert fetch(URL, fresh=True) == "<html>fresh</html>"
    assert fetch(URL, headers={"Referer": "https://source.invalid/ep"}) == "<html>refered</html>"
    assert len(seen) == 3
    assert seen[2][1]["Referer"] == "https://source.invalid/ep"
