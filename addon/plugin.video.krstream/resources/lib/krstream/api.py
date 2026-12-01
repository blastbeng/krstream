"""HTTP client for the krstream backend.

The add-on is a thin client: every catalogue answer comes from here, and a playable URL is asked
for at click time. Nothing is persisted except the "new since last visit" cursor.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

import requests

from krstream import __version__

USER_AGENT = f"krstream-addon/{__version__} (+https://github.com/blastbeng/krstream)"
DEFAULT_TIMEOUT = 15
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


def _excerpt(response: requests.Response) -> str:
    try:
        return response.text[:200]
    except Exception:  # noqa: BLE001 - a broken body must not mask the status code
        return ""


class Client:
    """Caches GET answers for ``cache_ttl`` seconds; resolve is never cached."""

    def __init__(
        self,
        base_url: str,
        token: str = "",
        *,
        timeout: int = DEFAULT_TIMEOUT,
        cache_ttl: int = 300,
        session: requests.Session | None = None,
        clock=time.monotonic,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self.token = (token or "").strip()
        self.timeout = timeout
        self.cache_ttl = int(cache_ttl)
        self._session = session
        self._clock = clock
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            session = requests.Session()
            # A stream borrows ``http_proxy`` for ffmpeg while it plays (see ``kodiproxy``), and this
            # client must keep talking to the service directly: it never goes through the pool.
            session.trust_env = False
            self._session = session
        return self._session

    def headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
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
        try:
            response = self.session.request(
                method,
                url,
                params=params,
                json=payload,
                headers=self.headers(),
                timeout=self.timeout,
            )
        except requests.RequestException as error:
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

    def categories(self) -> dict:
        return self.get("/v1/categories")

    def series(
        self,
        *,
        category: str | None = None,
        source: str | None = None,
        limit: int = 200,
    ) -> dict:
        params: dict[str, Any] = {"limit": limit}
        if category:
            params["category"] = category
        if source:
            params["source"] = source
        return self.get("/v1/series", params)

    def episodes(self, series_id: str, *, source: str | None = None) -> dict:
        params: dict[str, Any] = {}
        if source:
            params["source"] = source
        return self.get(f"/v1/series/{series_id}/episodes", params)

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
