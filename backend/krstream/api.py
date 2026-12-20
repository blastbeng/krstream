"""The /v1 HTTP API: JSON, and two ways for every client to prove who it is.

Reads come from SQLite; only ``/v1/resolve`` (and optional adapter search) talks to a source at
request time, which is the whole point: a URL is produced when the client presses play, not when the
container was built.

The network a call arrives from is not a credential. Every route, health included, accepts exactly
two proofs: an API key (``X-Api-Key`` or ``Authorization: Bearer``) or a username and password
(HTTP Basic). Both resolve to an account an administrator approved.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from krstream import __version__
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter
from krstream.auth import SESSION_COOKIE, AuthError, AuthService
from krstream.config import Settings
from krstream.discovery import HostResolver
from krstream.httpclient import CircuitOpen, FetchError, HttpClient, redact
from krstream.models import ContentItem, ResolvedStream, match_key
from krstream.poller import Poller
from krstream.proxyrouter import ProxyRouter, Route
from krstream.relay import RelayEngine, RelayError, RelayGrant, encode_target
from krstream.requestinfo import Caller, caller, networks
from krstream.storage import Storage
from krstream.web import build_web

DEFAULT_NEW_WINDOW_DAYS = 7
LOGGER = logging.getLogger("krstream.api")


class ResolveRequest(BaseModel):
    source: str
    id: str


class ProxyOutcomeRequest(BaseModel):
    """What the player saw when it used a named route: the only way that learning survives."""

    host: str
    proxy: str
    ok: bool
    source: str | None = None
    reason: str | None = None


class PlaybackFailedRequest(BaseModel):
    """The method a player reported dead, so the next way to play the same item can be named."""

    source: str
    id: str
    method_tried: str = ""
    tried: list[str] = Field(default_factory=list)
    error: str | None = None
    # The source the user actually clicked, when this click is already being rescued by another
    # one: the ladder never hands a failed click back to a source it was rescued from.
    origin_source: str = ""


def _counterpart_episode(episodes: list[dict], episode_no: object, released: str) -> dict | None:
    """Which episode of another source's series answers for the one whose source cannot play.

    The same episode number when both sources number it, else the one released on the same day,
    else that series' newest: the same title, as close to the same episode as the two catalogues
    allow. ``episodes`` arrives newest first.
    """
    for row in episodes:
        if episode_no is not None and row.get("episode_no") == episode_no:
            return row
    if released:
        for row in episodes:
            if str(row.get("published_at") or "")[:10] == released:
                return row
    return episodes[0] if episodes else None


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def _label(adapter: SourceAdapter) -> str:
    """The source's real name for the client; a stub that declares none answers with its id."""
    return getattr(adapter, "label", "") or getattr(adapter, "name", "")


def _also_on(
    rows: list[dict],
    index: Mapping[str, list[dict]],
    names: Mapping[str, str],
    *,
    title_key: str,
    source_key: str = "source",
) -> None:
    """Attach, to every row of a page, the other sources that carry the same title.

    The client shows one row per source when a title is picked from a screen that mixes providers,
    and it must not ask a second question per row to know where else the title lives. Rows from the
    source the row already belongs to are left out: that source is the row itself.
    """
    for row in rows:
        key = match_key(str(row.get(title_key) or ""))
        own = str(row.get(source_key) or "")
        row["also_on"] = [
            {
                "source": carrier["source"],
                "display_name": names.get(carrier["source"], carrier["source"]),
                "series_id": carrier["series_id"],
            }
            for carrier in index.get(key, [])
            # A source the service no longer feeds can still have rows in the catalogue: it is
            # not offered in a menu, because nothing could play from it.
            if carrier["source"] != own and carrier["source"] in names
        ]


def _since_moment(value: str | None) -> datetime | None:
    """The instant a client asked from, or nothing when it did not ask for one."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="since must be ISO-8601") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _metadata(rows) -> None:
    """Give every element the two fields the API promises: description and poster (§9.2a, §9.3).

    The description is the source's own text, stored on the row; the poster is the source's own
    absolute image URL, handed through untouched. The backend never holds the image's bytes and
    never rewrites the address to one of our hosts. No image means ``poster: null``.
    """
    for row in rows:
        text = row.get("description")
        row["description"] = text if isinstance(text, str) else ""
        image = row.get("poster_url") or row.get("thumb_url")
        row["poster"] = image if isinstance(image, str) and image else None


def _content_item(row: Mapping[str, object]) -> ContentItem:
    """Rebuild the adapter's value object from the stored row, without trusting extra columns."""
    return ContentItem(
        source=str(row["source"]),
        source_id=str(row["source_id"]),
        title=str(row["title"]),
        series_title=str(row["series_title"]),
        category=str(row["category"] or ""),
        page_path=str(row["page_path"] or ""),
        data_target=str(row["data_target"] or ""),
        episode_no=row["episode_no"] if isinstance(row["episode_no"], int) else None,
        episode_label=row["episode_label"] if isinstance(row["episode_label"], str) else None,
        thumb_url=row["thumb_url"] if isinstance(row["thumb_url"], str) else None,
        published_hint=row["published_hint"] if isinstance(row["published_hint"], str) else None,
    )


def _sources_report(
    hosts: HostResolver | None,
    adapters: Mapping[str, SourceAdapter],
    storage: Storage,
) -> dict:
    """Where every source answers right now — read from memory or the file, never guessed.

    A source whose front moves is addressed by discovery: the address shown is the one this process
    proved last (memory) or the one it proved before the restart (the SQLite file). A platform with
    one canonical address shows its own. Nothing here triggers a search: the health check stays
    cheap and offline, and an address is only ever reported after a live page proved it.
    """
    entries: list[dict] = []
    known = hosts.known() if hosts is not None else {}
    statistics = hosts.statistics() if hosts is not None else {}
    for name, adapter in sorted(adapters.items()):
        if getattr(adapter, "platform_url", ""):
            entries.append(
                {
                    "name": name,
                    "display_name": _label(adapter),
                    "origin": getattr(adapter, "origin", "research"),
                    "enabled": adapter.enabled,
                    "address": adapter.platform_url,
                    "address_from": "platform",
                    "last_proved_at": None,
                }
            )
            continue
        remembered = storage.source_host(name)
        if name in known:
            address, origin, proved_at = known[name], "discovery", None
        elif remembered is not None:
            # A retired address is a lead, not a current one: the page test has to prove it again.
            address = remembered[0]
            origin = "lead" if remembered[2] is not None else "database"
            proved_at = _iso(remembered[1])
        else:
            address, origin, proved_at = None, None, None
        rule = hosts.rules.get(name) if hosts is not None else None
        entries.append(
            {
                "name": name,
                "display_name": _label(adapter),
                "origin": getattr(adapter, "origin", "research"),
                "enabled": adapter.enabled,
                "address": address,
                "address_from": origin,
                "last_proved_at": proved_at,
                "queries": list(rule.queries) if rule else [],
                "probe": rule.probe if rule else "",
            }
        )
    return {"sources": entries, "discovery": statistics}


def _method(
    stream: ResolvedStream,
    name: str | None = None,
    *,
    relaxed_tls: bool = False,
    label: str | None = None,
) -> dict:
    """One way to play an item, in the one shape every stream uses — DRM or not.

    A method that reaches the player through a proxy carries the named route in ``proxy``; the name
    is what the client reports back when that route does not play, so the service can tell which
    address it has already offered. ``label`` is the stable name the client echoes back; it is
    explicit for every method so a relay and a proxy route can never be confused.
    """
    proxy = dict(stream.proxy) if stream.proxy else None
    if proxy is not None:
        proxy["name"] = name or ""
    if stream.drm:
        kind = "drm"
    elif proxy is not None:
        kind = "proxy"
    else:
        kind = "direct"
    return {
        "kind": kind,
        "label": label or (f"proxy:{name}" if proxy is not None and name else kind),
        "url": stream.url,
        "headers": dict(stream.headers),
        "expires_at": _iso(stream.expires_at) if stream.expires_at else None,
        "is_direct": stream.is_direct,
        "via": stream.via,
        "proxy": proxy,
        "tls": {"verify": False} if relaxed_tls else None,
        "drm": dict(stream.drm) if stream.drm else None,
        "subtitles": [asdict(subtitle) for subtitle in stream.subtitles],
    }


def _expiry(stream: ResolvedStream, grant: RelayGrant) -> str:
    moment = grant.expires_at
    if stream.expires_at is not None and stream.expires_at < moment:
        moment = stream.expires_at
    return _iso(moment)


def _tunnel_available(vpn: object, host: str | None = None) -> bool:
    """Whether the VPN rung can be offered, without dialling it during the answer.

    A handshake is seconds of work, and the click may not spend them before its first method: the
    rung is named last and the relay brings the tunnel up for the first segment, inside the player's
    own start window (§9.2b.1, §9.2b.4). A rung with no profile at all is absent, never an error the
    user has to read. The host is handed to the selection so the tunnel that already carried *this*
    media host is the one dialled first (§9.2b.2).
    """
    if getattr(vpn, "up", False):
        return True
    can_dial = getattr(vpn, "can_dial", None)
    if can_dial is None:
        return False
    try:
        return bool(can_dial(host))
    except Exception:  # noqa: BLE001 - a rung that cannot be judged is a missing rung
        return False


def _operator_profile(vpn: object) -> bool:
    """Whether the operator put a profile of their own in the secrets directory (§13)."""
    profiles = getattr(vpn, "profiles", None)
    if profiles is None:
        return False
    try:
        return bool(profiles())
    except Exception:  # noqa: BLE001 - an unreadable directory is no profile
        return False


def _vpn_proposals(vpn: object, host: str | None) -> list[dict]:
    """The pool's ranked endpoints as ways to play, in the order the pool fixed (§9.2b.2)."""
    proposals = getattr(vpn, "proposals", None)
    if proposals is None:
        return []
    try:
        found = proposals(host)
    except Exception:  # noqa: BLE001 - a rung that cannot rank is a rung with nothing to name
        return []
    return [item for item in found if isinstance(item, Mapping) and item.get("endpoint")]


def _vpn_label(proposal: Mapping[str, object]) -> str:
    """A tunnel way's stable name: the country it leaves from and a digest of the endpoint.

    The label is what the client echoes back when a way does not play, so it must tell two tunnels
    of the same country apart — and it must not carry the address, which is a credential's class
    and never part of an answer (§9.2b.8, §13).
    """
    country = str(proposal.get("country") or "").strip().upper() or "??"
    endpoint = str(proposal.get("endpoint") or "")
    digest = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:8]
    return f"relay-vpn:{country}:{digest}"


def _relay_method(
    engine: RelayEngine,
    stream: ResolvedStream,
    *,
    source: str,
    item_id: str,
    route: str | None,
    via: str,
    kind: str,
    base_url: str,
    client: str,
    relaxed_tls: bool,
    vpn: bool = False,
    endpoint: str | None = None,
    egress: dict | None = None,
) -> dict:
    """One relay way to play: a capability URL the client fetches, fed by our own egress.

    The token is minted here, bound to this item, this method and this client. A manifest is
    rewritten by the relay so every segment, key and subtitle comes back through us; a DRM licence
    address is rewritten the same way, so a blocked licence host is reached through the relay too.

    A tunnel way may name the discovered endpoint it promises: the egress country travels as data
    (§9.3), the address stays in the grant and is never written into the answer.
    """
    license_url = ""
    if stream.drm and isinstance(stream.drm.get("license_url"), str):
        candidate = stream.drm["license_url"]
        if candidate.startswith(("http://", "https://")):
            license_url = candidate
    subtitle_urls = [
        subtitle.url
        for subtitle in stream.subtitles
        if subtitle.url.startswith(("http://", "https://"))
    ]
    grant = engine.mint(
        source=source,
        item_id=item_id,
        method=kind,
        url=stream.url,
        headers=stream.headers,
        route=route,
        verify_tls=not relaxed_tls,
        client=client,
        extra_urls=tuple([license_url, *subtitle_urls]),
        vpn=vpn,
        endpoint=endpoint,
    )
    base = f"{base_url}/v1/relay/{grant.token}"
    drm = None
    if stream.drm:
        drm = dict(stream.drm)
        if license_url:
            drm["license_url"] = f"{base}/{encode_target(license_url)}"
    subtitles = [
        (
            {"lang": subtitle.lang, "url": f"{base}/{encode_target(subtitle.url)}"}
            if subtitle.url.startswith(("http://", "https://"))
            else asdict(subtitle)
        )
        for subtitle in stream.subtitles
    ]
    return {
        "kind": kind,
        "label": via,
        "url": base,
        "headers": {},
        "expires_at": _expiry(stream, grant),
        "is_direct": False,
        "via": via,
        "proxy": None,
        "egress": dict(egress) if egress else None,
        "tls": {"verify": False} if relaxed_tls else None,
        "drm": drm,
        "subtitles": subtitles,
        "relay_token": grant.token,
        "relay_base": base,
    }


def _attempt_of(label: str) -> dict:
    """One attempted route as the trace names it: its rung and egress country, never its address.

    §9.2b.8 and §9.2b.9: an attempt is told apart by the rung it belonged to and, for a tunnel, the
    country it left from. The address after the label is runtime data and never part of an answer.
    """
    rung = _rung_of(label)
    if rung.startswith("relay-vpn:"):
        country = rung.split(":", 1)[1].strip()
        return {"rung": "relay-vpn", "country": country or None, "outcome": "failed"}
    return {"rung": rung, "outcome": "failed"}


def _attempts_of(labels: Iterable[str]) -> list[dict]:
    """The attempt trace of a click, in the order the ways were tried, with no address in it."""
    trace: list[dict] = []
    for label in labels:
        text = str(label or "").strip()
        if text:
            trace.append(_attempt_of(text))
    return trace


def _resolve_payload(methods: list[dict], attempts: list[dict] | None = None) -> dict:
    """The resolve answer: the ordered ways to play this item, first one also at the top level.

    ``methods`` is the contract: the client plays the first and takes the next one when it fails.
    ``trace.attempts`` is the other half of the contract (§9.3): the ways already reported dead
    for this click, distilled to their rung and egress country — empty on a fresh click. The flat
    keys repeat the first method so a client that only knows the older answer keeps playing until
    it has been updated; they carry nothing the list does not.
    """
    first = methods[0]
    return {
        **first,
        "subtitles": first["subtitles"],
        "methods": methods,
        "trace": {"attempts": list(attempts or [])},
    }


def _route_label(route) -> str:
    """A route as the client names it back to us: the label alone would not say which address."""
    return f"proxy:{route.label} {route.address}" if route.address else "direct"


def _address_in_label(label: str) -> str:
    """The proxy address inside a route label, or nothing when the label names no proxy.

    Two shapes are understood: ``proxy:<address>`` from an older client and the relay's own
    ``relay-proxy:<route kind> <address>``. Only the address is returned, because the pool learns
    a strike against the address, never against the name a route happened to carry.
    """
    _, _, rest = (label or "").partition(":")
    rest = rest.strip()
    if " " in rest:
        rest = rest.rsplit(" ", 1)[-1]
    host, _, port = rest.rpartition(":")
    return rest if host and port.isdigit() else ""


def _alternative_parts(stream: ResolvedStream) -> tuple[str, str]:
    """A source-offered alternative's kind and stable digest for its ladder label.

    Every alternative kind (manifest flavour, rendition, mirror, player endpoint, IPv6, TLS name)
    travels through the same path; only the kind word in its label differs, and the digest keeps
    two alternatives of the same kind distinguishable without carrying their address in a trace.
    """
    via = str(stream.via or "")
    _, _, kind = via.partition(":")
    kind = kind.strip().lower()
    if not kind.isalnum():
        kind = "media"
    digest = hashlib.sha256(stream.url.encode("utf-8")).hexdigest()[:8]
    return kind, digest


def _label_of(method: Mapping[str, object]) -> str:
    """A way to play as the client names it back: its explicit label, or the legacy proxy name."""
    explicit = method.get("label")
    if isinstance(explicit, str) and explicit:
        return explicit
    proxy = method.get("proxy")
    name = proxy.get("name") if isinstance(proxy, Mapping) else None
    if isinstance(name, str) and name:
        return f"proxy:{name}"
    return str(method.get("kind") or "")


class MethodMemory:
    """Which routes a player has already reported dead, per item, for a short window.

    The pool's own strikes need several failures before a proxy steps aside, but a user only says
    once that a route did not play: what came back from the player is skipped here, on the next
    resolve as well, so pressing play again cannot be handed the same dead address.
    """

    def __init__(self, ttl_seconds: int = 900, *, limit: int = 2048) -> None:
        self.ttl_seconds = max(0, ttl_seconds)
        self.limit = limit
        self._entries: dict[tuple[str, str], dict[str, float]] = {}
        self._lock = threading.Lock()

    def add(self, key: tuple[str, str], label: str) -> None:
        if not label or self.ttl_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            for stored_key, labels in list(self._entries.items()):
                fresh = {name: until for name, until in labels.items() if until > now}
                if fresh:
                    self._entries[stored_key] = fresh
                else:
                    self._entries.pop(stored_key, None)
            if len(self._entries) >= self.limit and key not in self._entries:
                oldest = min(self._entries, key=lambda item: max(self._entries[item].values()))
                self._entries.pop(oldest, None)
            labels = self._entries.setdefault(key, {})
            labels[label] = now + self.ttl_seconds

    def labels(self, key: tuple[str, str]) -> list[str]:
        """The labels reported dead for this item, in the order the player reported them."""
        now = time.monotonic()
        with self._lock:
            labels = self._entries.get(key) or {}
            return [name for name, until in labels.items() if until > now]


class LadderDiagnostics:
    """A distilled record of the clicks whose ladder ran out (§9.2b.9).

    A refusal is the most informative moment in the whole engine — something answered, and what it
    answered is the difference between a geo-block, a 403, an origin whose own CDN is switched off
    and a pool that simply found nothing. Until now that answer lived only in the refusal body the
    player received; an operator reading the logs of a spent click saw nothing at all.

    What an entry may carry is bounded by §9.2b.8: the source and item, the host the media lived on,
    how many ways were tried, the *rung* each belonged to and the egress country — never a proxy
    address, never a VPN endpoint, never a token, never a relay capability. A rung's class is the
    most a diagnostic is allowed to say about a route, and the country is the only egress detail
    §9.2b.9 asks for.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count = 0
        self._last: dict[str, object] | None = None
        self._rungs: dict[str, int] = {}

    def record(
        self,
        *,
        source: str,
        item: str,
        host: str,
        tried: list[str] | set[str],
        reason: str | None,
    ) -> dict[str, object]:
        """Note one exhausted ladder and return the entry, so the caller can log the same facts."""
        rungs: dict[str, int] = {}
        for label in tried:
            rung = _rung_of(str(label))
            rungs[rung] = rungs.get(rung, 0) + 1
        entry: dict[str, object] = {
            "at": datetime.now(UTC).replace(microsecond=0).isoformat(),
            "source": source,
            "item": item,
            "host": host,
            "tried": len(tried),
            "rungs": rungs,
            "reason": _without_addresses(redact(reason)) if reason else None,
        }
        with self._lock:
            self._count += 1
            self._last = entry
            for rung, times in rungs.items():
                self._rungs[rung] = self._rungs.get(rung, 0) + times
            # Nothing per click is kept beyond the last entry: the counters answer "how often", the
            # last entry answers "what did the source say", and neither grows with traffic.
        return entry

    def stats(self) -> dict[str, object]:
        """The counters, and the last exhausted click, as data an operator can read (§9.2b.8)."""
        with self._lock:
            return {
                "count": self._count,
                "rungs": dict(self._rungs),
                "last": dict(self._last) if self._last is not None else None,
            }


_ADDRESS = re.compile(
    r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b"
    r"|\b(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}:\d{1,5}\b"
)


def _without_addresses(text: str) -> str:
    """A route's verdict with any address taken out of it (§9.2b.8).

    The router names the route that answered — ``pool 203.0.113.9:8080: HTTP 403 ...`` — because
    that is useful while a click is being decided. ``/v1/health``, ``/v1/stats`` and every answer
    handed to a client may never carry an endpoint address, so the diagnostic keeps the source's
    words and drops the address.
    """
    return _ADDRESS.sub("<route>", text)


def _rung_of(label: str) -> str:
    """Which rung a method label belongs to, with no address and no token in it (§9.2b.8).

    Labels are the client's own names for a way to play — ``relay-proxy:pool 203.0.113.9:8080``,
    ``relay-vpn:KR:1a2b3c``, ``direct``. The address after the kind is runtime data (§13.3), so a
    diagnostic reduces it to the kind; the country of a VPN rung is what §9.2b.9 asks to keep.
    """
    head, _, rest = str(label).partition(":")
    head = head.strip().lower()
    if head == "relay-proxy":
        # ``relay-proxy:pool 203.0.113.9:8080`` — the word before the address says what kind of
        # route it was (pool, sticky, static). Only a word is kept: an address must never survive
        # as if it were the kind, so anything that is not a plain name is dropped.
        kind = rest.strip().split(" ", 1)[0].split(":", 1)[0].strip().lower()
        if kind.isalpha():
            return f"relay-proxy:{kind}"
        return "relay-proxy"
    if head == "relay-vpn":
        country = rest.strip().split(":", 1)[0].strip().upper()
        return f"relay-vpn:{country}" if country else "relay-vpn"
    if head == "relay-alt":
        kind = rest.strip().split(":", 1)[0].strip().lower()
        return f"relay-alt:{kind}" if kind.isalpha() else "relay-alt"
    if head == "alt":
        kind = rest.strip().split(":", 1)[0].strip().lower()
        return f"alt:{kind}" if kind.isalpha() else "alt"
    return head or "?"


class ResolveCache:
    """Short-lived, bounded cache so pressing play twice in a row costs one request."""

    def __init__(self, ttl_seconds: int, *, limit: int = 512) -> None:
        self.ttl_seconds = ttl_seconds
        self.limit = limit
        self._entries: dict[tuple[str, str], tuple[float, ResolvedStream]] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> ResolvedStream | None:
        if self.ttl_seconds <= 0:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, stream = entry
            if now - stored_at > self.ttl_seconds:
                self._entries.pop(key, None)
                return None
            return stream

    def put(self, key: tuple[str, str], stream: ResolvedStream) -> None:
        if self.ttl_seconds <= 0:
            return
        with self._lock:
            if len(self._entries) >= self.limit:
                oldest = min(self._entries, key=lambda item: self._entries[item][0])
                self._entries.pop(oldest, None)
            self._entries[key] = (time.monotonic(), stream)


def create_app(
    settings: Settings,
    storage: Storage,
    adapters: Mapping[str, SourceAdapter],
    client: HttpClient,
    poller: Poller,
    router: ProxyRouter | None = None,
    relay: RelayEngine | None = None,
    vpn: object | None = None,
    *,
    hosts: HostResolver | None = None,
    credentials=None,
    auth_service: AuthService | None = None,
) -> FastAPI:
    app = FastAPI(
        title="krstream",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    authenticator = auth_service or AuthService(storage, session_hours=settings.session_hours)
    # Idempotent: the first boot creates the administrator named in the environment, later boots
    # leave the account store alone. A misconfigured bootstrap fails the boot, loudly.
    authenticator.ensure_admin(settings.admin_username, settings.admin_password)
    app.state.auth = authenticator
    trusted_networks = networks(settings.trusted_proxies)
    # Counters, never payloads: how often the two access rules answered, so health can report them
    # without naming a caller or a host (§16.5).
    app.state.public_password_refusals = 0
    app.state.public_web_refusals = 0

    @app.middleware("http")
    async def public_surface(request: Request, call_next):
        """Hide the operator interface from the public entry, before any handler runs (§16.4).

        A public request for a ``/web`` path is answered 404 — not 403: the public surface does not
        confirm that an interface exists — with no form, no redirect and no cookie. The decision is
        ours, from the request itself; the proxy's own rules are irrelevant to it.
        """
        info = caller(request, trusted_networks)
        request.state.caller = info
        path = request.url.path
        if info.public and (path == "/web" or path.startswith("/web/")):
            app.state.public_web_refusals += 1
            # Logged redacted like every other log line (§16.4): the route we refused, no caller.
            LOGGER.info("public entry: refused a web-interface request for %s with 404", path)
            return PlainTextResponse("Not Found", status_code=404)
        return await call_next(request)

    app.include_router(build_web(authenticator, settings))
    started = time.monotonic()
    resolve_cache = ResolveCache(settings.resolve_cache_seconds)

    failed_routes = MethodMemory(settings.resolve_cache_seconds or 900)
    ladders = LadderDiagnostics()

    def routes_for(host: str, avoid: set[str] | list[str] | None = None) -> list[Route]:
        """The ladder worth offering for this host, in order, without the routes already dead."""
        if router is None:
            return [Route("direct")] if "direct" not in (avoid or set()) else []
        skip = avoid or set()
        return [route for route in router.plan(host) if _route_label(route) not in skip]

    def handed_for(host: str, avoid: set[str] | list[str] | None = None) -> list[Route]:
        """The routes that may actually be named to a client for this host (§9.2b.1).

        Unlike the probe plan, a ranked pool candidate with no recent proof for this exact host is
        not handed: the probe in ``ways_to_play`` is what may prove one route now, and the pool's
        host memory is what may name the others. This keeps escalation deterministic and stops a
        fresh resolve from starting the player on a dead candidate answering 5XX.
        """
        if router is None:
            return [Route("direct")] if "direct" not in (avoid or set()) else []
        skip = avoid or set()
        handed = getattr(router, "handed", None)
        source = handed(host) if callable(handed) else router.plan(host)
        return [route for route in source if _route_label(route) not in skip]

    def ways_to_play(
        stream: ResolvedStream,
        key: tuple[str, str],
        *,
        base_url: str = "",
        client: str = "",
    ) -> list[dict]:
        """Every way this item can be played, in the ladder's order (§9.2b).

        Direct first, then the relay on our own egress, then the relay through the proved proxy and
        the rest of the ranked pool. The client never runs a proxy: every route that is not direct
        is a relay sub-path, so a blocked segment host is reached exactly like a blocked manifest
        host. DRM and non-DRM differ only by the ``drm`` block a method carries. A way the player
        already reported dead for this item is not offered again.
        """
        host = urlsplit(stream.url).netloc
        avoid = failed_routes.labels(key)
        # One click has a depth (§9.2b.1). The pool names many addresses, and a host that refuses
        # every one of them answers the next with the same ``403`` just as fast: handing the player
        # another unproven address for ever is one answer in a loop, not an escalation, and it keeps
        # rung (i) — the same title on another enabled source — from ever being asked. Every rung up
        # to this many is offered; past it the answer is the carrier, then the trace of what was
        # tried. Zero means the ladder is never cut short.
        depth = settings.ladder_depth
        remaining = max(depth - len(avoid), 0) if depth > 0 else None
        if remaining == 0:
            return []
        # The same address under another name is the same failing way: a route that was reported
        # dead for this item is skipped by address, not only by the label it happened to carry.
        dead = {address for label in avoid if (address := _address_in_label(label))}
        # The probe comes before the plan, because what it learns changes the plan: a source that
        # refuses this network is not offered directly any more, and a certificate this box will
        # not verify becomes a fact every method carries.
        proven = (
            router.handoff(host, stream.url, stream.headers)
            if router is not None and stream.is_direct
            else None
        )
        relaxed = bool(router is not None and router.tls_relaxed(host))

        if relay is None:
            # No relay configured: the older hand-off, kept for a deployment that switched it off.
            if not stream.is_direct:
                return [_method(stream, relaxed_tls=relaxed)]
            if router is not None and proven is None:
                return []
            plan = [route for route in routes_for(host, avoid) if route.address not in dead]
            if proven is not None and _route_label(proven) not in avoid:
                plan = [proven, *(route for route in plan if route.address != proven.address)]
            methods = []
            for route in plan:
                if route.address is None:
                    methods.append(_method(stream, relaxed_tls=relaxed))
                    continue
                hint = route.hint()
                if hint is None:
                    continue
                handed = replace(stream, proxy=hint, via=f"proxy:{route.label}")
                methods.append(_method(handed, route.describe(), relaxed_tls=relaxed))
            for alternative in getattr(stream, "alternatives", ()) or ():
                if not alternative.url or alternative.url == stream.url:
                    continue
                kind, digest = _alternative_parts(alternative)
                label = f"alt:{kind}:{digest}"
                if label in avoid:
                    continue
                methods.append(
                    _method(replace(alternative, via=label), relaxed_tls=relaxed, label=label)
                )
            return methods or [_method(stream, relaxed_tls=relaxed)]

        methods: list[dict] = []
        seen: set[str] = set()

        def add(method: dict) -> None:
            label = _label_of(method)
            if label in seen:
                return
            seen.add(label)
            methods.append(method)

        full_plan = router.plan(host) if router is not None else [Route("direct")]
        own_egress = any(route.address is None for route in full_plan)
        plan = handed_for(host, avoid)
        # (a)/(b) direct, with the metadata the stream needs. A source that already answered with
        # somebody else's address is still offered as it was published; the relay follows as the
        # path that can manufacture a route when that address is blocked from the client.
        direct_ready = not stream.is_direct or (own_egress and "direct" not in avoid)
        if direct_ready:
            add(_method(stream, relaxed_tls=relaxed, label="direct"))

        # (c) relay direct: our own egress, the last resort before a third-party one. It is offered
        # only while our own address is still a route this host answers: the finder's own probe
        # records a refusal per host, and handing a 403 to the player first spends the start window
        # before the proxy rung that works gets its turn (§9.2b.2). The direct route the player
        # reported dead is filtered out of `plan`, but our egress is judged from the unfiltered
        # plan: a direct route that starved under the player is exactly why the relay's fan-out is
        # the next rung and must not disappear with it.
        if "relay" not in avoid and own_egress:
            add(
                _relay_method(
                    relay,
                    stream,
                    source=key[0],
                    item_id=key[1],
                    route=None,
                    via="relay",
                    kind="relay",
                    base_url=base_url,
                    client=client,
                    relaxed_tls=relaxed,
                )
            )

        # (d)/(e) the proxy pool: proved first, then the ranking. The client is never told to run a
        # proxy; it is told to fetch the relay, and the relay goes out through the route.
        plan = [route for route in plan if route.address not in dead]
        if proven is not None and _route_label(proven) not in avoid:
            plan = [proven, *(route for route in plan if route.address != proven.address)]
        for route in plan:
            if route.address is None or route.address in dead:
                continue
            label = f"relay-proxy:{route.describe()}"
            if label in avoid:
                continue
            add(
                _relay_method(
                    relay,
                    stream,
                    source=key[0],
                    item_id=key[1],
                    route=route.proxy,
                    via=label,
                    kind="relay-proxy",
                    base_url=base_url,
                    client=client,
                    relaxed_tls=relaxed,
                )
            )

        # (f) relay through the in-container VPN: the last rung that can still manufacture a route,
        # used when the pool has nothing that answers this host. The tunnel is started on demand and
        # reports degraded rather than leaking when it cannot come up (§9.2b.4).
        #
        # The rung is not one endpoint. A tunnel exit answers *somewhere* and is refused elsewhere —
        # the media host decides by the region the request leaves from — so each ranked endpoint the
        # pool holds is its own way to play, in the pool's order (proved for this host first, then a
        # country the host answers, then the fastest), and the player walks them exactly as it walks
        # the proxy pool (§9.2b.1, §9.2b.2). A tunnel that came up for a different country is no
        # answer at all.
        if vpn is not None and getattr(vpn, "enabled", False):
            host = urlsplit(stream.url).netloc
            proposals = _vpn_proposals(vpn, host)
            # An operator's own profile has no country to rank and no endpoint to name, and it comes
            # first by design (§13); a standing tunnel the pool no longer ranks is the last way to
            # reach bytes when nothing can be named at all.
            operator = _operator_profile(vpn)
            if (
                "relay-vpn" not in avoid
                and (operator or (not proposals and getattr(vpn, "up", False)))
                and _tunnel_available(vpn, host)
            ):
                add(
                    _relay_method(
                        relay,
                        stream,
                        source=key[0],
                        item_id=key[1],
                        route=None,
                        via="relay-vpn",
                        kind="relay-vpn",
                        base_url=base_url,
                        client=client,
                        relaxed_tls=relaxed,
                        vpn=True,
                    )
                )
            for proposal in proposals:
                label = _vpn_label(proposal)
                if label in avoid:
                    continue
                add(
                    _relay_method(
                        relay,
                        stream,
                        source=key[0],
                        item_id=key[1],
                        route=None,
                        via=label,
                        kind="relay-vpn",
                        base_url=base_url,
                        client=client,
                        relaxed_tls=relaxed,
                        vpn=True,
                        endpoint=proposal["endpoint"],
                        egress={"country": proposal.get("country"), "asn": None},
                    )
                )

        # (h) alternative transports the source itself offered for this item: another manifest
        # flavour, rendition, mirror host, player endpoint, address family or TLS name. One path
        # for every kind and every stream — no DRM branch, no fixed proxy, no per-source flag.
        for alternative in getattr(stream, "alternatives", ()) or ():
            if not alternative.url or alternative.url == stream.url:
                continue
            kind, digest = _alternative_parts(alternative)
            alt_host = urlsplit(alternative.url).netloc
            alt_plan = router.plan(alt_host) if router is not None else [Route("direct")]
            alt_own_egress = any(route.address is None for route in alt_plan)
            direct_label = f"alt:{kind}:{digest}"
            if (
                alternative.is_direct
                and alt_own_egress
                and direct_label not in avoid
                and direct_label not in seen
            ):
                add(
                    _method(
                        replace(alternative, via=direct_label),
                        relaxed_tls=relaxed,
                        label=direct_label,
                    )
                )
            relay_label = f"relay-alt:{kind}:{digest}"
            if (
                relay is not None
                and alt_own_egress
                and relay_label not in avoid
                and relay_label not in seen
            ):
                add(
                    _relay_method(
                        relay,
                        alternative,
                        source=key[0],
                        item_id=key[1],
                        route=None,
                        via=relay_label,
                        kind="relay-alt",
                        base_url=base_url,
                        client=client,
                        relaxed_tls=relaxed,
                    )
                )
        return methods if remaining is None else methods[:remaining]

    def last_resort(
        item: Mapping[str, object],
        key: tuple[str, str],
        *,
        base_url: str,
        client: str,
        avoid: set[str],
        attempts: list[dict] | None = None,
    ) -> dict | None:
        """The same title on another enabled source: rung (i) of the ladder (§9.2b.1).

        A source whose whole media account is switched off cannot be repaired by a route, and the
        ladder says so only after its own rungs are spent. What remains is the same title elsewhere:
        another enabled source that carries the series is asked for the counterpart episode — the
        same episode number when both number it, else the one released the same day, else its newest
        — and that source's own ladder answers the click. What plays stays attributed to the source
        that plays it, and the answer names it so the client can say so.
        """
        title_key = match_key(str(item.get("series_title") or item.get("title") or ""))
        if not title_key:
            return None
        carriers = storage.carriers().get(title_key, [])
        episode_no = item.get("episode_no")
        released = str(item.get("published_at") or "")[:10]
        for carrier in carriers:
            other = str(carrier.get("source") or "")
            adapter = adapters.get(other)
            # A source the service does not feed cannot play, and one this click was already
            # rescued from is not offered back to it.
            if not other or other in avoid or adapter is None:
                continue
            if not getattr(adapter, "enabled", False):
                continue
            episodes = storage.episodes(other, str(carrier.get("series_id") or ""))
            chosen = _counterpart_episode(episodes, episode_no, released)
            if chosen is None:
                continue
            row = storage.find_item(other, str(chosen.get("source_id") or ""))
            if row is None:
                continue
            try:
                stream = adapter.resolve(_content_item(row))
            except Exception as error:  # noqa: BLE001 - a carrier that cannot answer is skipped
                LOGGER.info("last resort: %s did not answer (%s)", other, redact(str(error)))
                continue
            other_key = (other, str(row.get("source_id") or ""))
            resolve_cache.put(other_key, stream)
            methods = ways_to_play(stream, other_key, base_url=base_url, client=client)
            if not methods:
                continue
            LOGGER.info(
                "last resort: %s (%s) answers for %s (%s)", other, other_key[1], key[0], key[1]
            )
            return {
                "source": other,
                "id": other_key[1],
                "source_name": _label(adapter),
                "reason": "this source's own ladder is spent",
                **_resolve_payload(methods, attempts),
            }
        return None

    def answer(
        stream: ResolvedStream,
        key: tuple[str, str],
        *,
        base_url: str = "",
        client: str = "",
        retried: bool = False,
    ) -> dict:
        """The click's answer, or an honest refusal when nothing can carry the item right now.

        A client that is handed no way to play asks again, which is the only useful thing it can do:
        the pool's discovery keeps refilling the ladder in the background, so a later click can be
        answered where this one could not.

        A source that hands out one of several players can also hand out one that no longer exists.
        When the ladder is empty for the address at hand, the item is asked of the source once more
        before the click is refused: a different media address is rung (h) of the ladder — another
        player endpoint of the same item — and it is offered when the first one is exhausted.
        """
        attempts = _attempts_of(failed_routes.labels(key))
        methods = ways_to_play(stream, key, base_url=base_url, client=client)
        if not methods and not retried:
            adapter = adapters.get(key[0])
            item = storage.find_item(*key)
            if adapter is not None and item is not None:
                try:
                    fresh = adapter.resolve(_content_item(item))
                except Exception:  # noqa: BLE001 - a second answer is a bonus, never the click
                    fresh = None
                if fresh is not None and fresh.url != stream.url:
                    resolve_cache.put(key, fresh)
                    return answer(fresh, key, base_url=base_url, client=client, retried=True)
        if not methods:
            # The refusal carries what the source itself answered when it was probed, when that is
            # what happened: a lane whose CDN will not serve this network is a different fact from
            # a pool that has not found a route yet, and the operator reads the difference here.
            reason = router.refusal(urlsplit(stream.url).netloc) if router is not None else None
            detail = "no route can carry this item right now"
            if reason:
                detail = f"{detail} ({_without_addresses(redact(reason))})"
            # §9.2b.9: a spent ladder is diagnosed, not hidden. The entry keeps the host, the rungs
            # that were tried and the source's own answer, never an address (§9.2b.8).
            entry = ladders.record(
                source=key[0],
                item=key[1],
                host=urlsplit(stream.url).netloc,
                tried=failed_routes.labels(key),
                reason=reason,
            )
            LOGGER.info(
                "ladder spent for %s/%s on %s: %s (tried %s: %s)",
                key[0],
                key[1],
                entry["host"],
                entry["reason"] or "no route",
                entry["tried"],
                ",".join(sorted(entry["rungs"])) or "none",
            )
            item = storage.find_item(*key)
            if item is not None:
                rescued = last_resort(
                    item, key, base_url=base_url, client=client, avoid={key[0]}, attempts=attempts
                )
                if rescued is not None:
                    return rescued
            raise HTTPException(
                status_code=503,
                detail=f"{detail}; retry shortly",
                headers={"Retry-After": "60"},
            )
        return {"source": key[0], "id": key[1], **_resolve_payload(methods, attempts)}

    def _basic_credentials(request: Request) -> tuple[str, str] | None:
        scheme, _, presented = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "basic" or not presented.strip():
            return None
        try:
            decoded = base64.b64decode(presented.strip(), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None
        username, separator, given = decoded.partition(":")
        return (username, given) if separator else None

    def require_auth(request: Request) -> dict:
        """Identify the caller by an API key on every path, or a password on the LAN/VPN only.

        A key may arrive as ``X-Api-Key`` or as a bearer token, so both the documented header and
        the older bearer habit work, from the LAN, a VPN or the public entry alike. A password
        arrives as HTTP Basic and is accepted only when the request came from a private or
        loopback address on a direct connection: a request that arrived through the public entry is
        refused before the secret is verified, with a reason that names the internet credential
        (§16.2). A browser session belongs to the LAN-only web interface, so it is not accepted on
        a public request either.
        """
        info = getattr(request.state, "caller", None)
        if not isinstance(info, Caller):
            info = caller(request, trusted_networks)
            request.state.caller = info
        headerkey = request.headers.get("X-Api-Key", "").strip()
        authorization = request.headers.get("Authorization", "")
        scheme, _, presented = authorization.partition(" ")
        failure: AuthError | None = None
        try:
            if headerkey:
                return authenticator.api_key_user(headerkey)
            if scheme.lower() == "bearer" and presented.strip():
                return authenticator.api_key_user(presented.strip())
            basic = _basic_credentials(request)
            if basic is not None:
                if info.public:
                    app.state.public_password_refusals += 1
                    # Refused before the secret is touched, and logged without it (§16.2).
                    LOGGER.info(
                        "public entry: refused a username+password attempt on %s before "
                        "verification: the internet credential is an API key",
                        request.url.path,
                    )
                    raise HTTPException(
                        status_code=403,
                        detail=(
                            "username + password is a LAN-only credential; use an API key "
                            "(X-Api-Key) over the internet"
                        ),
                    )
                return authenticator.password_user(*basic)
            session = request.cookies.get(SESSION_COOKIE, "")
            if session and not info.public:
                user = authenticator.session_user(session)
                if user is not None:
                    return user
                # A stale cookie is not a credential either: fall through to the 401.
        except AuthError as error:
            failure = error
        if failure is not None and failure.reason in ("awaiting-approval", "disabled"):
            raise HTTPException(status_code=403, detail=failure.reason)
        raise HTTPException(
            status_code=401,
            detail="use an API key (X-Api-Key) or HTTP Basic credentials",
            headers={"WWW-Authenticate": 'Basic realm="krstream"'},
        )

    guard = [Depends(require_auth)]

    # -- health -------------------------------------------------------------

    @app.get("/v1/health", dependencies=guard)
    def health(request: Request) -> JSONResponse:
        report = storage.stats()
        rows = {row["name"]: row for row in report["adapters"]}
        entries = []
        degraded = False
        for name, adapter in sorted(adapters.items()):
            row = rows.get(name, {})
            breaker = poller.breaker_state(adapter)
            error = redact(row.get("last_error"))
            if error or breaker != "closed":
                degraded = True
            entries.append(
                {
                    "name": name,
                    "enabled": bool(row.get("enabled", 1)),
                    "last_poll_at": row.get("last_poll_at"),
                    "last_ok_at": row.get("last_ok_at"),
                    "last_error": error,
                    "breaker_state": breaker,
                }
            )
        if not entries:
            degraded = True
        payload = {
            "status": "degraded" if degraded else "ok",
            "service": "krstream",
            "version": __version__,
            "uptime_seconds": int(time.monotonic() - started),
            "items": report["items"],
            "series": report["series"],
            "newest_first_seen": report["newest_first_seen"],
            "adapters": entries,
        }
        if router is not None:
            pool = router.stats()["pool"]
            payload["media_router"] = {
                "enabled": router.enabled,
                "pool": pool["usable"],
                "pool_size": pool["pool"],
                "banned": pool["banned"],
                "blacklisted": pool["blacklisted"],
                "last_discovery_at": pool["last_discovery_at"],
            }
        if relay is not None:
            # Capabilities, slots and bytes passed — never a token, never an upstream address.
            payload["relay"] = relay.stats()
        if vpn is not None:
            # State and counters only: never a profile name, a key or an endpoint (§9.2b.8).
            payload["vpn"] = vpn.stats()
        info = getattr(request.state, "caller", None)
        if not isinstance(info, Caller):
            info = caller(request, trusted_networks)
        payload["entry_point"] = {
            "url": info.entry_point,
            "proxied": info.proxied,
            "public": info.public,
        }
        payload["access"] = {
            "password_refused_public": int(app.state.public_password_refusals),
            "web_hidden_public": int(app.state.public_web_refusals),
        }
        payload["sources"] = _sources_report(hosts, adapters, storage)
        if credentials is not None:
            # What a lane needs from the host, whether it was proved, and why it is missing — never
            # the value itself.
            reported = [
                credentials.status(adapter.name, credential)
                for _, adapter in sorted(adapters.items())
                for credential in getattr(adapter, "credential_names", ())
            ]
            payload["credentials"] = reported
            # A proved credential carries no ``error`` key at all, so this reads it as absent: one
            # lane that proved its identifier must not make the health answer itself fail.
            if any(entry.get("error") and not entry["present"] for entry in reported):
                payload["status"] = "degraded"
        return JSONResponse(payload)

    @app.get("/v1/sources", dependencies=guard)
    def sources() -> dict:
        """The enabled sources, by their real names, with where each answers right now.

        The client builds no label of its own: it renders ``display_name`` and the address this
        answer carries, so a rotation changes the menu without a client release.
        """
        report = _sources_report(hosts, adapters, storage)
        return {"sources": report["sources"], "discovery": report["discovery"]}

    # -- catalogue ----------------------------------------------------------

    @app.get("/v1/categories", dependencies=guard)
    def categories(source: str | None = None, kind: str | None = None) -> dict:
        """What each source lists as its own sections right now, grouped by source.

        The rows come from the categories table the last polls wrote — each adapter reads its
        source's navigation live on every poll — so this answer changes when the source changes and
        never carries a list this service made up. A retired section is not offered.
        """
        groups = []
        for name, adapter in sorted(adapters.items()):
            if source and name != source:
                continue
            rows = storage.list_categories(source=name, kind=kind)
            groups.append(
                {
                    "source": name,
                    "display_name": _label(adapter),
                    "categories": [
                        {
                            "key": row["key"],
                            "title": row["title"],
                            "kind": row["kind"],
                            "position": row["position"],
                        }
                        for row in rows
                    ],
                }
            )
        return {"sources": groups}

    @app.get("/v1/series", dependencies=guard)
    def series(
        category: str | None = None,
        source: str | None = None,
        kind: str | None = None,
        sort: str = Query("recent", pattern="^(recent|popular)$"),
        limit: int = Query(200, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> dict:
        rows = storage.list_series(
            category=category,
            source=source,
            sources=tuple(adapters),
            kind=kind,
            sort=sort,
            limit=limit,
            offset=offset,
        )
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="title")
        _metadata(rows)
        return {"kind": kind, "sort": sort, "limit": limit, "offset": offset, "series": rows}

    @app.get("/v1/series/{series_id}/episodes", dependencies=guard)
    def episodes(
        series_id: str,
        source: str | None = None,
    ) -> dict:
        chosen = source
        if chosen is None:
            candidates = storage.series_sources(series_id)
            if len(candidates) > 1:
                raise HTTPException(
                    status_code=409,
                    detail="this id exists in more than one source; pass ?source=",
                )
            if not candidates:
                raise HTTPException(status_code=404, detail="unknown series")
            chosen = candidates[0]
        rows = storage.episodes(chosen, series_id)
        if not rows:
            raise HTTPException(status_code=404, detail="unknown series")
        _metadata(rows)
        return {"source": chosen, "series_id": series_id, "episodes": rows}

    @app.get("/v1/news", dependencies=guard)
    def news(
        since: str | None = None,
        limit: int = Query(60, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """The newest media across every provider, paginated, grouped by source.

        ``items`` is the flat page in publish order, which is what a client walks; ``sources``
        groups the same rows under their source with the name the backend reports, so the menu
        can badge each entry without knowing a source by heart.
        """
        moment = _since_moment(since)
        # Only the sources this service feeds now: an adapter that was retired leaves its rows
        # in the file as history, not as menu entries nothing could play.
        live = tuple(adapters)
        rows = storage.list_latest(since=moment, sources=live, limit=limit, offset=offset)
        total = storage.count_latest(since=moment, sources=live)
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="series_title")
        _metadata(rows)
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(str(row["source"]), []).append(row)
        return {
            "since": _iso(moment) if moment else None,
            "limit": limit,
            "offset": offset,
            "count": len(rows),
            "total": total,
            "items": rows,
            "sources": [
                {"source": name, "display_name": names.get(name, name), "items": grouped}
                for name, grouped in groups.items()
            ],
        }

    @app.get("/v1/new", dependencies=guard)
    def new(
        since: str | None = None,
        source: str | None = None,
        limit: int = Query(200, ge=1, le=500),
    ) -> dict:
        moment = _since_moment(since)
        if moment is None:
            moment = datetime.now(UTC) - timedelta(days=DEFAULT_NEW_WINDOW_DAYS)
        rows = storage.list_new(moment, source=source, sources=tuple(adapters), limit=limit)
        _metadata(rows)
        return {"since": _iso(moment), "count": len(rows), "items": rows}

    @app.get("/v1/search", dependencies=guard)
    def search(
        q: str = Query(..., min_length=1, max_length=200),
        source: str | None = None,
        limit: int = Query(100, ge=1, le=500),
    ) -> dict:
        rows = storage.search(q, source=source, sources=tuple(adapters), limit=limit)
        _metadata(rows)
        # Every hit carries where else the same title is carried, so the client can ask the user
        # which source to play from without a second round trip per row.
        by_title = storage.title_sources(q)
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="series_title")

        def where(title: str) -> list[dict]:
            found = by_title.get(match_key(title), [])
            return [
                {"source": name, "display_name": names.get(name, name)}
                for name in found
                # Only a source this service feeds is worth naming: a retired one has no route.
                if name in names and (not source or name == source)
            ]

        for row in rows:
            row["sources"] = where(str(row["series_title"]))

        live: list[dict] = []
        for name, adapter in sorted(adapters.items()):
            if source and name != source:
                continue
            try:
                found = adapter.search(q)
            except AdapterUnsupported:
                continue
            except AdapterError as error:
                live.append({"source": name, "error": redact(str(error))})
                continue
            for item in found:
                entry = {
                    "source": item.source,
                    "source_id": item.source_id,
                    "title": item.title,
                    "series_id": item.series_key,
                    "series_title": item.series_title,
                    "category": item.category,
                    "episode_no": item.episode_no,
                    "published_at": _iso(item.published_at) if item.published_at else None,
                    "thumb_url": item.thumb_url,
                    "poster": item.thumb_url or None,
                    "description": item.description,
                    "sources": where(item.series_title)
                    or [
                        {
                            "source": item.source,
                            "display_name": names.get(item.source, item.source),
                        }
                    ],
                }
                live.append(entry)
        _also_on(live, storage.carriers(), names, title_key="series_title")
        return {"query": q, "items": rows, "live": live}

    # -- the click ----------------------------------------------------------

    @app.post("/v1/resolve", dependencies=guard)
    def resolve(payload: ResolveRequest, http_request: Request) -> dict:
        adapter = adapters.get(payload.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {payload.source!r}")
        item = storage.find_item(payload.source, payload.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (payload.source, payload.id)
        info = getattr(http_request.state, "caller", None)
        if not isinstance(info, Caller):
            info = caller(http_request, trusted_networks)
        base_url = info.entry_point
        client_id = info.client or info.peer
        cached = resolve_cache.get(key)
        if cached is not None:
            return answer(cached, key, base_url=base_url, client=client_id)
        try:
            stream = adapter.resolve(_content_item(item))
        except AdapterUnsupported as error:
            raise HTTPException(status_code=501, detail=str(error)) from error
        except CircuitOpen as error:
            raise HTTPException(
                status_code=503,
                detail="source is backing off; retry shortly",
                headers={"Retry-After": "60"},
            ) from error
        except (FetchError, AdapterError) as error:
            raise HTTPException(status_code=502, detail=redact(str(error))) from error
        except Exception as error:  # noqa: BLE001 - a broken page must be a clean 502
            raise HTTPException(
                status_code=502, detail=f"{type(error).__name__}: {redact(str(error))}"
            ) from error
        resolve_cache.put(key, stream)
        return answer(stream, key, base_url=base_url, client=client_id)

    @app.post("/v1/playback/failed", dependencies=guard)
    def playback_failed(payload: PlaybackFailedRequest, http_request: Request) -> dict:
        """The next way to play the SAME item, after the way the player was handed did not play.

        The player is the witness that a route is dead: the label it names is counted against the
        pool, remembered for this item, and the next route that can carry it is handed back. A
        relay route that could not fetch upstream is a route like any other, so the next rung is
        named instead of an error. When every route has been tried the answer says so, with the
        list of what was tried, instead of naming a route that already failed.
        """
        adapter = adapters.get(payload.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {payload.source!r}")
        item = storage.find_item(payload.source, payload.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (payload.source, payload.id)
        info = getattr(http_request.state, "caller", None)
        if not isinstance(info, Caller):
            info = caller(http_request, trusted_networks)
        base_url = info.entry_point
        client_id = info.client or info.peer
        stream = resolve_cache.get(key)
        if stream is None:
            try:
                stream = adapter.resolve(_content_item(item))
            except AdapterUnsupported as error:
                raise HTTPException(status_code=501, detail=str(error)) from error
            except CircuitOpen as error:
                raise HTTPException(
                    status_code=503,
                    detail="source is backing off; retry shortly",
                    headers={"Retry-After": "60"},
                ) from error
            except (FetchError, AdapterError) as error:
                raise HTTPException(status_code=502, detail=redact(str(error))) from error
            except Exception as error:  # noqa: BLE001 - a broken page must be a clean 502
                raise HTTPException(
                    status_code=502, detail=f"{type(error).__name__}: {redact(str(error))}"
                ) from error
            resolve_cache.put(key, stream)
        tried = [
            label.strip() for label in payload.tried if isinstance(label, str) and label.strip()
        ]
        if payload.method_tried and payload.method_tried.strip() not in tried:
            tried.append(payload.method_tried.strip())
        for label in tried:
            failed_routes.add(key, label)
        attempts = _attempts_of(failed_routes.labels(key))
        host = urlsplit(stream.url).netloc
        if router is not None:
            for label in tried:
                address = _address_in_label(label)
                if address:
                    router.note_outcome(host, address, ok=False)
        methods = ways_to_play(stream, key, base_url=base_url, client=client_id)
        methods = [method for method in methods if _label_of(method) not in tried]
        if not methods:
            # A stream the source already answered with somebody else's address has no second
            # route to swap in, and saying otherwise would only loop the player. The reason names
            # the source's own answer when it made one, so the client's message can be specific.
            reason = "no route left"
            if router is not None:
                reason = router.refusal(host) or reason
            # Rung (i): the same title on another enabled source. A click rescued once is not
            # handed back to the source it was rescued from, so two dead lanes cannot ping-pong.
            avoid = {payload.source, payload.origin_source.strip()} - {""}
            rescued = last_resort(
                item, key, base_url=base_url, client=client_id, avoid=avoid, attempts=attempts
            )
            if rescued is not None:
                return {"exhausted": False, "tried": tried, **rescued}
            # §9.2b.9: the exhausted click leaves a distilled diagnostic behind, not just a body the
            # player throws away. Host, rungs and the source's own answer; no address, no token.
            entry = ladders.record(
                source=key[0], item=key[1], host=host, tried=tried, reason=reason
            )
            LOGGER.info(
                "ladder spent for %s/%s on %s: %s (tried %s: %s)",
                key[0],
                key[1],
                entry["host"],
                entry["reason"] or "no route",
                entry["tried"],
                ",".join(sorted(entry["rungs"])) or "none",
            )
            return {
                "exhausted": True,
                "tried": tried,
                "methods": [],
                "reason": _without_addresses(redact(reason) or ""),
                "trace": {"attempts": attempts},
            }
        return {"exhausted": False, "tried": tried, **_resolve_payload(methods, attempts)}

    @app.post("/v1/proxy_outcome", dependencies=guard)
    def proxy_outcome(payload: ProxyOutcomeRequest) -> dict:
        """The player's verdict on a named route, so the pool learns without carrying the stream.

        Nothing about the media passes through this service in the hand-off, which means this is the
        only place a route's success or failure can be noticed, and the only way a proxy that works
        for a host becomes sticky.
        """
        host = payload.host.strip()
        # The pool is keyed by address; the client reports the route it was handed, which may carry
        # any of the pool's protocols (``http://``, ``socks4://``, ``socks5://``).
        reported = payload.proxy.strip()
        address = urlsplit(reported).netloc if "://" in reported else reported
        address = address.rstrip("/")
        if not host or not address:
            raise HTTPException(status_code=422, detail="host and proxy are required")
        if router is None:
            return JSONResponse(
                {"recorded": False, "reason": "this service has no media router"}, status_code=202
            )
        recorded = router.note_outcome(host, address, ok=payload.ok)
        reason = None if recorded else "unknown proxy: this service never named that address"
        return {"recorded": recorded, "host": host, "proxy": address, "reason": reason}

    # -- the relay ----------------------------------------------------------

    def _upstream_headers(headers: Mapping[str, str]) -> dict[str, str]:
        """Only the headers a player needs, copied case-insensitively and never hop-by-hop."""
        keep = {
            "content-type",
            "content-range",
            "content-length",
            "accept-ranges",
            "last-modified",
            "etag",
            "cache-control",
        }
        return {key: value for key, value in headers.items() if key.lower() in keep}

    @app.api_route("/v1/relay/{token}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    @app.api_route(
        "/v1/relay/{token}/{encoded}", methods=["GET", "HEAD", "POST"], include_in_schema=False
    )
    async def relay_stream(token: str, request: Request, encoded: str | None = None) -> Response:
        """The one media surface: a capability-scoped passthrough that stores nothing (§9.2b.5).

        The token is the credential — not an API key, because a player cannot be taught one, and
        not the LAN rule, because a relay may be reached through the public entry. It names one
        item, one method and one client, and it expires. A manifest is rewritten so every later
        request stays on this surface; a segment is streamed in bounded chunks; a licence POST is
        forwarded verbatim. No byte touches a disk.
        """
        if relay is None:
            raise HTTPException(status_code=404, detail="relay is not configured")
        info = getattr(request.state, "caller", None)
        if not isinstance(info, Caller):
            info = caller(request, trusted_networks)
        client_id = info.client or info.peer
        grant = relay.grant(token, client=client_id)
        if grant is None:
            return PlainTextResponse("Forbidden", status_code=403)
        target = relay.target(grant, encoded)
        if target is None:
            return PlainTextResponse("Forbidden", status_code=403)
        host = urlsplit(target).netloc
        lease = relay.limiter.acquire(client_id, host)
        if lease is None:
            # A fast refusal the client turns into "next method"; never an unbounded wait.
            return PlainTextResponse("relay busy", status_code=429, headers={"Retry-After": "1"})
        body = await request.body() if request.method == "POST" else None
        try:
            upstream = await run_in_threadpool(
                relay.open,
                grant,
                target,
                request_headers=dict(request.headers),
                method=request.method,
                body=body,
            )
        except RelayError:
            lease.release()
            return PlainTextResponse("upstream unavailable", status_code=502)
        except BaseException:
            # A client that leaves while the upstream is still opening cancels this task; the
            # slot must go back even though no response is ever built (§9.2b.6).
            lease.release()
            raise
        headers = _upstream_headers(upstream.headers)
        manifest = (
            request.method in ("GET", "HEAD")
            and upstream.status < 400
            and relay.is_manifest(target, upstream)
        )
        if manifest:
            try:
                text, content_type = await run_in_threadpool(
                    relay.read_manifest, grant, target, upstream
                )
            except RelayError:
                lease.release()
                return PlainTextResponse("manifest unavailable", status_code=502)
            except BaseException:
                # A client that leaves while the manifest is being read cancels this task: the
                # slot must come back even though no response is ever built (§9.2b.6).
                lease.release()
                raise
            lease.release()
            for name in [
                key for key in headers if key.lower() in ("content-length", "content-type")
            ]:
                headers.pop(name, None)
            if content_type:
                headers["content-type"] = content_type
            return Response(
                content=text.encode("utf-8"),
                status_code=upstream.status,
                headers=headers,
                media_type=None,
            )
        if request.method == "HEAD":
            upstream.close()
            lease.release()
            return Response(status_code=upstream.status, headers=headers)
        return StreamingResponse(
            relay.stream(
                upstream,
                lease,
                grant=grant,
                target=target,
                request_headers=dict(request.headers),
            ),
            status_code=upstream.status,
            headers=headers,
            # The generator gives the slot back when it ends, but a read that is still blocked
            # when the client goes away must not keep it; the task runs on completion and on
            # disconnect, and releasing twice is a no-op.
            background=BackgroundTask(lease.release),
        )

    # -- stats --------------------------------------------------------------

    @app.get("/v1/stats", dependencies=guard)
    def stats() -> dict:
        report = storage.stats()
        # The counters are historical; whether a source is live is a fact about this process, not
        # about the row it left in SQLite. A source that is not built here is labelled as such, so
        # a lane's old rows can never be read as if it were being polled now (§9.2, §21.24).
        live = set(adapters)
        for row in report.get("adapters", []):
            row["enabled"] = 1 if row.get("name") in live else 0
        for row in report.get("sources", []):
            row["enabled"] = row.get("source") in live
        report["db_bytes"] = storage.size_bytes()
        # §9.2b.9: a spent ladder is diagnosed where an operator looks. Counters plus the last
        # refusal, never an address, a token or a profile (§9.2b.8).
        report["exhausted"] = ladders.stats()
        if router is not None:
            hosts = tuple(sorted(router.pool.known_hosts()))[:20]
            report["media_router"] = router.stats(hosts=hosts)
        if relay is not None:
            report["relay"] = relay.stats()
        if vpn is not None:
            report["vpn"] = vpn.stats()
        report["polls"] = {
            name: {
                "ok": result.ok,
                "categories_ok": result.categories_ok,
                "categories_failed": result.categories_failed,
                "seen": result.seen,
                "new": result.new,
                "updated": result.updated,
                "duration_ms": result.duration_ms,
            }
            for name, result in poller.last_results.items()
        }
        return report

    return app
