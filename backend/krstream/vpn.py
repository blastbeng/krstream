"""The in-container VPN egress: the ladder's last way around a regional refusal.

A media edge can refuse this network no matter what headers arrive, and no public proxy may answer
for a host that only serves one country. The service then walks the last rungs of the ladder with a
VPN it runs itself, inside its own container: the tunnel carries the relay's upstream fetches and
nothing else.

Isolation is the whole design (§9.2b.4, §15.10):

* the interface is created in the container's own network namespace, never on the host — no host
  route, no host interface, no host resolver is read or written;
* the default route is not replaced. A dedicated routing table and one ``fwmark`` rule carry only
  the sockets this service marks, so direct fetches and the inbound listener keep using the
  container's normal path;
* on a dropped or refused tunnel the marked transport fails instead of falling back to our own
  address, so a kill-switch is a refusal, never a silent leak;
* stopping the client deletes the rule and the interface it created and nothing else.

Profiles are the operator's own, from the on-host secret (§13), discovered at start; no endpoint, key
or configuration file is ever committed or logged. When no profile exists the rung reports degraded
and the ladder simply has one fewer way — it never invents a tunnel.
"""

from __future__ import annotations

import http.client
import os
import re
import socket
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from krstream.mediaproxy import MediaProxyError, MediaResponse

# The packet mark that separates tunnelled fetches from everything else in this namespace.
DEFAULT_MARK = 0x6B72
DEFAULT_TABLE = 51820
DEFAULT_INTERFACE = "krstream-vpn"
# A tunnel start is a bounded operation: a profile that cannot come up in this window is a profile
# that will not carry a click, and the ladder moves on.
START_TIMEOUT_SECONDS = 25

_SAFE_INTERFACE = re.compile(r"^[a-z][a-z0-9-]{0,14}$")


class VpnError(RuntimeError):
    """The tunnel could not be brought up, and the marked transport must refuse rather than leak."""


@dataclass(frozen=True, slots=True)
class TunnelProfile:
    """One operator-owned profile found in the secrets directory. Its name is never logged."""

    name: str
    kind: str
    path: Path


@dataclass(slots=True)
class TunnelState:
    state: str = "down"
    kind: str | None = None
    since: datetime | None = None
    detail: str = ""
    attempts: int = 0
    successes: int = 0


Runner = Callable[[list[str], str | None], subprocess.CompletedProcess]


def _run(command: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        command,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=START_TIMEOUT_SECONDS,
        check=False,
    )


def parse_wireguard(text: str) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Split a WireGuard profile into the interface settings and the peer blocks.

    The file is the operator's: ``Address``, ``MTU`` and ``DNS`` are ours to apply because
    ``wg setconf`` does not understand them, while ``wg`` accepts the rest unchanged. Nothing is
    interpreted beyond that — a key stays a key and is never echoed.
    """
    interface: dict[str, str] = {}
    peers: list[dict[str, str]] = []
    current: dict[str, str] = interface
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            if line.lower() == "[peer]":
                current = {}
                peers.append(current)
            continue
        key, separator, value = line.partition("=")
        if not separator:
            continue
        current[key.strip()] = value.strip()
    return interface, peers


def _stripped_config(interface: Mapping[str, str], peers: list[dict[str, str]]) -> str:
    """What ``wg setconf`` accepts: the private key, the optional port, and the peers."""
    keep_interface = ("PrivateKey", "ListenPort", "FwMark")
    keep_peer = (
        "PublicKey",
        "PresharedKey",
        "AllowedIPs",
        "Endpoint",
        "PersistentKeepalive",
    )
    lines = ["[Interface]"]
    lines.extend(f"{key} = {interface[key]}" for key in keep_interface if interface.get(key))
    for peer in peers:
        lines.append("[Peer]")
        lines.extend(f"{key} = {peer[key]}" for key in keep_peer if peer.get(key))
    return "\n".join(lines) + "\n"


def marked_create_connection(mark: int) -> Callable[..., socket.socket]:
    """``socket.create_connection`` that stamps every socket before it connects.

    The route is selected when the socket connects, so the mark has to be set first: setting it
    afterwards would only mark a socket that already took the unmarked path.
    """

    def create(address: tuple[str, int], timeout=None, source_address=None):
        host, port = address
        errors: list[OSError] = []
        for family, kind, proto, _canon, sockaddr in socket.getaddrinfo(
            host, port, 0, socket.SOCK_STREAM
        ):
            sock = None
            try:
                sock = socket.socket(family, kind, proto)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, mark)
                if timeout is not None and timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sockaddr)
                return sock
            except OSError as error:
                errors.append(error)
                if sock is not None:
                    sock.close()
        if errors:
            raise errors[-1]
        raise OSError(f"no address for {host}")

    return create


def _marked_connection(base: type[http.client.HTTPConnection], mark: int):
    class Marked(base):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            self._create_connection = marked_create_connection(mark)

    return Marked


def marked_opener(marked: int, *, verify_tls: bool = True):
    """An opener whose sockets all carry the tunnel mark, for the one rung that needs it."""
    import ssl
    from urllib.request import HTTPHandler, HTTPSHandler, build_opener

    context = ssl.create_default_context()
    if not verify_tls:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE

    class MarkedHTTP(HTTPHandler):
        def http_open(self, request):  # noqa: ANN001 - urllib handler signature
            return self.do_open(_marked_connection(http.client.HTTPConnection, marked), request)

    class MarkedHTTPS(HTTPSHandler):
        def https_open(self, request):  # noqa: ANN001 - urllib handler signature
            return self.do_open(_marked_connection(http.client.HTTPSConnection, marked), request)

    return build_opener(MarkedHTTP, MarkedHTTPS(context=context))


class VpnEgress:
    """Starts, reports and stops the operator's tunnel, one at a time, inside this container."""

    def __init__(
        self,
        directory: str | Path | None,
        *,
        enabled: bool = True,
        interface: str = DEFAULT_INTERFACE,
        mark: int = DEFAULT_MARK,
        table: int = DEFAULT_TABLE,
        runner: Runner = _run,
    ) -> None:
        self.directory = Path(directory) if directory else None
        self.enabled = enabled
        self.interface = interface if _SAFE_INTERFACE.match(interface) else DEFAULT_INTERFACE
        self.mark = mark
        self.table = table
        self._runner = runner
        self._state = TunnelState()
        self._pidfile: Path | None = None
        self._lock = threading.RLock()

    # -- discovery ----------------------------------------------------------

    def profiles(self) -> list[TunnelProfile]:
        """The operator's profiles, discovered from the on-host secret directory only."""
        if not self.enabled or self.directory is None or not self.directory.is_dir():
            return []
        found: list[TunnelProfile] = []
        for path in sorted(self.directory.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            try:
                if stat.S_IMODE(path.stat().st_mode) & 0o077:
                    # A group- or world-readable key is not used at all; the operator is told why.
                    continue
            except OSError:
                continue
            if path.suffix == ".conf":
                found.append(TunnelProfile(path.stem, "wireguard", path))
            elif path.suffix in {".ovpn", ".openvpn"}:
                found.append(TunnelProfile(path.stem, "openvpn", path))
        return found

    @property
    def up(self) -> bool:
        with self._lock:
            return self._state.state == "up"

    # -- lifecycle ----------------------------------------------------------

    def ensure(self) -> bool:
        """Bring a profile up if none is; return whether a tunnel is usable now."""
        with self._lock:
            if self._state.state == "up":
                return True
            if not self.enabled:
                return False
            profiles = self.profiles()
            if not profiles:
                self._fail("no operator profile")
                return False
            for profile in profiles:
                self._state.attempts += 1
                try:
                    self._start(profile)
                except (VpnError, OSError, subprocess.SubprocessError) as error:
                    self._teardown()
                    self._fail(_safe_detail(error))
                    continue
                self._state.state = "up"
                self._state.kind = profile.kind
                self._state.since = datetime.now(UTC)
                self._state.detail = ""
                self._state.successes += 1
                return True
            return False

    def stop(self) -> None:
        with self._lock:
            self._teardown()
            self._state.state = "down"
            self._state.kind = None
            self._state.since = None
            self._state.detail = ""

    def stats(self) -> dict:
        """What health may say: state and counters, never a profile name, key or endpoint."""
        with self._lock:
            return {
                "enabled": self.enabled,
                "state": self._state.state,
                "kind": self._state.kind,
                "since": self._state.since.isoformat() if self._state.since else None,
                "attempts": self._state.attempts,
                "successes": self._state.successes,
                "detail": self._state.detail,
                "profiles": len(self.profiles()) if self.enabled else 0,
            }

    # -- transport ----------------------------------------------------------

    def fetch(
        self,
        url: str,
        headers: dict[str, str],
        method: str,
        body: bytes | None,
        timeout: int,
    ) -> MediaResponse:
        """One upstream request through the tunnel; refuses instead of leaking when it is down."""
        if not self.up:
            raise MediaProxyError("vpn egress is down")
        from urllib.error import HTTPError
        from urllib.request import Request

        opener = marked_opener(self.mark)
        request = Request(url, data=body, headers=headers, method=method)
        try:
            response = opener.open(request, timeout=timeout)
        except HTTPError as error:
            return MediaResponse(error.status, dict(error.headers), error)
        except OSError as error:
            reason = getattr(error, "reason", None) or error
            raise MediaProxyError(f"vpn fetch failed: {reason}") from error
        return MediaResponse(response.status, dict(response.headers), response)

    # -- internals ----------------------------------------------------------

    def _start(self, profile: TunnelProfile) -> None:
        if profile.kind == "wireguard":
            self._start_wireguard(profile)
            return
        if profile.kind == "openvpn":
            self._start_openvpn(profile)
            return
        raise VpnError("unsupported profile")

    def _start_wireguard(self, profile: TunnelProfile) -> None:
        text = profile.path.read_text(encoding="utf-8")
        interface, peers = parse_wireguard(text)
        if not interface.get("PrivateKey") or not peers:
            raise VpnError("incomplete profile")
        addresses = [value.strip() for value in interface.get("Address", "").split(",") if value]
        self._teardown()
        self._checked(["ip", "link", "add", "dev", self.interface, "type", "wireguard"])
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=True) as handle:
            os.chmod(handle.name, 0o600)
            handle.write(_stripped_config(interface, peers))
            handle.flush()
            self._checked(["wg", "setconf", self.interface, handle.name])
        for address in addresses:
            self._checked(["ip", "address", "add", address, "dev", self.interface])
        mtu = interface.get("MTU")
        if mtu:
            self._checked(["ip", "link", "set", "mtu", mtu, "dev", self.interface])
        self._checked(["ip", "link", "set", "up", "dev", self.interface])
        self._checked(
            ["ip", "route", "add", "default", "dev", self.interface, "table", str(self.table)]
        )
        self._checked(["ip", "rule", "add", "fwmark", hex(self.mark), "table", str(self.table)])

    def _start_openvpn(self, profile: TunnelProfile) -> None:
        """OpenVPN with no route of its own: the mark decides what uses the tunnel, as for WG."""
        self._teardown()
        pid = Path(tempfile.gettempdir()) / f"{self.interface}.pid"
        self._checked(
            [
                "openvpn",
                "--config",
                str(profile.path),
                "--dev",
                self.interface,
                "--route-nopull",
                "--persist-tun",
                "--daemon",
                "--writepid",
                str(pid),
            ]
        )
        deadline = time.monotonic() + START_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if self._runner(["ip", "link", "show", self.interface], None).returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise VpnError("tunnel did not come up")
        self._checked(
            ["ip", "route", "add", "default", "dev", self.interface, "table", str(self.table)]
        )
        self._checked(["ip", "rule", "add", "fwmark", hex(self.mark), "table", str(self.table)])
        self._pidfile = pid

    def _teardown(self) -> None:
        pid = getattr(self, "_pidfile", None)
        if pid is not None and pid.exists():
            with suppress(OSError, ValueError):
                os.kill(int(pid.read_text(encoding="utf-8").strip()), 15)
            with suppress(OSError):
                pid.unlink()
        self._pidfile = None
        self._ignore(["ip", "rule", "del", "fwmark", hex(self.mark), "table", str(self.table)])
        self._ignore(["ip", "route", "flush", "table", str(self.table)])
        self._ignore(["ip", "link", "del", "dev", self.interface])

    def _checked(self, command: list[str]) -> None:
        result = self._runner(command, None)
        if result.returncode != 0:
            raise VpnError(f"{command[1] if len(command) > 1 else command[0]} failed")

    def _ignore(self, command: list[str]) -> None:
        try:
            self._runner(command, None)
        except (OSError, subprocess.SubprocessError):
            return

    def _fail(self, detail: str) -> None:
        self._state.state = "failed" if self.enabled else "down"
        self._state.kind = None
        self._state.since = None
        self._state.detail = detail


def _safe_detail(error: BaseException) -> str:
    """A reason that names the failure without ever quoting a profile line."""
    if isinstance(error, VpnError):
        return str(error)
    return type(error).__name__
