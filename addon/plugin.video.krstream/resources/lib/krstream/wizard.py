"""The first-run wizard: language, backend address, optional extras, connection check (§11).

Runs before any menu on a fresh install (no backend address stored yet) and again whenever the
reset switch in the settings asks for it. Every answer is written to the add-on settings only when
the user confirms that step; a cancelled field, an invalid value or a failed connection check
never blanks, resets or replaces a stored value. A wizard opened again pre-fills what is stored.
"""

from __future__ import annotations

from contextlib import suppress
from urllib.parse import urlsplit

import xbmc
import xbmcgui

from krstream import i18n
from krstream.api import ApiError, normalize_base_url

# The documented default for a LAN install; the value the user confirms is what gets stored.
# It is a placeholder offered in the wizard, never a per-deployment setting in the tree.
DEFAULT_ADDRESS = (
    "krstream.local:8787"  # secret-check: allow (documented default, replaced by the wizard)
)

LANGUAGES = ("auto", "en", "ko", "it")
LANGUAGE_LABELS = (30040, 30041, 30042, 30043)

# The grouped extras, in the order they are offered; the last row finishes the wizard.
EXTRAS = (
    ("signin", 30126),
    ("cache", 30127),
    ("update", 30128),
    ("finish", 30129),
)

INPUT_PASSWORD = getattr(xbmcgui, "INPUT_PASSWORD", 0)


def due(addon, state) -> bool:
    """Whether the wizard must run before the next menu: reset switch, or a fresh install."""
    reset = (addon.getSetting("reset_wizard") or "").strip().lower()
    if reset in ("true", "1"):
        return True
    if state.get("wizard_done"):
        return False
    return not (addon.getSetting("backend_url") or "").strip()


class Wizard:
    def __init__(self, addon, *, check, state, log=None) -> None:
        self.addon = addon
        self.check = check
        self.state = state
        self._log = log or (
            lambda message, level=xbmc.LOGINFO: xbmc.log(f"[krstream] {message}", level)
        )
        self.dialog = xbmcgui.Dialog()

    # -- settings and text -------------------------------------------------

    def get(self, key: str, default: str = "") -> str:
        value = self.addon.getSetting(key)
        return default if value is None else value

    def put(self, key: str, value: str) -> None:
        self.addon.setSetting(key, value)

    def string(self, number: int) -> str:
        text = i18n.lookup(self.get("language"), number, xbmc.getLanguage(xbmc.ISO_639_1))
        if not text:
            with suppress(Exception):
                text = self.addon.getLocalizedString(number)
        return text or str(number)

    # -- the wizard --------------------------------------------------------

    def run(self) -> None:
        self.dialog.ok("krstream", self.string(30122))
        self._language()
        self._address()
        while True:
            rows = [self.string(label) for _, label in EXTRAS]
            pick = self.dialog.select(self.string(30125), rows, preselect=len(EXTRAS) - 1)
            if pick == 0:
                self._sign_in()
            elif pick == 1:
                self._cache_ttl()
            elif pick == 2:
                self._self_update()
            else:
                # "Finish and verify", or the extras menu dismissed with Back: both go to the
                # check instead of leaving the wizard half-open.
                self._verify()
                return

    def _language(self) -> None:
        current = (self.get("language", "auto") or "auto").strip().lower()
        preselect = LANGUAGES.index(current) if current in LANGUAGES else 0
        pick = self.dialog.select(
            self.string(30038),
            [self.string(number) for number in LANGUAGE_LABELS],
            preselect=preselect,
        )
        if 0 <= pick < len(LANGUAGES):
            # Written first: every later dialog reads the chosen language immediately.
            self.put("language", LANGUAGES[pick])

    def _address(self) -> None:
        stored = self.get("backend_url")
        prefill = stored or DEFAULT_ADDRESS
        while True:
            text = self.dialog.input(self.string(30123), defaultt=prefill)
            if not text:
                # Cancelled or empty: the stored address stays exactly as it was.
                return
            clean = text.strip().rstrip("/")
            if _usable(clean):
                if clean != stored:
                    self.put("backend_url", clean)
                return
            self.dialog.ok(self.string(30123), self.string(30124))
            # The field comes back with what was typed: a rejected address is never lost.
            prefill = text.strip()

    def _sign_in(self) -> None:
        method = self.get("auth_method", "api_key") or "api_key"
        pick = self.dialog.select(
            self.string(30067),
            [self.string(30069), self.string(30070)],
            preselect=1 if method == "password" else 0,
        )
        if pick not in (0, 1):
            return
        if pick == 0:
            self.put("auth_method", "api_key")
            # The qualifier is shown where the credential is typed (§11, §16.2).
            self.dialog.ok(self.string(30013), self.string(30014))
            value = self.dialog.input(self.string(30013), defaultt=self.get("api_key"))
            if value and value.strip():
                self.put("api_key", value.strip())
            return
        self.put("auth_method", "password")
        self.dialog.ok(self.string(30071), self.string(30073))
        username = self.dialog.input(self.string(30071), defaultt=self.get("username"))
        if username and username.strip():
            self.put("username", username.strip())
        self.dialog.ok(self.string(30072), self.string(30074))
        entered = self.dialog.input(
            self.string(30072), defaultt=self.get("password"), type=INPUT_PASSWORD
        )
        if entered:
            self.put("password", entered)

    def _cache_ttl(self) -> None:
        current = self.get("cache_ttl", "300") or "300"
        text = self.dialog.input(self.string(30016), defaultt=current)
        if not text:
            return
        try:
            value = int(text.strip())
        except ValueError:
            value = -1
        if not 0 <= value <= 3600:
            self.dialog.ok(self.string(30016), self.string(30130))
            return
        self.put("cache_ttl", str(value))

    def _self_update(self) -> None:
        current = (self.get("self_update", "true") or "true").strip().lower()
        preselect = 1 if current in ("false", "0", "off", "no") else 0
        pick = self.dialog.select(
            self.string(30045),
            [self.string(30131), self.string(30132)],
            preselect=preselect,
        )
        if pick == 0:
            self.put("self_update", "true")
        elif pick == 1:
            self.put("self_update", "false")

    def _verify(self) -> None:
        while True:
            try:
                self.check()
            except ApiError as error:
                self._log(f"setup check failed: {error.kind} status={error.status}")
                failure = self._failure(error)
                pick = self.dialog.select(failure, [self.string(30105), self.string(30134)])
                if pick == 0:
                    continue
                break
            except Exception as error:  # noqa: BLE001 - a check that breaks is a failed check
                self._log(f"setup check failed: {error!r}", xbmc.LOGWARNING)
                pick = self.dialog.select(
                    self.string(30007), [self.string(30105), self.string(30134)]
                )
                if pick == 0:
                    continue
                break
            # Verified: say so, and finish. No stored value was touched by the check.
            self.dialog.ok("krstream", self.string(30133))
            break
        self._done()

    def _done(self) -> None:
        self.state.set(wizard_done=True)
        if (self.get("reset_wizard", "false") or "").strip().lower() in ("true", "1"):
            self.put("reset_wizard", "false")

    def _failure(self, error: ApiError) -> str:
        if error.kind == "unauthorized":
            return self.string(30008)
        if error.kind == "unreachable":
            return self.string(30007)
        if error.kind == "not-configured":
            return self.string(30025)
        if error.kind == "busy":
            return self.string(30023)
        if error.kind == "http" and error.status == 404:
            return self.string(30009)
        if error.kind == "http":
            text = self.string(30022)
            with suppress(TypeError):
                text = text % error.status
            return text
        return self.string(30024)


def _usable(address: str) -> bool:
    """A host:port or a full http(s) base URL, with no path: what the client accepts."""
    try:
        normalized = normalize_base_url(address)
    except ApiError:
        return False
    parts = urlsplit(normalized)
    return (
        parts.scheme in ("http", "https")
        and bool(parts.netloc)
        and parts.path in ("", "/")
        and not parts.query
        and not parts.fragment
    )


def run(addon, *, check, state, log=None) -> None:
    Wizard(addon, check=check, state=state, log=log).run()
