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
