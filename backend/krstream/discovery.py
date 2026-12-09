"""Where a source is serving right now: read off the web, never configured by hand.

Every third-party source this service feeds from sits behind a front that moves. A rotating family
changes its address when the old one is blocked; a single-site platform moves to a new domain when
its host is taken down. So no environment variable names a source's host and no constant in this
repository carries one: the service asks a public web search for the source's own name, keeps the
hosts the answer points at, and accepts the first one that proves it is the platform the adapter
knows — the page must carry the marker the adapter was built against. A marker is the markup that
adapter parses, never a word the page could merely mention: a front that answers every path with the
same shell — its own name in a link, and nothing parseable — is not the source, and a marker made of
the probe's own slug cannot tell them apart.

An answer does not always name the front. For a family that rotates, the search returns pages *about*
the family — the address lists its audience keeps — so one hop is allowed: the top answers are read
and the hosts they link are the candidates. Both the direct links and the hopped ones are proved the
same way, by fetching the probe path and looking for the marker.

The answer is cached twice, in memory and in the one SQLite file, so a restart does not pay for a
search. A fetch that fails is the signal that the front moved: the cached host is dropped and the
next request discovers again. When a search answers nothing usable the last known host is kept, and
the page test decides — never a stored page, always a live request.

Nothing here is a stored page: every search answer and every candidate page is read at runtime,
and a search engine that refuses us is reported as a refusal.
"""

from __future__ import annotations

import base64
import binascii
import re
import threading
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

from krstream.adapters.base import AdapterError

# How long a discovered address is trusted before it is discovered again.
DEFAULT_TTL_MINUTES = 6 * 60

# Public, keyless search endpoints, asked in order. They are platforms, not sources: no account, no
# key, one GET each, and a query string is the only thing that leaves the box.
SEARCH_ENDPOINTS = (
    "https://search.brave.com/search?q={query}",
    "https://www.bing.com/search?q={query}",
    "https://search.naver.com/search.naver?query={query}",
    "https://www.mojeek.com/search?q={query}",
)

# Engines rate-limit a shared address, and a Korean title is best answered by a Korean engine, so a
# refusal from one is never the end of a search: the next endpoint is asked, and a query that found
# nothing is not repeated for a few minutes.
DEFAULT_RETRY_MINUTES = 5
# How many result pages one search may read when the answer names pages about the family, not the
# front itself. Reading them is the hop that finds a rotating address.
HOP_BUDGET = 3

# Hosts that never are a source: the engines themselves and the platforms every result page links.
# A candidate is only dropped for these names, never for looking unusual.
NEVER_A_SOURCE = frozenset(
    {
        "bing.com",
        "brave.com",
        "brave.app",
        "cloudflare.com",
        "dailymotion.com",
        "daum.net",
        "discord.gg",
        "duckduckgo.com",
        "facebook.com",
        "github.com",
        "google.com",
        "googleusercontent.com",
        "gstatic.com",
        "instagram.com",
        "jsdelivr.net",
        "medium.com",
        "mojeek.com",
        "namu.wiki",
        "naver.com",
        "naver.me",
        "pinterest.com",
        "pstatic.net",
        "reddit.com",
        "schema.org",
        "startpage.com",
        "tistory.com",
        "telegram.me",
        "tiktok.com",
        "t.me",
        "twitter.com",
        "vimeo.com",
        "w3.org",
        "wikipedia.org",
        "x.com",
        "yahoo.com",
        "yandex.com",
        "youtube.com",
    }
)

# How many candidate hosts one discovery cycle is allowed to prove before it gives up.
CANDIDATE_BUDGET = 8

_LINK = re.compile(r'href="(?P<url>https?://[^"]+)"', re.IGNORECASE)
# An engine that will not hand out its result URLs writes them base64 into a redirect of its own.
_BING_REDIRECT = re.compile(r"[?&;]u=a1(?P<blob>[A-Za-z0-9_\-]+)")


class DiscoveryError(AdapterError):
    """No host of this source could be found and proven: the lane cannot be addressed."""


@dataclass(frozen=True, slots=True)
class DiscoveryRule:
    """What to ask the web for, and how a page proves it is the platform behind a source.

    ``queries`` are the source's own name, in the spelling its audience uses. ``probe`` is the path
    that carries the marker on every working front of the platform. ``markers`` must all appear in
    that page, case-insensitively, before the host is accepted.
    """

    name: str
    queries: tuple[str, ...]
    probe: str
    markers: tuple[str, ...]
    token: str = ""

    def accepts(self, body: str) -> bool:
        lowered = body.lower()
        return all(marker.lower() in lowered for marker in self.markers)


# One rule per source whose front moves. A platform with one canonical address needs no rule: its
# adapter carries the address itself, because there is nothing to discover (see ``platform_url`` on
# the adapter classes).
RULES: dict[str, DiscoveryRule] = {
    "dotoritv": DiscoveryRule(
        name="dotoritv",
        queries=("dotoritv",),
        probe="/",
        # A YouPHPTube instance says so in its own footer; the spike recorded it on the first page.
        markers=("YouPHPTube",),
        token="dotori",
    ),
    "nunoo": DiscoveryRule(
        name="nunoo",
        queries=("누누티비 주소", "누누티비", "nooo 티비"),
        probe="/all/program_list.php",
        # The browse grid every front of this platform renders, whatever its domain.
        markers=("movie-list",),
        token="nooo",
    ),
    "dramacool": DiscoveryRule(
        name="dramacool",
        queries=("dramacool", "dramacool korean drama"),
        probe="/genres/korean-drama/",
        # The source's own lane for Korean content, and the card markup the adapter parses there: a
        # page that only names the lane — a shell answering every path the same way — is refused.
        markers=("korean-drama", 'class="bs"'),
        token="drama",
    ),
}


class HostStore(Protocol):
    """The one thing the resolver remembers across restarts."""

    def source_host(self, name: str) -> tuple[str, datetime, datetime | None] | None: ...

    def remember_source_host(
        self, name: str, base_url: str, at: datetime | None = None
    ) -> None: ...

    def mark_source_host_stale(self, name: str, at: datetime | None = None) -> None: ...

    def forget_source_host(self, name: str) -> None: ...


def _registrable(host: str) -> str:
    """The name a blocklist entry matches: ``www.`` off, credentials and port off."""
    value = host.split("@")[-1].strip().lower()
    value = value.split(":")[0]
    if value.startswith("www."):
        value = value[4:]
    return value


def _decode_redirect(blob: str) -> str:
    """The address behind an engine's own redirect, or nothing when it is not one."""
    padded = blob + "=" * (-len(blob) % 4)
    try:
        return base64.urlsafe_b64decode(padded).decode("utf-8", "replace")
    except (binascii.Error, ValueError):
        return ""


def _usable(host: str) -> bool:
    if not host or "." not in host:
        return False
    return host not in NEVER_A_SOURCE and not any(
        host.endswith("." + name) for name in NEVER_A_SOURCE
    )


def result_links(body: str) -> list[str]:
    """Every absolute address a search answer points at, in the order it prints them.

    Engines differ in how honest they are about this: some print the result URL, others wrap it in a
    redirect of their own with the target base64-encoded. Both shapes are read, because a decoder
    that only understands the plain one silently finds nothing on half the web.
    """
    links = [match.group("url") for match in _LINK.finditer(body)]
    for match in _BING_REDIRECT.finditer(body):
        decoded = _decode_redirect(match.group("blob"))
        if decoded.startswith(("http://", "https://")):
            links.append(decoded)
    return list(dict.fromkeys(links))


def candidate_hosts(body: str, rule: DiscoveryRule) -> list[str]:
    """Every host a search answer points at, the ones carrying the source's token first.

    The order is what makes this cheap: on a rotating family the honest front is the host that is
    named after the family, so trying it first saves a handful of page fetches. Everything else the
    page links is still tried, in the order it appears.
    """
    found: list[str] = []
    for link in result_links(body):
        host = _registrable(urlsplit(link).netloc)
        if not _usable(host):
            continue
        if host not in found:
            found.append(host)
    needle = rule.token.lower()
    if not needle:
        return found
    preferred = [host for host in found if needle in host]
    return preferred + [host for host in found if needle not in host]


def pages_to_read(
    body: str,
    rule: DiscoveryRule,
    *,
    budget: int = HOP_BUDGET,
    skip: Collection[str] = (),
) -> list[str]:
    """The result pages worth reading when the answer names pages about the family, not the front.

    One host is read once, hosts that can never be a source are skipped, and the pages that already
    name the family come first — an address list is more likely to be titled after it than a news
    piece that merely mentions it.
    """
    needle = rule.token.lower()
    pages: list[str] = []
    seen: set[str] = set(skip)
    for link in result_links(body):
        host = _registrable(urlsplit(link).netloc)
        if not _usable(host) or host in seen:
            continue
        seen.add(host)
        pages.append(link)
    if needle:
        pages.sort(key=lambda link: needle not in link.lower())
    return pages[:budget]


class HostResolver:
    """Finds the front a source is serving on, and remembers it until it stops answering."""

    def __init__(
        self,
        rules: Mapping[str, DiscoveryRule] | None = None,
        *,
        fetch: Callable[[str], str],
        search_fetch: Callable[[str], str] | None = None,
        fetch_final: Callable[[str], tuple[str, str]] | None = None,
        store: HostStore | None = None,
        ttl_minutes: int = DEFAULT_TTL_MINUTES,
        retry_minutes: int = DEFAULT_RETRY_MINUTES,
        endpoints: Sequence[str] = SEARCH_ENDPOINTS,
        clock: Callable[[], datetime] | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.rules = dict(rules or RULES)
        self._fetch = fetch
        self._fetch_final = fetch_final
        self._search = search_fetch or fetch
        self._store = store
        self.ttl = timedelta(minutes=max(1, ttl_minutes))
        self.retry = timedelta(minutes=max(1, retry_minutes))
        self.endpoints = tuple(endpoints)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._log = log
        # Re-entrant: the freshness check takes the lock while the caller already holds it.
        self._lock = threading.RLock()
        self._known: dict[str, str] = {}
        self._lead: dict[str, str] = {}
        self._discovered_at: dict[str, datetime] = {}
        self._failed_at: dict[str, datetime] = {}
        self._statistics = {"discoveries": 0, "failures": 0, "verifications": 0}

    # -- the public answer --------------------------------------------------

    def host_for(self, name: str) -> str:
        """The address this source answers on right now: cached, remembered, or discovered."""
        rule = self.rules.get(name)
        if rule is None:
            raise DiscoveryError(f"{name}: no discovery rule, and no address of its own")
        with self._lock:
            known = self._known.get(name)
            if known is not None and self._fresh(name):
                return known
        remembered = self._remembered(name)
        if remembered is not None and remembered[2] is None and self._fresh(name, remembered[1]):
            with self._lock:
                self._known[name] = remembered[0]
                self._discovered_at[name] = remembered[1]
            return remembered[0]
        # A retired address is proved again before the web is asked: the page test is the only
        # verdict, and a search engine that refuses us must not take a source down with it. The
        # lead is the address this process used last, or the row a previous one left.
        with self._lock:
            lead = self._lead.get(name)
        if lead is None and remembered is not None:
            lead = remembered[0]
        if lead:
            proved = self._prove_remembered(name, lead, rule)
            if proved:
                return proved
        try:
            return self.discover(name)
        except DiscoveryError:
            # A search engine that refuses us is not evidence that the source moved. The last host
            # this service proved is still a lead, and the fetch that follows is the verdict: if it
            # fails too, the poll reports the failure loudly instead of hiding it.
            if lead:
                self._note(f"{name}: discovery found nothing, keeping {lead}")
                with self._lock:
                    self._known[name] = lead
                return lead
            raise

    def _prove_remembered(self, name: str, base_url: str, rule: DiscoveryRule) -> str:
        """The retired address is re-proved with one live request; a yes makes it current again."""
        host = urlsplit(base_url).netloc
        proved = self._prove(host, rule) if host else ""
        if not proved:
            return ""
        self._found(name, proved)
        self._note(f"{name}: the last proved front answers again, keeping {proved}")
        return proved

    def discover(self, name: str) -> str:
        """Search the web for this source and prove a host, whatever the cache says."""
        rule = self.rules[name]
        if not self._may_search(name):
            raise DiscoveryError(
                f"{name}: discovery is backing off after a search that found nothing"
            )
        tried: list[str] = []
        read: set[str] = set()
        for endpoint in self.endpoints:
            for query in rule.queries:
                url = endpoint.format(query=quote(query, safe=""))
                try:
                    body = self._search(url)
                except AdapterError as error:
                    tried.append(f"{urlsplit(endpoint).netloc}: {error}")
                    continue
                base_url = self._prove_hosts(candidate_hosts(body, rule), rule)
                if base_url:
                    return self._found(name, base_url)
                tried.extend(candidate_hosts(body, rule)[:CANDIDATE_BUDGET])
                base_url = self._prove_hop(body, rule, read)
                if base_url:
                    return self._found(name, base_url)
        with self._lock:
            self._statistics["failures"] += 1
            self._failed_at[name] = self._clock()
        summary = "; ".join(dict.fromkeys(tried)) or "no candidate"
        raise DiscoveryError(f"{name}: no host answered as this platform ({summary})")

    def _found(self, name: str, base_url: str) -> str:
        self._remember(name, base_url)
        with self._lock:
            self._failed_at.pop(name, None)
        self._note(f"{name}: discovered {base_url}")
        return base_url

    def _prove_hosts(self, hosts: Sequence[str], rule: DiscoveryRule) -> str:
        for host in list(hosts)[:CANDIDATE_BUDGET]:
            base_url = self._prove(host, rule)
            if base_url:
                return base_url
        return ""

    def _prove_hop(self, body: str, rule: DiscoveryRule, read: set[str]) -> str:
        """Read the top answers and try the hosts they link: the one hop a rotating front needs.

        A search for ``누누티비 주소`` returns address lists, not fronts. Those pages are fetched with
        the same uncached fetcher, their hosts are harvested the same way, and each is proved like
        any other candidate. A page that will not load is skipped, never retried here.
        """
        remaining = HOP_BUDGET - len(read)
        if remaining <= 0:
            return ""
        for page in pages_to_read(body, rule, budget=remaining, skip=read):
            read.add(_registrable(urlsplit(page).netloc))
            try:
                hopped = self._search(page)
            except AdapterError:
                continue
            base_url = self._prove_hosts(candidate_hosts(hopped, rule), rule)
            if base_url:
                return base_url
        return ""

    def _may_search(self, name: str) -> bool:
        """A search that found nothing is not repeated on every poll: one wait, then try again."""
        with self._lock:
            moment = self._failed_at.get(name)
        if moment is None:
            return True
        return self._clock() - moment >= self.retry

    def invalidate(self, name: str, reason: str = "") -> None:
        """Retire a front: the next request proves it again. Called when a fetch fails.

        The address is not erased. A web search can be refused (engines rate-limit a shared
        address), and losing the only lead would strand a source that is still answering; the row
        stays as the lead the page test decides on. Only a lead that no longer proves sends the
        resolver back to the web.
        """
        with self._lock:
            address = self._known.pop(name, None)
            if address is not None:
                self._lead[name] = address
            self._discovered_at.pop(name, None)
        if self._store is not None:
            self._store.mark_source_host_stale(name)
        if reason:
            self._note(f"{name}: retiring the front after {reason}")

    def known(self) -> dict[str, str]:
        with self._lock:
            return dict(self._known)

    def statistics(self) -> dict[str, int]:
        with self._lock:
            return dict(self._statistics)

    # -- internals ----------------------------------------------------------

    def _prove(self, host: str, rule: DiscoveryRule) -> str:
        """One candidate, one request: the page must be the platform, or the host is not it.

        A rotating family's old front does not stop answering; it forwards every path to the
        domain serving today. The marker is then read off that domain, so the host that answered
        is the one to keep — accepting the asked one would store a front that only redirects, and
        the adapter's own pages would come back as the new host's home page.
        """
        for scheme in ("https", "http"):
            base_url = f"{scheme}://{host}"
            try:
                body, landed = self._read(f"{base_url}{rule.probe}")
            except AdapterError:
                continue
            with self._lock:
                self._statistics["verifications"] += 1
            if rule.accepts(body):
                return self._landed_base(host, landed) or base_url
        return ""

    def _read(self, url: str) -> tuple[str, str]:
        """Body and landing address: the second is what tells a serving front from a forwarding one."""
        if self._fetch_final is None:
            return self._fetch(url), ""
        return self._fetch_final(url)

    @staticmethod
    def _landed_base(asked: str, landed: str) -> str:
        """``scheme://host`` the answer came from, when the front handed the probe to another host."""
        if not landed:
            return ""
        parts = urlsplit(landed)
        host = _registrable(parts.netloc)
        if not host or not _usable(host) or host == _registrable(asked):
            return ""
        return f"{parts.scheme or 'https'}://{host}"

    def observe_redirect(self, requested_url: str, landed_url: str) -> str:
        """A page read through a front answered from another host: the front has moved.

        Wired to the fetcher every adapter uses, so the first page of the next poll (or the
        programme page of the next click) teaches the finder where the source lives. The landed
        host is proved before it is kept: a redirect to a consent page or an ad domain does not
        carry the platform's marker and is ignored, so this can never wedge a lane on a stranger.

        Answers with the address it kept, so the fetcher can read the asked path there instead of
        handing the adapter a landing page; an empty string means nothing was adopted.
        """
        asked = _registrable(urlsplit(requested_url).netloc)
        landed = urlsplit(landed_url)
        host = _registrable(landed.netloc)
        if not host or not _usable(host) or host == asked:
            return ""
        with self._lock:
            name = next(
                (
                    known
                    for known, base in self._known.items()
                    if _registrable(urlsplit(base).netloc) == asked
                ),
                None,
            )
        if name is None:
            return ""
        proved = self._prove(host, self.rules[name])
        if not proved:
            return ""
        self._found(name, proved)
        self._note(f"{name}: the front handed its own pages on to {proved}")
        return proved

    def _remember(self, name: str, base_url: str) -> None:
        moment = self._clock()
        with self._lock:
            self._known[name] = base_url
            self._lead.pop(name, None)
            self._discovered_at[name] = moment
            self._statistics["discoveries"] += 1
        if self._store is not None:
            self._store.remember_source_host(name, base_url, moment)

    def _remembered(self, name: str) -> tuple[str, datetime] | None:
        if self._store is None:
            return None
        return self._store.source_host(name)

    def _fresh(self, name: str, found_at: datetime | None = None) -> bool:
        with self._lock:
            moment = found_at or self._discovered_at.get(name)
        if moment is None:
            return False
        return self._clock() - moment < self.ttl

    def _note(self, text: str) -> None:
        if self._log is not None:
            self._log(text)


def build_rules(extra: Mapping[str, DiscoveryRule] | None = None) -> dict[str, DiscoveryRule]:
    """The shipped rules, plus any a caller adds. Used by tests and by the runtime wiring."""
    rules = dict(RULES)
    if extra:
        rules.update(extra)
    return rules


def as_json(rules: Mapping[str, DiscoveryRule] | None = None) -> list[dict[str, Any]]:
    """A description of the rules, for the health report: what is looked for, never where."""
    selected = rules or RULES
    return [
        {
            "source": rule.name,
            "queries": list(rule.queries),
            "probe": rule.probe,
            "markers": list(rule.markers),
        }
        for rule in sorted(selected.values(), key=lambda item: item.name)
    ]
