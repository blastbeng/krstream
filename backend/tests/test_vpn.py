from __future__ import annotations

import signal
import socket
import stat
import subprocess
import threading
import time
from pathlib import Path

import pytest

from krstream import vpn
from krstream.vpn import (
    TunnelProfile,
    VpnEgress,
    marked_create_connection,
    parse_wireguard,
)
from krstream.vpnsources import VpnPool, VpnProfile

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

    def __call__(
        self, command: list[str], stdin: str | None = None, *, timeout: float | None = None
    ) -> subprocess.CompletedProcess:
        self.commands.append(command)
        code = 1 if command[1] in self.fail else 0
        if command[0] == "openvpn" and code == 0 and "--log" in command:
            log = Path(command[command.index("--log") + 1])
            log.write_text("Initialization Sequence Completed\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, code, "", "")


def write_profile(directory: Path, *, name: str = "home.conf", mode: int = 0o600) -> Path:
    path = directory / name
    path.write_text(PROFILE, encoding="utf-8")
    path.chmod(mode)
    return path


def engine(directory: Path | None, runner: Recorder, **kwargs) -> VpnEgress:
    # A test profile names an address the test network does not have: reachability is the one thing
    # a unit test replaces, because it is the one thing that would otherwise need the internet.
    kwargs.setdefault("reachability", lambda text: True)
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
    assert egress.stats()["detail"] == "no profile to dial"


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


class Slow:
    """A runner that holds its first command until the test lets it go: a dial in progress."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.commands: list[list[str]] = []

    def __call__(
        self, command: list[str], stdin: str | None = None, *, timeout: float | None = None
    ) -> subprocess.CompletedProcess:
        self.commands.append(command)
        self.started.set()
        self.release.wait(10)
        return subprocess.CompletedProcess(command, 0, "", "")


def test_health_reads_its_snapshot_while_a_tunnel_is_being_dialled(tmp_path: Path) -> None:
    """A proof holds the one tunnel for minutes; a health answer must not queue behind it.

    The discovery cycle dials dead endpoints one after the other, and each dial can take until the
    start timeout. Health that waited on that work sailed past its own five-second check and made a
    working service look down (§9.2b.8).
    """
    write_profile(tmp_path)
    runner = Slow()
    egress = engine(tmp_path, runner)
    dial = threading.Thread(target=egress.ensure)
    dial.start()
    try:
        assert runner.started.wait(2)
        started = time.monotonic()
        assert egress.up is False
        assert egress.stats()["state"] == "down"
        assert time.monotonic() - started < 1.0
    finally:
        runner.release.set()
        dial.join(10)


def test_a_click_takes_an_absent_rung_instead_of_waiting_out_the_proof(tmp_path: Path) -> None:
    """The ladder asks with a window: queued behind a dial, the rung is absent, not a held click."""
    write_profile(tmp_path)
    runner = Slow()
    egress = engine(tmp_path, runner)
    dial = threading.Thread(target=egress.ensure)
    dial.start()
    try:
        assert runner.started.wait(2)
        started = time.monotonic()
        assert egress.ensure("media.invalid", budget_seconds=5, wait_seconds=0.2) is False
        assert time.monotonic() - started < 2.0
    finally:
        runner.release.set()
        dial.join(10)


class Metered:
    """A runner that costs a little time per command and records the window it was given."""

    def __init__(self, cost: float = 0.05) -> None:
        self.cost = cost
        self.calls: list[tuple[list[str], float | None]] = []

    def __call__(
        self, command: list[str], stdin: str | None = None, *, timeout: float | None = None
    ) -> subprocess.CompletedProcess:
        self.calls.append((command, timeout))
        time.sleep(min(self.cost, timeout) if timeout is not None else self.cost)
        return subprocess.CompletedProcess(command, 0, "", "")


def _is_cleanup(command: list[str]) -> bool:
    return "del" in command or "flush" in command


def test_the_click_window_reaches_every_command_of_a_dial(tmp_path: Path) -> None:
    """A five-second rung is five seconds: each start command is bounded by what is left, not 25 s.

    The budget used to be checked only between endpoints, so one start could run several commands
    at the full start timeout and a click waited minutes for an answer it should never have waited
    for (§9.2b.1, §9.2b.4). Cleanup is exempt on purpose: a teardown keeps a one-second floor so
    that what was half-built is actually removed instead of being left standing.
    """
    write_profile(tmp_path)
    runner = Metered()
    egress = engine(tmp_path, runner)
    started = time.monotonic()
    assert egress.ensure(budget_seconds=0.2) is False
    assert time.monotonic() - started < 1.5
    start_windows = [window for command, window in runner.calls if not _is_cleanup(command)]
    assert start_windows, "the window must be handed to the start commands"
    assert all(window is not None for window in start_windows)
    assert max(window for window in start_windows) <= 0.2 + 1e-6
    assert egress.stats()["detail"] == "dial budget spent"


def test_a_spent_budget_leaves_the_snapshot_as_it_was(tmp_path: Path) -> None:
    """A click that spent its window dials nothing and does not report a failure of its own."""
    write_profile(tmp_path)
    runner = Recorder()
    egress = engine(tmp_path, runner)
    assert egress.ensure(budget_seconds=0) is False
    assert runner.commands == []
    assert egress.stats()["state"] == "down"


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


# -- the pool the rung dials from ------------------------------------------

OPENVPN_TEXT = """client
dev tun
proto tcp
remote 203.0.113.9 443
resolv-retry infinite
<ca>
<redacted-key>
</ca>
"""

POOL_ADDRESS = "203.0.113.9:443"
POOL_HOST = "e8.source.invalid"


def discovered(**kwargs) -> VpnProfile:
    """One endpoint the pool read from a public catalogue: a name, a kind, a profile."""
    options = {"kind": "openvpn", "config": OPENVPN_TEXT, "source": "catalogue.example"}
    options.update(kwargs)
    return VpnProfile(address=POOL_ADDRESS, **options)


def test_the_operator_profiles_are_dialled_before_any_discovered_endpoint(tmp_path: Path) -> None:
    write_profile(tmp_path, name="home.ovpn")
    instance = VpnPool()
    instance.admit([discovered(country="US")])
    egress = engine(tmp_path, Recorder(), pool=instance)
    assert [profile.name for profile in egress.choices(POOL_HOST)] == ["home", POOL_ADDRESS]
    # The pool's ranking is the pool's own rule, and it only ever runs after the operator's file.
    assert egress.choices(POOL_HOST)[1].text == OPENVPN_TEXT


def test_a_pool_alone_still_offers_the_rung_and_an_empty_pool_changes_nothing(
    tmp_path: Path,
) -> None:
    instance = VpnPool()
    instance.admit([discovered(country="US")])
    egress = engine(tmp_path, Recorder(), pool=instance)
    assert [profile.name for profile in egress.choices(POOL_HOST)] == [POOL_ADDRESS]
    empty = engine(tmp_path, Recorder(), pool=VpnPool())
    assert empty.ensure(POOL_HOST) is False
    assert empty.stats()["detail"] == "no profile to dial"


def test_a_discovered_profile_is_written_only_for_the_length_of_a_dial(tmp_path: Path) -> None:
    runner = Recorder()
    egress = engine(tmp_path, runner)
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is True
    command = [item for item in runner.commands if item[0] == "openvpn"][0]
    written = Path(command[command.index("--config") + 1])
    assert written.read_text(encoding="utf-8") == OPENVPN_TEXT
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    assert stat.S_IMODE(written.parent.stat().st_mode) == 0o700
    egress.settle()
    # The file the dial needed is gone, and so is the directory that held it: a stopped tunnel
    # leaves no profile behind, not even a place to look for one (§9.2b.4).
    assert not written.exists()
    assert not written.parent.exists()


def test_an_endpoint_that_does_not_answer_a_socket_is_not_dialled(tmp_path: Path) -> None:
    runner = Recorder()
    egress = engine(tmp_path, runner, reachability=lambda text: False)
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is False
    # No client was started for an endpoint that is not there, and the reason is the endpoint itself.
    assert [command for command in runner.commands if command[0] == "openvpn"] == []
    assert egress.stats()["detail"] == "endpoint unreachable"


def test_a_candidate_that_does_not_come_up_leaves_the_window_to_the_next(tmp_path: Path) -> None:
    first = VpnProfile(
        address="203.0.113.20:443",
        kind="openvpn",
        config=OPENVPN_TEXT,
        source="catalogue.example",
        country="KR",
    )
    second = VpnProfile(
        address="203.0.113.21:443",
        kind="openvpn",
        config=OPENVPN_TEXT,
        source="catalogue.example",
        country="JP",
    )
    instance = VpnPool()
    instance.admit([first, second])

    class FirstDialFails(Recorder):
        def __call__(self, command, stdin=None, *, timeout=None):  # type: ignore[no-untyped-def]
            self.commands.append(command)
            dials = len([item for item in self.commands if item[0] == "openvpn"])
            code = 1 if command[0] == "openvpn" and dials == 1 else 0
            if command[0] == "openvpn" and code == 0 and "--log" in command:
                log = Path(command[command.index("--log") + 1])
                log.write_text("Initialization Sequence Completed\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, code, "", "")

    runner = FirstDialFails()
    egress = engine(tmp_path, runner, pool=instance)
    assert egress.ensure("media.invalid") is True
    # The candidate that did not come up was passed over inside the same window, and the pool kept
    # the fact so the ranking sinks it (§9.2b.2).
    assert len([item for item in runner.commands if item[0] == "openvpn"]) == 2
    assert egress.stats()["state"] == "up"


def test_an_endpoint_is_judged_by_the_remote_line_it_publishes() -> None:
    from krstream.vpn import _endpoint_reachable

    # A refused TCP port on the loopback is the one address a unit test can be sure about.
    assert _endpoint_reachable("client\nproto tcp\nremote 127.0.0.1 9\n", timeout=0.5) is False
    # A profile whose remote line cannot be read is dialled, not dropped.
    assert _endpoint_reachable("client\nproto udp\n", timeout=0.5) is True


def test_a_udp_profile_is_never_discarded_by_a_tcp_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from krstream.vpn import _endpoint_reachable

    def refuse(*_args, **_kwargs):  # noqa: ANN202 - must not be reached
        raise AssertionError("a UDP endpoint cannot be judged by a TCP connect")

    monkeypatch.setattr(vpn.socket, "create_connection", refuse)
    # An explicit UDP profile, its default when ``proto`` is omitted, and a ``udp4`` variant all
    # leave the verdict to the OpenVPN handshake.
    for text in (
        "client\ndev tun\nproto udp\nremote 203.0.113.9 1194\n",
        "client\ndev tun\nremote 203.0.113.9 1194\n",
        "client\ndev tun\nproto udp4\nremote 203.0.113.9 1194\n",
    ):
        assert _endpoint_reachable(text, timeout=0.1) is True


def test_an_openvpn_that_exits_early_fails_before_the_start_window(tmp_path: Path) -> None:
    """A daemon that dies during the handshake is refused now, not after the whole click window."""

    class Fatal(Recorder):
        def __call__(self, command, stdin=None, *, timeout=None):  # type: ignore[no-untyped-def]
            self.commands.append(command)
            code = 1 if command[1] in self.fail else 0
            if command[0] == "openvpn" and code == 0 and "--log" in command:
                log = Path(command[command.index("--log") + 1])
                log.write_text("Exiting due to fatal error\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, code, "", "")

    egress = engine(tmp_path, Fatal())
    started = time.monotonic()
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is False
    assert time.monotonic() - started < 2.0
    assert egress.stats()["detail"] == "tunnel did not come up"


def test_a_pushed_option_openvpn_refuses_is_not_a_dead_tunnel(tmp_path: Path) -> None:
    """A pushed option OpenVPN logs as an error is not fatal: the handshake still completes."""

    class PushedOptions(Recorder):
        def __call__(self, command, stdin=None, *, timeout=None):  # type: ignore[no-untyped-def]
            self.commands.append(command)
            if command[0] == "openvpn" and "--log" in command:
                log = Path(command[command.index("--log") + 1])
                log.write_text(
                    "Options error: option 'dhcp-option' cannot be used in this context "
                    "([PUSH-OPTIONS])\nInitialization Sequence Completed\n",
                    encoding="utf-8",
                )
            return subprocess.CompletedProcess(command, 0, "", "")

    egress = engine(tmp_path, PushedOptions())
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is True


def test_a_failed_openvpn_after_the_daemon_started_still_stops_it_and_cleans_its_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after ``--daemon`` must not leave the client running on a deleted log in /tmp."""

    created: list[Path] = []
    real_mkdtemp = vpn.tempfile.mkdtemp

    def record_mkdtemp(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        made = real_mkdtemp(*args, **kwargs)
        created.append(Path(made))
        return made

    monkeypatch.setattr(vpn.tempfile, "mkdtemp", record_mkdtemp)
    alive = {"value": True}
    signals: list[int] = []

    def fake_kill(pid: int, sig: int) -> None:
        signals.append(sig)
        alive["value"] = False

    monkeypatch.setattr(vpn.os, "kill", fake_kill)
    monkeypatch.setattr(
        VpnEgress,
        "_process_alive",
        staticmethod(lambda pid: alive["value"] and pid == 424242),
    )

    class FailsAfterDaemon(Recorder):
        def __call__(self, command, stdin=None, *, timeout=None):  # type: ignore[no-untyped-def]
            self.commands.append(command)
            if command[0] == "openvpn":
                log = Path(command[command.index("--log") + 1])
                log.write_text("Initialization Sequence Completed\n", encoding="utf-8")
                pidfile = Path(command[command.index("--writepid") + 1])
                pidfile.write_text("424242\n", encoding="utf-8")
            code = 1 if command[1] == "route" else 0
            return subprocess.CompletedProcess(command, code, "", "")

    egress = engine(tmp_path, FailsAfterDaemon(), interface="krstream-vpnt")
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is False
    assert signals and signals[0] == signal.SIGTERM
    assert not (Path(vpn.tempfile.gettempdir()) / "krstream-vpnt.pid").exists()
    assert created and all(not path.exists() for path in created)


def test_a_teardown_removes_a_private_directory_with_an_unrecorded_file(tmp_path: Path) -> None:
    """A profile file a failed write left behind must not leave its directory in /tmp."""
    egress = engine(tmp_path, Recorder())
    private = tmp_path / "private"
    private.mkdir()
    (private / "1.conf").write_text("", encoding="utf-8")
    egress._private = private
    egress.stop()
    assert not private.exists()


def test_an_openvpn_dial_names_the_device_type_because_the_interface_is_ours(
    tmp_path: Path,
) -> None:
    runner = Recorder()
    egress = engine(tmp_path, runner)
    assert egress.dial(TunnelProfile(name=POOL_ADDRESS, kind="openvpn", text=OPENVPN_TEXT)) is True
    command = [item for item in runner.commands if item[0] == "openvpn"][0]
    # The service names its own interface, so the client cannot infer the device type from the
    # name: without --dev-type it refuses to open the device and no dial ever comes up.
    assert command[command.index("--dev-type") + 1] == "tun"
    assert command[command.index("--dev") + 1] == egress.interface
    assert command.index("--dev-type") == command.index("--dev") + 2


def test_an_operator_profile_is_dialled_where_it_lives_and_is_never_unlinked(
    tmp_path: Path,
) -> None:
    path = write_profile(tmp_path, name="home.ovpn")
    runner = Recorder()
    egress = engine(tmp_path, runner)
    assert egress.dial(TunnelProfile("home", "openvpn", path)) is True
    command = [item for item in runner.commands if item[0] == "openvpn"][0]
    assert command[command.index("--config") + 1] == str(path)
    egress.settle()
    assert path.exists()


def test_stats_names_no_profile_no_key_and_no_endpoint_even_for_the_pool(tmp_path: Path) -> None:
    instance = VpnPool()
    instance.admit([discovered(country="US")])
    egress = engine(tmp_path, Recorder(), pool=instance)
    stats = egress.stats()
    assert stats["pool"]["pool"] == 1
    assert stats["pool"]["countries"] == {"US": 1}
    rendered = repr(stats)
    for leak in (POOL_ADDRESS, "catalogue.example", "<redacted-key>", "home"):
        assert leak not in rendered


# -- the exit a click gets ------------------------------------------------

PROVEN_HOST = "e8.source.invalid"
OTHER_HOST = "media.other.invalid"


def endpoint(address: str, country: str = "JP") -> VpnProfile:
    """One discovered endpoint whose profile dials the address it is named by."""
    text = f"client\ndev tun\nproto tcp\nremote {address.split(':')[0]} {address.split(':')[1]}\n"
    return VpnProfile(
        address=address, kind="openvpn", config=text, source="c.example", country=country
    )


def test_a_tunnel_proved_for_another_host_is_replaced_for_the_one_that_was_proven(
    tmp_path: Path,
) -> None:
    """The exit a click gets is the one the pool proved for *its* host, not whatever is standing.

    A tunnel the pool dialled keeps being reused for every host until the pool knows a better one;
    when it does, the click that needs that proof gets it, and the next click reuses the tunnel it
    just dialled instead of dialling again.
    """
    runner = Recorder()
    pool = VpnPool()
    first, proven = endpoint("203.0.113.10:443"), endpoint("203.0.113.11:443")
    pool.admit([first, proven])
    pool.note_success(proven.address, PROVEN_HOST, 90)
    egress = engine(tmp_path, runner, pool=pool)
    # A tunnel is standing, dialled by the pool for some other host.
    assert egress.dial(TunnelProfile(first.address, "openvpn", text=first.config)) is True
    dials = len([command for command in runner.commands if command[0] == "openvpn"])

    assert egress.ensure(PROVEN_HOST) is True
    dialled = [command for command in runner.commands if command[0] == "openvpn"][dials:]
    assert len(dialled) == 1
    written = Path(dialled[0][dialled[0].index("--config") + 1])
    assert written.read_text(encoding="utf-8") == proven.config

    # The proof is now the standing tunnel, so the next click for the same host reuses it.
    assert egress.ensure(PROVEN_HOST) is True
    assert len([command for command in runner.commands if command[0] == "openvpn"]) == dials + 1
    egress.settle()


def test_a_tunnel_is_kept_when_the_pool_has_no_proof_for_the_new_host(tmp_path: Path) -> None:
    """A guess is not a reason to tear a working tunnel down: only a per-host proof is."""
    runner = Recorder()
    pool = VpnPool()
    first = endpoint("203.0.113.10:443")
    pool.admit([first, endpoint("203.0.113.11:443")])
    egress = engine(tmp_path, runner, pool=pool)
    assert egress.dial(TunnelProfile(first.address, "openvpn", text=first.config)) is True
    dials = len([command for command in runner.commands if command[0] == "openvpn"])
    assert egress.ensure(OTHER_HOST) is True
    assert len([command for command in runner.commands if command[0] == "openvpn"]) == dials
    egress.settle()


# -- what the ladder may name ---------------------------------------------


def test_the_pool_is_named_as_ways_to_play_with_a_country_and_never_a_profile(
    tmp_path: Path,
) -> None:
    """The answer carries an address the relay dials and the country it leaves from (§9.3).

    The profile text is a credential's class: it stays in the pool and in the private file the dial
    writes, and no proposal ever contains it.
    """
    pool = VpnPool()
    pool.admit(
        [endpoint("203.0.113.10:443", country="US"), endpoint("203.0.113.11:443", country="JP")]
    )
    egress = engine(tmp_path, Recorder(), pool=pool)
    proposals = egress.proposals(POOL_HOST)
    assert {item["country"] for item in proposals} == {"US", "JP"}
    assert all(item["endpoint"] for item in proposals)
    assert all(set(item) == {"endpoint", "country"} for item in proposals)


def test_a_grant_named_endpoint_is_the_one_dialled_even_when_another_tunnel_stands(
    tmp_path: Path,
) -> None:
    """The egress an answer promised is the egress that carries it — not whichever was up (§9.2b.4)."""
    runner = Recorder()
    pool = VpnPool()
    first = endpoint("203.0.113.10:443", country="JP")
    second = endpoint("203.0.113.11:443", country="US")
    pool.admit([first, second])
    egress = engine(tmp_path, runner, pool=pool)
    assert egress.dial_address(first.address) is True
    dials = len([command for command in runner.commands if command[0] == "openvpn"])

    assert egress.dial_address(second.address) is True
    dialled = [command for command in runner.commands if command[0] == "openvpn"][dials:]
    assert len(dialled) == 1
    written = Path(dialled[0][dialled[0].index("--config") + 1])
    assert written.read_text(encoding="utf-8") == second.config

    # The same endpoint again is the standing tunnel: nothing is torn down for nothing.
    assert egress.dial_address(second.address) is True
    assert len([command for command in runner.commands if command[0] == "openvpn"]) == dials + 1
    egress.settle()


def test_a_failed_pinned_dial_is_recorded_once_for_the_endpoint_and_its_host(
    tmp_path: Path,
) -> None:
    pool = VpnPool()
    profile = endpoint("203.0.113.30:443")
    pool.admit([profile])
    egress = engine(tmp_path, Recorder(), pool=pool, reachability=lambda text: False)
    assert egress.dial_address(profile.address, host=PROVEN_HOST) is False
    assert pool.get(profile.address).failures == 1
    memory = pool._hosts[(profile.address, PROVEN_HOST)]
    assert memory.failures == 1
    assert memory.consecutive_failures == 1


def test_a_tunnelled_fetch_teaches_the_pool_per_host(tmp_path: Path) -> None:
    """A refusal from a media host is a fact about (endpoint, host), and the next answer ranks it."""
    pool = VpnPool()
    refused = endpoint("203.0.113.10:443", country="JP")
    carried = endpoint("203.0.113.11:443", country="US")
    pool.admit([refused, carried])
    egress = engine(tmp_path, Recorder(), pool=pool)
    egress.note_outcome(refused.address, POOL_HOST, ok=False)
    egress.note_outcome(carried.address, POOL_HOST, ok=True)
    assert egress.proposals(POOL_HOST)[0]["endpoint"] == carried.address
    # A host nothing was learned about keeps the pool's general order.
    assert len(egress.proposals(OTHER_HOST)) == 2
