from __future__ import annotations

import socket
import subprocess
from pathlib import Path

import pytest

from krstream import vpn
from krstream.vpn import (
    VpnEgress,
    marked_create_connection,
    parse_wireguard,
)

PROFILE = """[Interface]
PrivateKey = <redacted-key>
Address = 203.0.113.2/32
MTU = 1420
DNS = 198.51.100.1

[Peer]
PublicKey = a-public-key
AllowedIPs = 0.0.0.0/0
Endpoint = vpn.example.org:51820
PersistentKeepalive = 25
"""


class Recorder:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.commands: list[list[str]] = []
        self.fail = fail or set()

    def __call__(self, command: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
        self.commands.append(command)
        code = 1 if command[1] in self.fail else 0
        return subprocess.CompletedProcess(command, code, "", "")


def write_profile(directory: Path, *, name: str = "home.conf", mode: int = 0o600) -> Path:
    path = directory / name
    path.write_text(PROFILE, encoding="utf-8")
    path.chmod(mode)
    return path


def engine(directory: Path | None, runner: Recorder, **kwargs) -> VpnEgress:
    return VpnEgress(directory, runner=runner, **kwargs)


# -- the profile -----------------------------------------------------------


def test_a_profile_is_split_into_interface_and_peers() -> None:
    interface, peers = parse_wireguard(PROFILE)
    assert interface["Address"] == "203.0.113.2/32"
    assert interface["PrivateKey"] == "<redacted-key>"
    assert peers[0]["AllowedIPs"] == "0.0.0.0/0"


def test_only_the_operator_profiles_are_discovered(tmp_path: Path) -> None:
    write_profile(tmp_path)
    (tmp_path / "notes.txt").write_text("not a profile", encoding="utf-8")
    write_profile(tmp_path, name="open.ovpn")
    found = engine(tmp_path, Recorder()).profiles()
    assert [profile.kind for profile in found] == ["wireguard", "openvpn"]


def test_a_world_readable_key_is_not_used(tmp_path: Path) -> None:
    write_profile(tmp_path, mode=0o644)
    assert engine(tmp_path, Recorder()).profiles() == []


# -- the lifecycle ---------------------------------------------------------


def test_a_tunnel_gets_its_own_table_and_mark_rule(tmp_path: Path) -> None:
    write_profile(tmp_path)
    runner = Recorder()
    egress = engine(tmp_path, runner)
    assert egress.ensure() is True
    assert egress.up is True
    commands = [" ".join(command) for command in runner.commands]
    assert "ip link add dev krstream-vpn type wireguard" in commands
    assert any(command.startswith("wg setconf krstream-vpn") for command in commands)
    assert "ip address add 203.0.113.2/32 dev krstream-vpn" in commands
    assert "ip link set mtu 1420 dev krstream-vpn" in commands
    assert "ip route add default dev krstream-vpn table 51820" in commands
    assert "ip rule add fwmark 0x6b72 table 51820" in commands


def test_a_failed_start_is_reported_and_torn_down(tmp_path: Path) -> None:
    write_profile(tmp_path)
    runner = Recorder(fail={"setconf"})
    egress = engine(tmp_path, runner)
    assert egress.ensure() is False
    assert egress.stats()["state"] == "failed"
    assert egress.stats()["detail"] == "setconf failed"
    commands = [" ".join(command) for command in runner.commands]
    assert "ip link del dev krstream-vpn" in commands


def test_no_profile_is_a_degraded_rung_not_a_tunnel(tmp_path: Path) -> None:
    egress = engine(tmp_path, Recorder())
    assert egress.ensure() is False
    assert egress.stats()["state"] == "failed"
    assert egress.stats()["detail"] == "no operator profile"


def test_stopping_removes_exactly_what_was_added(tmp_path: Path) -> None:
    write_profile(tmp_path)
    runner = Recorder()
    egress = engine(tmp_path, runner)
    egress.ensure()
    runner.commands.clear()
    egress.stop()
    commands = [" ".join(command) for command in runner.commands]
    assert commands == [
        "ip rule del fwmark 0x6b72 table 51820",
        "ip route flush table 51820",
        "ip link del dev krstream-vpn",
    ]
    assert egress.up is False


def test_stats_never_name_a_profile_or_a_key(tmp_path: Path) -> None:
    write_profile(tmp_path)
    egress = engine(tmp_path, Recorder())
    egress.ensure()
    rendered = repr(egress.stats())
    assert "home" not in rendered
    assert "<redacted-key>" not in rendered
    assert "vpn.example.org" not in rendered
    assert egress.stats()["state"] == "up"


def test_the_marked_transport_refuses_instead_of_leaking(tmp_path: Path) -> None:
    egress = engine(tmp_path, Recorder())
    with pytest.raises(vpn.MediaProxyError):
        egress.fetch("https://media.invalid/a.m3u8", {}, "GET", None, 5)


def test_the_kill_switch_turns_a_dropped_tunnel_into_a_refusal() -> None:
    class Dropped:
        up = False

        def fetch(self, *_args):  # pragma: no cover - must not be reached
            raise AssertionError("a dropped tunnel must not fetch")

    from krstream.relay import RelayEngine, RelayError

    relay = RelayEngine(vpn=Dropped(), fetch_for=lambda route, verify: None)
    grant = relay.mint(
        source="stub",
        item_id="v1",
        method="relay-vpn",
        url="https://media.invalid/a.m3u8",
        headers={},
        route=None,
        verify_tls=True,
        client="c",
        vpn=True,
    )
    with pytest.raises(RelayError):
        relay.open(grant, grant.url, request_headers={})


# -- the mark --------------------------------------------------------------


def test_every_socket_carries_the_mark_before_it_connects(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[int, int]] = []

    class FakeSocket:
        def __init__(self, *_args) -> None:
            self.connected = False

        def setsockopt(self, level: int, option: int, value: int) -> None:
            assert self.connected is False
            seen.append((option, value))

        def settimeout(self, _value) -> None:  # noqa: ANN001
            pass

        def bind(self, _address) -> None:  # noqa: ANN001
            pass

        def connect(self, _address) -> None:  # noqa: ANN001
            self.connected = True

        def close(self) -> None:
            pass

    monkeypatch.setattr(vpn.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("h", 443))])
    monkeypatch.setattr(vpn.socket, "socket", FakeSocket)
    create = marked_create_connection(0x6B72)
    sock = create(("media.invalid", 443), timeout=5)
    assert isinstance(sock, FakeSocket)
    assert seen == [(socket.SO_MARK, 0x6B72)]


def test_a_profile_that_is_not_what_it_says_is_refused(tmp_path: Path) -> None:
    (tmp_path / "broken.conf").write_text(
        "[Interface]\nAddress = 203.0.113.9/32\n", encoding="utf-8"
    )
    (tmp_path / "broken.conf").chmod(0o600)
    egress = engine(tmp_path, Recorder())
    assert egress.ensure() is False
    assert egress.stats()["detail"] == "incomplete profile"


def test_the_engine_can_be_switched_off(tmp_path: Path) -> None:
    write_profile(tmp_path)
    egress = engine(tmp_path, Recorder(), enabled=False)
    assert egress.profiles() == []
    assert egress.ensure() is False
    assert egress.stats()["enabled"] is False
