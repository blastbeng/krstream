"""HTTP client for the krstream backend.

The add-on is a thin client: every catalogue answer comes from here, and a playable URL is asked
for at click time. Nothing is persisted except the "new since last visit" cursor.
"""

from __future__ import annotations

import base64
import time
from typing import Any
from urllib.parse import urlsplit

from krstream import __version__
from krstream.transport import Session, TransportError

USER_AGENT = f"krstream-addon/{__version__} (+https://github.com/blastbeng/krstream)"
# A click asks the backend to prove a route on the content itself (a direct probe, then a sweep of
# the pool), which takes tens of seconds when the pool holds nothing proven yet. The catalogue
# answers are cheap; only the resolve call needs the long wait, and cutting it short is what used
# to turn a playable stream into "unreachable: timed out".
DEFAULT_TIMEOUT = 60
# Catalogue reads are idempotent, so a transport failure (no answer at all) is retried once. A
# click is not retried: the plugin already has the next method to try, and retrying would only
# make the user wait twice as long for the same failure.
DEFAULT_RETRIES = 1
CACHE_LIMIT = 64


class ApiError(RuntimeError):
    """One failure shape for the UI, with a kind the plugin turns into a localized message."""

    def __init__(
        self,
        kind: str,
        *,
        status: int | None = None,
        detail: str = "",
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.status = status
        self.detail = detail


def normalize_base_url(value: str) -> str:
    """Accept ``http://host:port`` (with or without a trailing slash) and nothing else."""
    text = (value or "").strip()
    if not text:
        raise ApiError("not-configured")
    if "://" not in text:
        text = "http://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ApiError("not-configured", detail=text)
    return text.rstrip("/")


def _excerpt(response) -> str:
    try:
        return response.text[:200]
    except Exception:  # noqa: BLE001 - a broken body must not mask the status code
        return ""


class Client:
    """Caches GET answers for ``cache_ttl`` seconds; resolve is never cached."""

    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        *,
        username: str = "",
        password: str = "",
        auth_method: str = "api_key",
        timeout: int = DEFAULT_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        cache_ttl: int = 300,
        session: Any | None = None,
        clock=time.monotonic,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self.api_key = (api_key or "").strip()
        self.username = (username or "").strip()
        self.password = (password or "").strip()
        self.auth_method = (auth_method or "api_key").strip().lower()
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self.cache_ttl = int(cache_ttl)
        self._session = session
        self._clock = clock
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}

    @property
    def session(self) -> Any:
        if self._session is None:
            # This client always talks to the service directly: a proxy belongs to the backend's
            # egress engine, never to the add-on.
            self._session = Session()
        return self._session

    def headers(self) -> dict[str, str]:
        """The credential this client presents: an API key, or a username and password.

        The backend accepts either on every route; the setting decides which one this install
        uses, and the API key wins when both are filled in because it can be revoked on its own.
        """
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        password_mode = self.auth_method == "password" and self.username
        if self.api_key and not password_mode:
            # Both headers are read by the service; X-Api-Key says what the value is, Bearer
            # keeps older deployments that only knew the bearer habit working.
            headers["X-Api-Key"] = self.api_key
        elif password_mode:
            pair = f"{self.username}:{self.password}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(pair).decode("ascii")
        return headers

    # -- transport ---------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        url = self.base_url + path
        attempts = 1 + (self.retries if method.upper() == "GET" else 0)
        for attempt in range(attempts):
            try:
                response = self.session.request(
                    method,
                    url,
                    params=params,
                    json=payload,
                    headers=self.headers(),
                    timeout=self.timeout,
                )
                break
            except TransportError as error:
                if attempt + 1 >= attempts:
                    raise ApiError("unreachable", detail=str(error)) from error
        status = response.status_code
        if status in (401, 403):
            raise ApiError("unauthorized", status=status)
        if status == 503:
            raise ApiError("busy", status=status)
        if status >= 400:
            raise ApiError("http", status=status, detail=_excerpt(response))
        try:
            return response.json()
        except ValueError as error:
            raise ApiError("bad-response", status=status) from error

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        key = (path, tuple(sorted((params or {}).items())))
        if self.cache_ttl > 0:
            entry = self._cache.get(key)
            if entry is not None and self._clock() - entry[0] <= self.cache_ttl:
                return entry[1]
        data = self._request("GET", path, params=params)
        if self.cache_ttl > 0:
            if len(self._cache) >= CACHE_LIMIT:
                oldest = min(self._cache, key=lambda item: self._cache[item][0])
                self._cache.pop(oldest, None)
            self._cache[key] = (self._clock(), data)
        return data

    def invalidate(self) -> None:
        self._cache.clear()

    # -- endpoints ---------------------------------------------------------

    def health(self) -> dict:
        return self.get("/v1/health")

    def sources(self) -> dict:
        """The enabled sources with their real display name and the address they answer on."""
        return self.get("/v1/sources")

    def categories(self, *, source: str | None = None, kind: str | None = None) -> dict:
        params: dict[str, Any] = {}
        if source:
            params["source"] = source
        if kind:
            params["kind"] = kind
        return self.get("/v1/categories", params)

    def series(
        self,
        *,
        category: str | None = None,
        source: str | None = None,
        kind: str | None = None,
        sort: str = "recent",
        limit: int = 200,
        offset: int = 0,
    ) -> dict:
        params: dict[str, Any] = {"limit": limit, "sort": sort, "offset": offset}
        if category:
            params["category"] = category
        if source:
            params["source"] = source
        if kind:
            params["kind"] = kind
        return self.get("/v1/series", params)

    def episodes(self, series_id: str, *, source: str | None = None) -> dict:
        params: dict[str, Any] = {}
        if source:
            params["source"] = source
        return self.get(f"/v1/series/{series_id}/episodes", params)

    def news(
        self,
        *,
        since: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """The newest media across every provider, a page at a time.

        ``since`` narrows the same feed to what appeared after the saved cursor, which is what the
        "new since last visit" entry asks for; without it the first page is simply the newest.
        """
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if since:
            params["since"] = since
        return self.get("/v1/news", params)

    def new(self, *, since: str | None = None, source: str | None = None, limit: int = 50) -> dict:
        params: dict[str, Any] = {"limit": limit}
        if since:
            params["since"] = since
        if source:
            params["source"] = source
        return self.get("/v1/new", params)

    def search(self, query: str, *, source: str | None = None, limit: int = 100) -> dict:
        params: dict[str, Any] = {"q": query, "limit": limit}
        if source:
            params["source"] = source
        return self.get("/v1/search", params)

    def stats(self) -> dict:
        return self.get("/v1/stats")

    def resolve(self, source: str, item_id: str) -> dict:
        return self._request(
            "POST",
            "/v1/resolve",
            payload={"source": source, "id": item_id},
        )

    def playback_failed(
        self,
        source: str,
        item_id: str,
        *,
        method_tried: str = "",
        tried: list[str] | None = None,
        error: str | None = None,
        origin_source: str = "",
    ) -> dict:
        """Ask for the next way to play the same item, naming the route that did not play.

        The service answers with another resolve payload (``exhausted`` being false) or says that
        every route it had has been used. Nothing here decides what to try next: only it knows.
        ``origin_source`` is the source the user actually clicked, so a click already rescued by
        another source is never handed back to the one it was rescued from (§9.2b.1).
        """
        payload: dict[str, Any] = {"source": source, "id": item_id}
        if method_tried:
            payload["method_tried"] = method_tried
        if tried:
            payload["tried"] = list(tried)
        if error:
            payload["error"] = error
        if origin_source:
            payload["origin_source"] = origin_source
        return self._request("POST", "/v1/playback/failed", payload=payload)

    def proxy_outcome(
        self,
        host: str,
        proxy: str,
        *,
        ok: bool,
        source: str | None = None,
        reason: str | None = None,
    ) -> dict:
        """Tell the service how a handed-off route behaved: the only witness it has."""
        payload: dict[str, Any] = {"host": host, "proxy": proxy, "ok": ok}
        if source:
            payload["source"] = source
        if reason:
            payload["reason"] = reason
        return self._request("POST", "/v1/proxy_outcome", payload=payload)
