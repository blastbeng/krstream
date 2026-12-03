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
import threading
import time
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from krstream import __version__
from krstream.adapters.base import AdapterError, AdapterUnsupported, SourceAdapter
from krstream.auth import SESSION_COOKIE, AuthError, AuthService
from krstream.config import Settings
from krstream.discovery import HostResolver
from krstream.httpclient import CircuitOpen, FetchError, HttpClient, redact
from krstream.models import ContentItem, ResolvedStream, match_key
from krstream.poller import Poller
from krstream.proxyrouter import ProxyRouter, Route
from krstream.requestinfo import Caller, caller, networks
from krstream.storage import Storage
from krstream.web import build_web

DEFAULT_NEW_WINDOW_DAYS = 7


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


def _method(stream: ResolvedStream, name: str | None = None, *, relaxed_tls: bool = False) -> dict:
    """One way to play an item, in the one shape every stream uses — DRM or not.

    A method that reaches the player through a proxy carries the named route in ``proxy``; the name
    is what the client reports back when that route does not play, so the service can tell which
    address it has already offered.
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


def _resolve_payload(methods: list[dict]) -> dict:
    """The resolve answer: the ordered ways to play this item, first one also at the top level.

    ``methods`` is the contract: the client plays the first and takes the next one when it fails.
    The flat keys repeat the first method so a client that only knows the older answer keeps
    playing until it has been updated; they carry nothing the list does not.
    """
    first = methods[0]
    return {**first, "subtitles": first["subtitles"], "methods": methods}


def _route_label(route) -> str:
    """A route as the client names it back to us: the label alone would not say which address."""
    return f"proxy:{route.label} {route.address}" if route.address else "direct"


def _address_in_label(label: str) -> str:
    """The proxy address inside a route label, or nothing when the label names no proxy."""
    _, _, rest = (label or "").partition(":")
    _, _, address = rest.partition(" ")
    return address.strip()


def _label_of(method: Mapping[str, object]) -> str:
    """A way to play as the client names it back: its route label, or the kind when direct."""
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

    def labels(self, key: tuple[str, str]) -> set[str]:
        now = time.monotonic()
        with self._lock:
            labels = self._entries.get(key) or {}
            return {name for name, until in labels.items() if until > now}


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
            return PlainTextResponse("Not Found", status_code=404)
        return await call_next(request)

    app.include_router(build_web(authenticator, settings))
    started = time.monotonic()
    resolve_cache = ResolveCache(settings.resolve_cache_seconds)

    failed_routes = MethodMemory(settings.resolve_cache_seconds or 900)

    def routes_for(host: str, avoid: set[str] | None = None) -> list[Route]:
        """The ladder worth offering for this host, in order, without the routes already dead."""
        if router is None:
            return [Route("direct")] if "direct" not in (avoid or set()) else []
        skip = avoid or set()
        return [route for route in router.plan(host) if _route_label(route) not in skip]

    def ways_to_play(stream: ResolvedStream, key: tuple[str, str]) -> list[dict]:
        """Every way this item can be played, in order: the route that answered, then the rest.

        A stream that the source already answered with somebody else's address has exactly one way
        to play. Everything else — DRM or not, there is no difference here beyond the ``drm`` block
        each method carries — is proved before it is named: the source is asked directly once and,
        when it refuses this network or its certificate cannot be verified, a route that can carry
        it answers instead. The player asks the source for its own address through a named proxy,
        so no byte of media passes through this service. A route the player already reported dead
        for this item is not offered again.
        """
        host = urlsplit(stream.url).netloc
        if not stream.is_direct:
            relaxed = bool(router is not None and router.tls_relaxed(host))
            return [_method(stream, relaxed_tls=relaxed)]
        avoid = failed_routes.labels(key)
        # The same address under another name is the same failing way: a proxy that was reported
        # dead for this item is skipped by address, not only by the label it happened to carry.
        dead = {address for label in avoid if (address := _address_in_label(label))}
        if router is not None:
            # The first way a client is told to play is one this service has just proved. The probe
            # comes before the plan, because what it learns changes the plan: a source that refuses
            # this network is not offered directly any more, and a certificate this box will not
            # verify becomes a fact every method carries. A ranked guess costs the user the
            # player's whole timeout when it is wrong, so the probe is spent here, once.
            proven = router.handoff(host, stream.url, stream.headers)
            if proven is None:
                # Nothing carries this host right now: the source refused this network directly and
                # no pool route could be proved. Naming the ranking anyway is what handed a player
                # eight dead addresses in a row, each paying its own timeout before the next one was
                # tried; the click is answered with nothing and the API says so, while the pool's
                # own discovery keeps looking for a route.
                return []
            plan = [route for route in routes_for(host, avoid) if route.address not in dead]
            if _route_label(proven) not in avoid and proven.address not in dead:
                # The proved route is named once: a plan that reached the same address under
                # another label would offer the player the same failing way twice.
                plan = [
                    proven,
                    *(route for route in plan if route.address != proven.address),
                ]
        else:
            plan = routes_for(host, avoid)
        relaxed = bool(router is not None and router.tls_relaxed(host))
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
        return methods or [_method(stream, relaxed_tls=relaxed)]

    def answer(stream: ResolvedStream, key: tuple[str, str]) -> dict:
        """The click's answer, or an honest refusal when nothing can carry the item right now.

        A client that is handed no way to play asks again, which is the only useful thing it can do:
        the pool's discovery keeps refilling the ladder in the background, so a later click can be
        answered where this one could not.
        """
        methods = ways_to_play(stream, key)
        if not methods:
            # The refusal carries what the source itself answered when it was probed, when that is
            # what happened: a lane whose CDN will not serve this network is a different fact from
            # a pool that has not found a route yet, and the operator reads the difference here.
            reason = router.refusal(urlsplit(stream.url).netloc) if router is not None else None
            detail = "no route can carry this item right now"
            if reason:
                detail = f"{detail} ({redact(reason)})"
            raise HTTPException(
                status_code=503,
                detail=f"{detail}; retry shortly",
                headers={"Retry-After": "60"},
            )
        return _resolve_payload(methods)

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
    ) -> dict:
        rows = storage.list_series(
            category=category,
            source=source,
            sources=tuple(adapters),
            kind=kind,
            sort=sort,
            limit=limit,
        )
        names = {name: _label(adapter) for name, adapter in adapters.items()}
        _also_on(rows, storage.carriers(), names, title_key="title")
        _metadata(rows)
        return {"kind": kind, "sort": sort, "series": rows}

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
        cached = resolve_cache.get(key)
        if cached is not None:
            return answer(cached, key)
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
        return answer(stream, key)

    @app.post("/v1/playback/failed", dependencies=guard)
    def playback_failed(payload: PlaybackFailedRequest) -> dict:
        """The next way to play the SAME item, after the way the player was handed did not play.

        The stream never passes through this service, so the player is the only witness that a
        route is dead: the route it names is counted against the pool, remembered for this item,
        and the next route that can carry it is handed back. When every route has been tried the
        answer says so, with the list of what was tried, instead of naming a route that already
        failed.
        """
        adapter = adapters.get(payload.source)
        if adapter is None:
            raise HTTPException(status_code=404, detail=f"unknown source {payload.source!r}")
        item = storage.find_item(payload.source, payload.id)
        if item is None:
            raise HTTPException(status_code=404, detail="unknown item")
        key = (payload.source, payload.id)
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
        host = urlsplit(stream.url).netloc
        if router is not None:
            for label in tried:
                address = _address_in_label(label)
                if address:
                    router.note_outcome(host, address, ok=False)
        methods = ways_to_play(stream, key)
        methods = [method for method in methods if _label_of(method) not in tried]
        if not methods:
            # A stream the source already answered with somebody else's address has no second
            # route to swap in, and saying otherwise would only loop the player.
            return {"exhausted": True, "tried": tried, "methods": [], "reason": "no route left"}
        return {"exhausted": False, "tried": tried, **_resolve_payload(methods)}

    @app.post("/v1/proxy_outcome", dependencies=guard)
    def proxy_outcome(payload: ProxyOutcomeRequest) -> dict:
        """The player's verdict on a named route, so the pool learns without carrying the stream.

        Nothing about the media passes through this service in the hand-off, which means this is the
        only place a route's success or failure can be noticed, and the only way a proxy that works
        for a host becomes sticky.
        """
        host = payload.host.strip()
        address = payload.proxy.strip().removeprefix("http://").removeprefix("https://").rstrip("/")
        if not host or not address:
            raise HTTPException(status_code=422, detail="host and proxy are required")
        if router is None:
            return JSONResponse(
                {"recorded": False, "reason": "this service has no media router"}, status_code=202
            )
        recorded = router.note_outcome(host, address, ok=payload.ok)
        reason = None if recorded else "unknown proxy: this service never named that address"
        return {"recorded": recorded, "host": host, "proxy": address, "reason": reason}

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
        if router is not None:
            hosts = tuple(sorted(router.pool.known_hosts()))[:20]
            report["media_router"] = router.stats(hosts=hosts)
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
