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
import shutil
import signal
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
from krstream.vpnsources import REMOTE_LINE, VpnPool

# The packet mark that separates tunnelled fetches from everything else in this namespace.
DEFAULT_MARK = 0x6B72
DEFAULT_TABLE = 51820
DEFAULT_INTERFACE = "krstream-vpn"
# A tunnel start is a bounded operation: a profile that cannot come up in this window is a profile
# that will not carry a click, and the ladder moves on.
START_TIMEOUT_SECONDS = 25

# One candidate of a click's dial may not spend the whole window: a handshake that has not come up
# inside this slice is passed over while the answer still has time for the next candidate (§9.2b.2).
ATTEMPT_WINDOW_SECONDS = 8.0

# How many discovered endpoints a start is allowed to consider, after the operator's own profiles.
# A tunnel start is bounded work and a click is waiting for it: the ladder tries a handful, best
# first, and the rest of the pool is for the next cycle's proof, not for this click.
POOL_CHOICES = 5

_SAFE_INTERFACE = re.compile(r"^[a-z][a-z0-9-]{0,14}$")
_PROTO_LINE = re.compile(r"^\s*proto\s+(?P<proto>\S+)", re.MULTILINE)
_OPENVPN_READY = "Initialization Sequence Completed"
# An option OpenVPN refuses in a pushed reply ("Options error: ... cannot be used in this context")
# is not a failed tunnel: it logs that line and still completes the handshake. Only a fatal exit
# ends the dial; a dead daemon is also caught by the liveness check below.
_OPENVPN_FATAL = (
    "Exiting due to fatal error",
    "AUTH_FAILED",
    "Cannot open TUN/TAP",
)


class VpnError(RuntimeError):
    """The tunnel could not be brought up, and the marked transport must refuse rather than leak."""


@dataclass(frozen=True, slots=True)
class TunnelProfile:
    """One profile the ladder may dial, and where its text comes from. Its name is never logged.

    An operator's own profile is a file in the secrets directory (§13). A profile the pool discovered
    is the text its publisher serves to any browser, which lives in the runtime database: it is
    written to a private file only for the length of the dial, because the client needs a path (§9.2b.4).
    """

    name: str
    kind: str
    path: Path | None = None
    text: str | None = None


@dataclass(slots=True)
class TunnelState:
    state: str = "down"
    kind: str | None = None
    since: datetime | None = None
    detail: str = ""
    attempts: int = 0
    successes: int = 0


Runner = Callable[..., subprocess.CompletedProcess]


def _openvpn_proto(text: str) -> str:
    """The transport a profile uses: OpenVPN's own default is UDP when no ``proto`` line is set."""
    match = _PROTO_LINE.search(text)
    if match is None:
        return "udp"
    return "tcp" if match.group("proto").lower().startswith("tcp") else "udp"


def _endpoint_reachable(text: str, timeout: float = 2.0) -> bool:
    """Whether the endpoint a profile names answers a socket at all.

    A handshake is seconds of work and a click cannot pay it for a host that is not there: a TCP
    endpoint's address and port are tried first, and one that refuses or never answers is skipped
    for the next candidate inside the same window (§9.2b.2, §9.2b.3). A UDP endpoint cannot be judged
    by a TCP connect — the probe would reject a working tunnel — so it is left to the handshake. A
    profile whose remote line cannot be read is not judged here either: it is dialled, not dropped,
    because the client may know a shape this parser does not.
    """
    match = REMOTE_LINE.search(text)
    if match is None:
        return True
    if _openvpn_proto(text) != "tcp":
        return True
    try:
        with socket.create_connection(
            (match.group("host"), int(match.group("port"))), timeout=timeout
        ):
            return True
    except OSError:
        return False


def _run(
    command: list[str], stdin: str | None = None, *, timeout: float | None = None
) -> subprocess.CompletedProcess:
    """One fixed command, never through a shell, bounded by the caller's window when it has one."""
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        command,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=START_TIMEOUT_SECONDS if timeout is None else max(1.0, timeout),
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
        pool: VpnPool | None = None,
        reachability: Callable[[str], bool] = _endpoint_reachable,
    ) -> None:
        self.directory = Path(directory) if directory else None
        self.enabled = enabled
        self.interface = interface if _SAFE_INTERFACE.match(interface) else DEFAULT_INTERFACE
        self.mark = mark
        self.table = table
        self._runner = runner
        # Whether a discovered profile's endpoint answers at all, before a handshake is spent on it.
        self._reachability = reachability
        # The pool of endpoints discovered at runtime (§9.2b.2). The operator's own profiles are
        # dialled first and the pool after them, ranked by the pool's rule: an endpoint nobody proved
        # is never preferred over a profile the operator put in the secrets directory (§13).
        self._pool = pool
        self._state = TunnelState()
        self._pidfile: Path | None = None
        self._private: Path | None = None
        self._logfile: Path | None = None
        self._written: list[Path] = []
        # The pool address the tunnel is currently dialled from, when it was a discovered endpoint;
        # None for an operator's own profile and for no tunnel. It is what lets a click for one host
        # notice that the tunnel standing is one the pool proved for a different host (§9.2b.2).
        self._current: str | None = None
        # Two locks, because the two readers must not queue behind the same work. ``_lifecycle``
        # serialises starts and stops — one tunnel is one resource — and is held for the whole dial,
        # which can take minutes against a dead endpoint. ``_state_guard`` protects the snapshot that
        # health and the ladder read, and is never held across a command, a socket or a filesystem
        # walk: a background dial must not freeze a health answer or a click (§9.2b.8, §9.2b.1).
        self._lifecycle = threading.RLock()
        self._state_guard = threading.Lock()
        # The end of the window a click gave this dial, in monotonic seconds, or None for a dial that
        # has no window (an operator's own start, the discovery proof). Every command is bounded by
        # what is left of it, so a budget of five seconds is five seconds and not "five, plus one
        # start timeout per command behind it" (§9.2b.1).
        self._deadline: float | None = None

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

    def can_dial(self, host: str | None = None) -> bool:
        """Whether the rung has a tunnel to offer, without spending the click's answer on a dial.

        A handshake is seconds of work and a click must answer before it: the rung is named last and
        the tunnel is brought up when the player asks for the first segment, inside the player's own
        start window (§9.2b.1, §9.2b.4). A rung with no profile at all is absent from the answer.
        """
        if not self.enabled:
            return False
        if self.up:
            return True
        return bool(self.choices(host))

    def choices(self, host: str | None = None) -> list[TunnelProfile]:
        """What may be dialled, in the order the design fixes: the operator's own first (§13).

        The pool's endpoints come after them, ranked by the pool's one rule — proven for this host
        first, then a country the host answers, then fastest and least loaded (§9.2b.2). A pool with
        nothing in it adds nothing, so a rung that has only the operator's profiles behaves exactly as
        it did before the pool existed.
        """
        found = self.profiles()
        if self._pool is not None and self.enabled:
            for profile in self._pool.candidates(host, limit=POOL_CHOICES):
                found.append(
                    TunnelProfile(
                        name=profile.address,
                        kind=profile.kind,
                        text=profile.config,
                    )
                )
        return found

    def proposals(self, host: str | None = None, *, limit: int = POOL_CHOICES) -> list[dict]:
        """What the ladder may name as a relay-vpn way: one ranked candidate per entry (§9.2b.2).

        An address and a country, nothing else: the profile text is a credential's class and never
        part of an answer, and a country the host is known to answer decides before latency does. A
        rung with one tunnel but several candidates is still one rung — each proposal is a route the
        player may take after the one before it failed, exactly like another proxy in the pool.
        """
        if not self.enabled or self._pool is None:
            return []
        found: list[dict] = []
        for profile in self._pool.candidates(host, limit=max(1, limit)):
            found.append(
                {
                    "endpoint": profile.address,
                    "country": (profile.country or "").strip().upper() or None,
                }
            )
        return found

    def dial_address(
        self,
        address: str,
        *,
        budget_seconds: float | None = None,
        wait_seconds: float | None = None,
        host: str | None = None,
    ) -> bool:
        """Bring up exactly this discovered endpoint, for a grant that named it (§9.2b.4).

        A grant is minted with the egress it promised, so the relay dials that egress and no other:
        keeping a tunnel from a different country would silently change the route the client was
        told about. A standing tunnel of another endpoint is replaced, and that is the honest
        consequence of one tunnel being one resource.
        """
        if not self.enabled or self._pool is None:
            return False
        profile = self._pool.get(address)
        if profile is None or profile.retired or not profile.config:
            return False
        if not self._lifecycle.acquire(
            timeout=-1 if wait_seconds is None else max(0.0, wait_seconds)
        ):
            return False
        try:
            self._deadline = (
                None if budget_seconds is None else time.monotonic() + max(0.0, budget_seconds)
            )
            if self.up and self._current == address:
                return True
            if self.up:
                # The promise is this endpoint: a tunnel from somewhere else is not this route.
                self._teardown()
                self._set_state("down")
            self._count(attempt=True)
            try:
                self._start(
                    TunnelProfile(name=profile.address, kind=profile.kind, text=profile.config)
                )
            except (VpnError, OSError, subprocess.SubprocessError) as error:
                self._teardown()
                self._fail(_safe_detail(error))
                self._pool.note_failure(profile.address, host)
                return False
            self._set_state("up", kind=profile.kind, since=datetime.now(UTC), detail="")
            self._count(success=True)
            self._current = profile.address
            return True
        finally:
            self._deadline = None
            self._lifecycle.release()

    def note_outcome(self, address: str | None, host: str | None, *, ok: bool) -> None:
        """What a tunnelled fetch taught about (endpoint, host): the pool's ranking, kept (§9.2b.2).

        A refusal from the media host is the same lesson as a dead handshake for the *next* answer:
        that endpoint does not carry this host, while another country's might.
        """
        if not address or not host or self._pool is None:
            return
        with suppress(Exception):
            if ok:
                self._pool.note_success(address, host)
            else:
                self._pool.note_failure(address, host)

    @property
    def up(self) -> bool:
        """Whether a tunnel is standing, answered from the snapshot and never from the dial's lock."""
        with self._state_guard:
            return self._state.state == "up"

    # -- lifecycle ----------------------------------------------------------

    def ensure(
        self,
        host: str | None = None,
        *,
        budget_seconds: float | None = None,
        wait_seconds: float | None = None,
    ) -> bool:
        """Bring a profile up if none is; return whether a tunnel is usable now.

        With a host, the pool ranks its endpoints for that host, so the one that already carried this
        media host is dialled before one that merely answers (§9.2b.2).

        A click asks with both bounds: ``wait_seconds`` is how long it may queue behind a tunnel
        already being dialled by the discovery cycle, ``budget_seconds`` how much of its own answer
        the dial may spend. A rung that does not fit the click's window is absent from that answer,
        not an error the user has to read, and the background cycle proves an endpoint for the next
        click (§9.2b.1, §9.2b.4).
        """
        if not self._lifecycle.acquire(
            timeout=-1 if wait_seconds is None else max(0.0, wait_seconds)
        ):
            return False
        try:
            deadline = (
                None if budget_seconds is None else time.monotonic() + max(0.0, budget_seconds)
            )
            self._deadline = deadline
            if self.up:
                if not self._wrong_exit(host):
                    return True
                # The tunnel standing was proved for a different media host, and the pool knows one
                # that carried this one: keeping it is a click that fails, so it is replaced.
                self._teardown()
                self._set_state("down")
            if not self.enabled:
                return False
            profiles = self.choices(host)
            if not profiles:
                self._fail("no profile to dial")
                return False
            for profile in profiles:
                if deadline is not None and time.monotonic() >= deadline:
                    # The click's window closed: the rung is absent from this answer, and the
                    # standing state (or its absence) is left exactly as it was.
                    return False
                # A candidate that has not come up inside its slice is passed over: one dead
                # endpoint must not be the whole answer while another could still carry it.
                self._deadline = (
                    None
                    if deadline is None
                    else min(deadline, time.monotonic() + ATTEMPT_WINDOW_SECONDS)
                )
                self._count(attempt=True)
                try:
                    self._start(profile)
                except (VpnError, OSError, subprocess.SubprocessError) as error:
                    self._teardown()
                    self._fail(_safe_detail(error))
                    # What a click learned about the endpoint is the pool's to keep: a candidate
                    # that did not come up for this host sinks in the ranking (§9.2b.2).
                    if self._pool is not None and profile.text is not None:
                        # A discovered profile's name is the pool's address for it.
                        self._pool.note_failure(profile.name, host)
                    continue
                self._set_state("up", kind=profile.kind, since=datetime.now(UTC), detail="")
                self._count(success=True)
                self._current = profile.name if profile.text is not None else None
                return True
            return False
        finally:
            self._deadline = None
            self._lifecycle.release()

    def _wrong_exit(self, host: str | None) -> bool:
        """Whether the standing tunnel is a discovered one the pool proved for some other host.

        An operator's profile is never second-guessed: it is the operator's own choice and comes
        first by design (§13). A tunnel the pool dialled is replaced only when the pool holds a
        proof that a *different* endpoint carried this exact media host — a guess is not worth
        tearing a working tunnel down for, a proof is (§9.2b.2).
        """
        if host is None or self._pool is None or self._current is None:
            return False
        proven = self._pool.sticky(host)
        return proven is not None and proven.address != self._current

    def stop(self) -> None:
        with self._lifecycle:
            self._teardown()
            self._set_state("down", kind=None, since=None, detail="")

    def dial(self, profile: TunnelProfile) -> bool:
        """Bring up exactly this profile, for the discovery cycle's proof. Never leaks a key.

        The cycle asks for one endpoint at a time and calls :meth:`settle` when it has read the proof:
        a cycle that left a tunnel up would be an egress the operator never asked for (§9.2b.4). The
        lifecycle lock is held for the whole dial, so a concurrent click queues only for its own small
        window and never for the length of the proof.
        """
        with self._lifecycle:
            if not self.enabled:
                return False
            self._count(attempt=True)
            try:
                self._start(profile)
            except (VpnError, OSError, subprocess.SubprocessError) as error:
                self._teardown()
                self._fail(_safe_detail(error))
                return False
            self._set_state("up", kind=profile.kind, since=datetime.now(UTC), detail="")
            self._count(success=True)
            self._current = profile.name if profile.text is not None else None
            return True

    def settle(self) -> None:
        """Tear the dialled tunnel down: on stop, crash or restart, the host is as before."""
        self.stop()

    def stats(self) -> dict:
        """What health may say: state and counters, never a profile name, key or endpoint.

        Read as a snapshot: the discovery cycle may be dialling, and a health answer that waited for
        that dial would be a health check timing out behind work it does not depend on (§9.2b.8).
        """
        with self._state_guard:
            snapshot = {
                "enabled": self.enabled,
                "state": self._state.state,
                "kind": self._state.kind,
                "since": self._state.since.isoformat() if self._state.since else None,
                "attempts": self._state.attempts,
                "successes": self._state.successes,
                "detail": self._state.detail,
            }
        snapshot["profiles"] = len(self.profiles()) if self.enabled else 0
        # Counters only, as health may say them (§9.2b.8): how many endpoints the pool holds,
        # how many are usable, how many have carried our content, and the countries they are in
        # — never an endpoint, never a profile, never a key.
        snapshot["pool"] = self._pool.stats() if self._pool is not None else None
        return snapshot

    # -- the snapshot -------------------------------------------------------

    def _set_state(
        self,
        state: str,
        *,
        kind: str | None = None,
        since: datetime | None = None,
        detail: str | None = None,
    ) -> None:
        """Publish a state change to the readers; nothing here waits on a dial."""
        with self._state_guard:
            self._state.state = state
            self._state.kind = kind
            self._state.since = since
            if detail is not None:
                self._state.detail = detail

    def _count(self, *, attempt: bool = False, success: bool = False) -> None:
        with self._state_guard:
            if attempt:
                self._state.attempts += 1
            if success:
                self._state.successes += 1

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
        if profile.text is not None and not self._reachability(profile.text):
            # The endpoint is not there: a handshake spent on it would spend the click's whole
            # window and prove nothing, so the ladder moves to the next candidate (§9.2b.2).
            raise VpnError("endpoint unreachable")
        if profile.kind == "wireguard":
            self._start_wireguard(profile)
            return
        if profile.kind == "openvpn":
            self._start_openvpn(profile)
            return
        raise VpnError("unsupported profile")

    def _text_of(self, profile: TunnelProfile) -> str:
        """The profile's text: the operator's file, or the text the pool read from the catalogue."""
        if profile.text is not None:
            return profile.text
        if profile.path is None:
            raise VpnError("incomplete profile")
        return profile.path.read_text(encoding="utf-8")

    def _path_of(self, profile: TunnelProfile) -> Path:
        """A path the client can be handed. A discovered profile is written down only to be dialled.

        The file is written in this container's own private directory, mode 600, and removed again by
        the next teardown: a profile the service read from a public catalogue never becomes a file the
        operator has to find, and never a secret left lying around (§13).
        """
        if profile.path is not None:
            return profile.path
        if profile.text is None:
            raise VpnError("incomplete profile")
        if self._private is None:
            self._private = Path(tempfile.mkdtemp())
            os.chmod(self._private, 0o700)
        path = self._private / f"{len(self._written) + 1}.conf"
        path.write_text(profile.text, encoding="utf-8")
        os.chmod(path, 0o600)
        self._written.append(path)
        return path

    def _start_wireguard(self, profile: TunnelProfile) -> None:
        text = self._text_of(profile)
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
        log = Path(tempfile.gettempdir()) / f"{self.interface}.log"
        for stale in (pid, log):
            with suppress(OSError):
                stale.unlink()
        self._logfile = log
        self._checked(
            [
                "openvpn",
                "--config",
                str(self._path_of(profile)),
                "--dev",
                self.interface,
                # The interface is ours, so its name does not start with "tun": without this the
                # client refuses to open it ("I don't recognize device ... as a tun or tap device")
                # and every dial ends after the start window with no tunnel at all (§9.2b.4).
                "--dev-type",
                "tun",
                "--route-nopull",
                "--persist-tun",
                # A daemon can exit after a failed handshake before creating the interface; the log
                # is how the wait below tells that from a handshake still in progress and refuses
                # instead of spending the whole click window on an endpoint already gone.
                "--log",
                str(log),
                "--verb",
                "1",
                "--daemon",
                "--writepid",
                str(pid),
            ]
        )
        # The daemon owns the interface from here on: teardown must know it even when the wait,
        # the route or the rule below fails, or the client would outlive its dial and fill the
        # container's small /tmp with a log nobody reads (§9.2b.4).
        self._pidfile = pid
        limit = time.monotonic() + START_TIMEOUT_SECONDS
        left = self._left()
        if left is not None:
            limit = min(limit, time.monotonic() + max(0.0, left))
        while True:
            if time.monotonic() >= limit:
                raise VpnError("tunnel did not come up")
            text = ""
            with suppress(OSError):
                if log.exists():
                    text = log.read_text(encoding="utf-8", errors="replace")
            if any(marker in text for marker in _OPENVPN_FATAL):
                raise VpnError("tunnel did not come up")
            alive = self._pidfile_alive(pid)
            if alive is False:
                raise VpnError("tunnel did not come up")
            if (
                _OPENVPN_READY in text
                and self._runner(
                    ["ip", "link", "show", self.interface], None, timeout=2.0
                ).returncode
                == 0
            ):
                break
            time.sleep(0.5)
        self._checked(
            ["ip", "route", "add", "default", "dev", self.interface, "table", str(self.table)]
        )
        self._checked(["ip", "rule", "add", "fwmark", hex(self.mark), "table", str(self.table)])

    @staticmethod
    def _read_pid(pidfile: Path) -> int | None:
        try:
            return int(pidfile.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    @staticmethod
    def _process_alive(pid: int) -> bool:
        """Whether *pid* is a live OpenVPN process, never a dead or recycled PID."""
        if pid <= 1:
            return False
        try:
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        if b"openvpn" not in cmdline:
            return False
        fields = stat_text.rsplit(")", 1)[-1].split()
        return bool(fields) and fields[0] != "Z"

    @classmethod
    def _pidfile_alive(cls, pidfile: Path) -> bool | None:
        """True/False for a live/dead daemon once the pidfile exists, None before it is written."""
        pid = cls._read_pid(pidfile)
        if pid is None:
            return None
        return cls._process_alive(pid)

    def _stop_process(self, pidfile: Path) -> None:
        """Stop the daemon this dial started, bounded, before unlinking the files it holds open."""
        pid = self._read_pid(pidfile)
        if pid is None or not self._process_alive(pid):
            return
        with suppress(OSError):
            os.kill(pid, signal.SIGTERM)
        limit = time.monotonic() + 2.0
        while time.monotonic() < limit and self._process_alive(pid):
            time.sleep(0.05)
        if self._process_alive(pid):
            with suppress(OSError):
                os.kill(pid, signal.SIGKILL)
            limit = time.monotonic() + 1.0
            while time.monotonic() < limit and self._process_alive(pid):
                time.sleep(0.05)

    def _teardown(self) -> None:
        self._current = None
        pidfile = getattr(self, "_pidfile", None)
        if pidfile is not None:
            self._stop_process(pidfile)
            with suppress(OSError):
                pidfile.unlink()
        self._pidfile = None
        log = getattr(self, "_logfile", None)
        if log is not None:
            with suppress(OSError):
                log.unlink()
        self._logfile = None
        self._ignore(["ip", "rule", "del", "fwmark", hex(self.mark), "table", str(self.table)])
        self._ignore(["ip", "route", "flush", "table", str(self.table)])
        self._ignore(["ip", "link", "del", "dev", self.interface])
        # A profile written for a dial is not kept: the pool's row is the record, the file was only
        # ever a path to hand the client. The directory is this container's own, created by us.
        for written in self._written:
            with suppress(OSError):
                written.unlink()
        self._written = []
        # The directory existed only to hold those files, so it goes with them — including a file a
        # failed write left behind before it could be recorded. A stopped tunnel leaves nothing of
        # its profile in the container's small /tmp (§9.2b.4).
        if self._private is not None:
            shutil.rmtree(self._private, ignore_errors=True)
            self._private = None

    def _left(self) -> float | None:
        """What is left of the click's window, or None when this dial was given no window."""
        return None if self._deadline is None else self._deadline - time.monotonic()

    def _checked(self, command: list[str]) -> None:
        left = self._left()
        if left is not None and left <= 0:
            # The click's window closed between two commands: stop here, and let the caller tear
            # down what was half-built. A command started now would finish after the answer.
            raise VpnError("dial budget spent")
        result = self._runner(command, None, timeout=left)
        if result.returncode != 0:
            raise VpnError(f"{command[1] if len(command) > 1 else command[0]} failed")

    def _ignore(self, command: list[str]) -> None:
        # Teardown runs even after a spent window — what was half-built must not be left standing —
        # but each cleanup command stays short so the answer is not delayed by it.
        left = self._left()
        try:
            self._runner(command, None, timeout=None if left is None else min(2.0, max(1.0, left)))
        except (OSError, subprocess.SubprocessError):
            return

    def _fail(self, detail: str) -> None:
        self._set_state("failed" if self.enabled else "down", detail=detail)


def _safe_detail(error: BaseException) -> str:
    """A reason that names the failure without ever quoting a profile line."""
    if isinstance(error, VpnError):
        return str(error)
    if isinstance(error, OSError) and error.strerror:
        return f"{type(error).__name__}: {error.strerror}"
    return type(error).__name__
