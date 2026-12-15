"""The name a route is reported back under must be the name the backend minted.

A failure report is matched against the labels the backend handed out. Recomputing the label from
the method's shape collapses every proxy into "relay-proxy": the backend then never sees the route
as dead, hands the same one back, and the player retries a dead open forever.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "resources" / "lib"))

from krstream.plugin import _method_label  # noqa: E402


def test_an_explicit_label_is_reported_back_untouched() -> None:
    method = {
        "kind": "relay-proxy",
        "label": "relay-proxy:pool 203.0.113.9:3128",
        "proxy": None,
        "via": "relay-proxy:pool 203.0.113.9:3128",
    }
    assert _method_label(method) == "relay-proxy:pool 203.0.113.9:3128"


def test_two_proxy_routes_are_not_the_same_name() -> None:
    first = {"kind": "relay-proxy", "label": "relay-proxy:pool 203.0.113.9:3128"}
    second = {"kind": "relay-proxy", "label": "relay-proxy:pool 198.51.100.4:8080"}
    assert _method_label(first) != _method_label(second)


def test_the_older_shape_still_gets_a_name() -> None:
    assert _method_label({"kind": "proxy", "proxy": {"host": "203.0.113.9", "port": 3128}}) == (
        "proxy:203.0.113.9:3128"
    )
    assert _method_label({"kind": "relay"}) == "relay"


def test_a_log_line_names_the_rung_and_never_the_exit() -> None:
    """The label the backend mints is also the one the log would print: only its kind may stay.

    A pool route's label carries the proxy that was tried, a tunnel route's the country and a
    fragment of the endpoint — runtime data (§13.3). Kodi's log is a file users paste into a support
    thread, so the log names the rung and nothing that could be dialled (§11).
    """
    from krstream.playback import rung_name

    assert rung_name("relay-proxy:sticky 203.0.113.9:8080") == "relay-proxy:sticky"
    assert rung_name("relay-proxy:pool 198.51.100.4:3128") == "relay-proxy:pool"
    assert rung_name("proxy:sticky 203.0.113.9:8080") == "proxy:sticky"
    assert rung_name("relay-vpn:KR:1a2b3c") == "relay-vpn:KR"
    assert rung_name("direct") == "direct"
    assert rung_name("relay") == "relay"


def test_a_label_that_is_only_an_address_keeps_no_address() -> None:
    """Nothing survives as if it were the kind: not an address, not a fragment, not a port."""
    from krstream.playback import rung_name

    for label in (
        "relay-proxy:203.0.113.9:8080",
        "proxy:203.0.113.9:3128",
        "relay-vpn:203.0.113.9",
        "relay-proxy:",
        "",
        None,
    ):
        reduced = rung_name(label)
        assert "203.0.113.9" not in reduced
        assert "8080" not in reduced and "3128" not in reduced
