"""The add-on keeps itself current: when Kodi starts, and every time it is opened.

A Kodi plugin is allowed to replace its own files while it runs; that was measured on Kodi 21.3 on
the target box, not assumed. Kodi starts the add-on's service at login, so the service checks first;
opening the add-on checks again. The mechanism is four steps, all inside the add-on:

1. read the version published with the newest GitHub release (a tiny ``version.txt`` asset);
2. if that version is newer than the running one, download the release's single Kodi artifact,
   ``krstream-installer.zip``, over HTTPS — the Release asset first, and the byte-identical copy
   in the documentation site's browsable ``/repo/`` directory if that asset cannot be read;
3. verify its sha256 and unpack the ``plugin.video.krstream`` package inside it over the running
   add-on's own directory, clearing stale bytecode;
4. ask Kodi to rescan local add-ons, so the new version is reported immediately, and show one
   notification saying which version is now running, carrying the add-on's own icon.

The announcement lives here, beside the install, so it is made once for both triggers — the service
at Kodi's start and the add-on's own menu — never twice and never only on one of them. Its text is
localised like everything else the add-on draws: the explicit setting wins, ``auto`` follows Kodi's
language, and a language we do not ship reads in English (see :mod:`krstream.i18n`).

The artifact is the add-on: the same zip installs krstream onto a clean box in the first place, and
this lane keeps it current. Nothing here is source-specific, nothing talks to the backend.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import shutil
import zipfile
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

import xbmc

from krstream import __version__, i18n
from krstream.transport import Session, TransportError

ADDON_ID = "plugin.video.krstream"


# Our own published release assets, public by design. ``latest/download`` resolves to the newest
# published (non-prerelease) release, so the add-on needs no API call and no rate-limited token.
RELEASES = "https://github.com/blastbeng/krstream/releases/latest/download"
INSTALLER = "krstream-installer.zip"
VERSION_URL = f"{RELEASES}/version.txt"
INSTALLER_URL = f"{RELEASES}/{INSTALLER}"
INSTALLER_CHECKSUM_URL = f"{INSTALLER_URL}.sha256"

# The same CI-built file is mirrored in the documentation site's browsable directory. It is a
# location, never a second artifact: same bytes, same checksum. If the Release asset cannot be
# fetched, the add-on reads the mirror and validates it exactly the same way.
PAGES = "https://blastbeng.github.io/krstream/repo"
PAGES_INSTALLER_URL = f"{PAGES}/{INSTALLER}"
PAGES_CHECKSUM_URL = f"{PAGES_INSTALLER_URL}.sha256"
USER_AGENT = f"krstream-addon/{__version__} (+https://github.com/blastbeng/krstream)"


TIMEOUT = 15
# The installer carries the whole add-on; this only stops a wrong URL from filling the box's storage.
PACKAGE_LIMIT = 32 * 1024 * 1024

# state.json keys: the last check and the version it installed, for the log and for support.
CHECKED_KEY = "selfupdate_checked"
VERSION_KEY = "selfupdate_version"

SETTING = "self_update"

_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+)*$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class SelfUpdateError(RuntimeError):
    """One failure shape: whatever went wrong, the add-on goes on working with what it has."""


class Outcome(NamedTuple):
    installed: bool
    version: str
    reason: str  # installed | current | disabled | failed


# The string id of the announcement: "krstream updated to version %s" in the three catalogues.
UPDATE_NOTICE = 30047
NOTICE_SECONDS = 5000


def addon_icon() -> str:
    """The image the add-on itself declares, so the notice is recognisable at a glance.

    It is the shipped ``icon.png`` beside :mod:`addon.xml`, not a skin icon and not a download:
    the path is read from where this module actually lives, which is the same directory tree the
    self-update just rewrote. Empty when the file is absent, so the caller can fall back.
    """
    path = Path(__file__).resolve().parents[3] / "icon.png"
    return str(path) if path.is_file() else ""


def update_message(addon, version: str) -> str:
    """The announcement in the language the add-on speaks, with Kodi as the floor under English.

    The rule is the one the whole client follows (:mod:`krstream.i18n`): an explicit ``language``
    setting wins, ``auto`` follows the language Kodi is running in, and anything we do not ship —
    a Kodi in French, a missing catalogue entry — reads in English.
    """
    try:
        setting = addon.getSetting("language") or ""
    except Exception:  # noqa: BLE001 - a settings API that cannot answer still gets a message
        setting = ""
    try:
        kodi_language = xbmc.getLanguage(xbmc.ISO_639_1) or ""
    except Exception:  # noqa: BLE001 - same
        kodi_language = ""
    text = i18n.lookup(setting, UPDATE_NOTICE, kodi_language)
    if not text:
        try:
            text = addon.getLocalizedString(UPDATE_NOTICE)
        except Exception:  # noqa: BLE001 - same
            text = ""
    text = text or "krstream updated to version %s"
    try:
        return text % version
    except TypeError:
        return text


def announce_update(addon, version: str, log=None) -> None:
    """Tell the user, once, that the add-on has replaced its own files.

    A notification is the whole point of the lane's silence otherwise: the files change and nothing
    on screen says so. It carries the add-on's own icon, so it is recognisable as krstream and not
    as a generic information notice. A build without a GUI, or a notification Kodi refuses, is
    logged instead — an announcement must never be able to break the update that already succeeded.
    """
    text = update_message(addon, version)
    if log is not None:
        log(f"self-update: {text}", xbmc.LOGINFO)
    try:
        import xbmcgui

        icon = addon_icon() or xbmcgui.NOTIFICATION_INFO
        xbmcgui.Dialog().notification("krstream", text, icon, NOTICE_SECONDS)
    except Exception as error:  # noqa: BLE001 - an announcement is never worth a failure
        if log is not None:
            log(f"self-update: notification not shown: {error!r}", xbmc.LOGWARNING)


def version_key(text: str) -> tuple[int, ...]:
    """``"0.18.0"`` → ``(0, 18, 0)``; anything unparseable sorts as zero, never as a crash."""
    parts: list[int] = []
    for chunk in str(text or "").split("."):
        digits = ""
        for character in chunk.strip():
            if not character.isdigit():
                break
            digits += character
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    left, right = version_key(candidate), version_key(current)
    if not left:
        return False
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def published_version(payload: bytes) -> str:
    """The version in the release's ``version.txt``; a malformed answer installs nothing."""
    text = payload.decode("utf-8", "replace").strip()
    if not _VERSION.match(text):
        raise SelfUpdateError(f"published version is not readable: {text[:40]!r}")
    return text


def expected_checksum(payload: bytes) -> str:
    """The sha256 from a ``<hash>  <file>`` checksum file, or an error."""
    text = payload.decode("utf-8", "replace").strip()
    token = text.split()[0] if text else ""
    if not _SHA256.match(token):
        raise SelfUpdateError("the published checksum is not readable")
    return token.lower()


def verify_checksum(package: bytes, expected: str) -> None:
    digest = hashlib.sha256(package).hexdigest()
    if not hmac.compare_digest(digest, expected):
        raise SelfUpdateError("package checksum does not match the published one")


def _safe_member(name: str, addon_id: str) -> str:
    """The path inside the add-on this zip entry writes, refusing anything that escapes it."""
    clean = name.replace("\\", "/").lstrip("/")
    prefix = addon_id + "/"
    if not clean.startswith(prefix):
        raise SelfUpdateError(f"package entry outside {addon_id}: {name}")
    relative = clean[len(prefix) :]
    parts = [part for part in relative.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        raise SelfUpdateError(f"package entry is not a file path: {name}")
    return "/".join(parts)


def _unpack(payload: bytes, addon_id: str) -> dict[str, bytes]:
    """Every file of a zip under ``<addon_id>/``, with the prefix removed."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as error:
        raise SelfUpdateError(f"package is not a zip: {error}") from error
    files: dict[str, bytes] = {}
    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            files[_safe_member(info.filename, addon_id)] = archive.read(info)
    if not files:
        raise SelfUpdateError("package is empty")
    return files


def read_package(payload: bytes, version: str, addon_id: str = ADDON_ID) -> dict[str, bytes]:
    """Unpack an add-on zip into ``{relative path: bytes}``, refusing anything unexpected."""
    files = _unpack(payload, addon_id)
    for required in ("addon.xml", "default.py"):
        if required not in files:
            raise SelfUpdateError(f"package has no {required}")
    try:
        declared = ElementTree.fromstring(files["addon.xml"]).get("version") or ""
    except ElementTree.ParseError as error:
        raise SelfUpdateError(f"package addon.xml is not readable: {error}") from error
    if declared.strip() != version:
        raise SelfUpdateError(f"package says {declared or 'no version'}, release says {version}")
    return files


def _drop_bytecode(target: str) -> None:
    """Stale ``__pycache__`` would keep the old modules loadable; a fresh start must not see them."""
    for folder, directories, _files in os.walk(target):
        if "__pycache__" in directories:
            shutil.rmtree(os.path.join(folder, "__pycache__"), ignore_errors=True)
            directories.remove("__pycache__")


def _restore(target: str, previous: dict[str, bytes | None]) -> None:
    """Put back what was there before the failed write; a rollback error is not worth a second one."""
    for relative, payload in previous.items():
        path = os.path.join(target, *relative.split("/"))
        try:
            if payload is None:
                os.remove(path)
                continue
            with open(path, "wb") as handle:
                handle.write(payload)
        except OSError:
            continue


def install(files: dict[str, bytes], target: str) -> int:
    """Write the package over the add-on directory, restoring what was there if a write fails."""
    root = str(target).rstrip("/")
    if not root:
        raise SelfUpdateError("add-on directory is unknown")
    previous: dict[str, bytes | None] = {}
    try:
        for relative, payload in files.items():
            path = os.path.join(root, *relative.split("/"))
            previous[relative] = None
            if os.path.isfile(path):
                with open(path, "rb") as handle:
                    previous[relative] = handle.read()
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(payload)
    except OSError as error:
        _restore(root, previous)
        raise SelfUpdateError(f"could not write the package: {error}") from error
    _drop_bytecode(root)
    return len(files)


def fetch_url(url: str) -> bytes:
    # The release assets are public and are fetched directly: a borrowed proxy in the environment
    # (see ``kodiproxy``) belongs to a stream, never to this check, and the transport ignores it.
    try:
        response = Session().get(url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    except TransportError as error:
        raise SelfUpdateError(f"{url} could not be read: {error}") from error
    if response.status_code != 200:
        raise SelfUpdateError(f"{url} answered {response.status_code}")
    return response.content


def _fetch(url: str) -> bytes:
    """The default the Updater reads through, so a test can answer it without the network."""
    return fetch_url(url)


class Updater:
    """The release check: once when Kodi starts, and once every time the add-on is opened."""

    def __init__(
        self,
        addon,
        cursor=None,
        *,
        fetch: Callable[[str], bytes] | None = None,
        log: Callable[..., None] | None = None,
        now: Callable[[], datetime] | None = None,
        rescan: Callable[[], None] | None = None,
        version_url: str = VERSION_URL,
        installer_url: str = INSTALLER_URL,
        checksum_url: str = INSTALLER_CHECKSUM_URL,
        pages_installer_url: str = PAGES_INSTALLER_URL,
        pages_checksum_url: str = PAGES_CHECKSUM_URL,
        addon_id: str = ADDON_ID,
    ) -> None:
        self.addon = addon
        self.cursor = cursor
        self._fetch = fetch or _fetch
        self._log = log or (lambda *_args, **_kwargs: None)
        self._now = now or (lambda: datetime.now(timezone.utc).replace(tzinfo=None))
        self._rescan = rescan or (lambda: xbmc.executebuiltin("UpdateLocalAddons"))
        self.version_url = version_url
        self.installer_url = installer_url
        self.checksum_url = checksum_url
        self.pages_installer_url = pages_installer_url
        self.pages_checksum_url = pages_checksum_url
        self.addon_id = addon_id

    # -- what it asks the installation ------------------------------------

    def enabled(self) -> bool:
        value = (self.addon.getSetting(SETTING) or "").strip().lower()
        return value not in ("false", "no", "0", "off")

    def running_version(self) -> str:
        try:
            return (self.addon.getAddonInfo("version") or "").strip()
        except Exception:  # noqa: BLE001 - an old API must not break the launch
            return ""

    def target_dir(self) -> str:
        try:
            path = (self.addon.getAddonInfo("path") or "").strip()
        except Exception:  # noqa: BLE001 - same
            return ""
        if not path.startswith("special://"):
            return path
        import xbmcvfs

        try:
            return (xbmcvfs.translatePath(path) or "").strip()
        except Exception:  # noqa: BLE001 - an untranslatable path is treated as unknown
            return ""

    # -- the check ---------------------------------------------------------

    def run(self, *, force: bool = False) -> Outcome:
        """Install the published release when it is newer, or unconditionally with ``force``.

        ``force`` skips the version comparison; the bootstrap no longer needs it (it installs the
        payload bundled in its own zip), but it keeps the seam reachable for a manual repair.
        """
        running = self.running_version()
        if not force and not self.enabled():
            return Outcome(False, running, "disabled")
        try:
            outcome = self._check(running, force=force)
        except SelfUpdateError as error:
            self._mark_checked()
            self._log(f"self-update failed: {error}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")
        except Exception as error:  # noqa: BLE001 - the menu must survive anything here
            self._mark_checked()
            self._log(f"self-update failed: {error!r}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")
        if outcome.installed:
            # The files are already in place; the user is told here, once, whichever trigger ran.
            announce_update(self.addon, outcome.version, self._log)
        return outcome

    def _check(self, running: str, *, force: bool) -> Outcome:
        published = published_version(self._fetch(self.version_url))
        if not force and not is_newer(published, running):
            self._mark_checked()
            self._log(f"self-update: running {running}, published {published}")
            return Outcome(False, running, "current")
        target = self.target_dir()
        if not target:
            raise SelfUpdateError("the add-on directory is unknown")
        self._log(f"self-update: {running} -> {published}")
        files = self._package(published)
        written = install(files, target)
        self._rescan()
        self._record(published)
        self._log(f"self-update: wrote {written} files for {published}, Kodi rescans local add-ons")
        return Outcome(True, published, "installed")

    def _package(self, version: str) -> dict[str, bytes]:
        payload, published = self._download()
        verify_checksum(payload, published)
        return read_package(payload, version, self.addon_id)

    def _download(self) -> tuple[bytes, str]:
        """The installer and its published checksum: the Release asset first, then the mirror.

        Only a download that cannot be read falls through. A package that arrived but does not
        validate is never retried from the mirror: it would be the same bytes, and a mismatch is
        an answer, not a location problem.
        """
        problems: list[str] = []
        copies = (
            ("release", self.installer_url, self.checksum_url),
            ("mirror", self.pages_installer_url, self.pages_checksum_url),
        )
        for name, installer_url, checksum_url in copies:
            try:
                payload = self._fetch(installer_url)
                if len(payload) > PACKAGE_LIMIT:
                    raise SelfUpdateError(f"installer is {len(payload)} bytes, over the limit")
                published = expected_checksum(self._fetch(checksum_url))
                return payload, published
            except SelfUpdateError as error:
                problems.append(f"{name}: {error}")
                if name == "release":
                    self._log(
                        f"self-update: release download failed ({error}); trying the mirror",
                        xbmc.LOGWARNING,
                    )
        raise SelfUpdateError("no published copy could be read (" + "; ".join(problems) + ")")

    def _mark_checked(self) -> None:
        if self.cursor is None:
            return
        # A state file we cannot write only costs a lost log line.
        with suppress(Exception):
            self.cursor.set(**{CHECKED_KEY: self._stamp()})

    def _record(self, version: str) -> None:
        if self.cursor is None:
            return
        with suppress(Exception):
            self.cursor.set(**{CHECKED_KEY: self._stamp(), VERSION_KEY: version})

    def _stamp(self) -> str:
        return self._now().replace(microsecond=0).isoformat()


def install_latest(addon, cursor=None, *, force: bool = False, **kwargs) -> Outcome:
    """Install the release published now; the installer bootstrap's entry point."""
    return Updater(addon, cursor, **kwargs).run(force=force)
