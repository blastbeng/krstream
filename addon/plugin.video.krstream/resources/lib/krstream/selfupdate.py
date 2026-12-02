"""The add-on keeps itself current: when Kodi starts, and every time it is opened.

A Kodi plugin is allowed to replace its own files while it runs; that was measured on Kodi 21.3 on
the target box, not assumed. Kodi starts the add-on's service at login, so the service checks first;
opening the add-on checks again. The mechanism is four steps, all inside the add-on:

1. read the version published with the newest GitHub release (a tiny ``version.txt`` asset);
2. if that version is newer than the running one, download the matching add-on zip over HTTPS;
3. verify its sha256 and unpack it over the running add-on's own directory, clearing stale bytecode;
4. ask Kodi to rescan local add-ons, so the new version is reported immediately.

The installer zip under the Pages ``/repo`` path is the bootstrap that gets the add-on onto a box in
the first place; after that this lane is what keeps it current. Nothing here is source-specific and
nothing here talks to the backend.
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
from typing import NamedTuple
from xml.etree import ElementTree

import xbmc

from krstream import __version__
from krstream.transport import Session, TransportError

ADDON_ID = "plugin.video.krstream"

# Our own published release assets, public by design. ``latest/download`` resolves to the newest
# published (non-prerelease) release, so the add-on needs no API call and no rate-limited token.
RELEASES = "https://github.com/blastbeng/krstream/releases/latest/download"
VERSION_URL = f"{RELEASES}/version.txt"
PACKAGE_URL = f"{RELEASES}/{ADDON_ID}.zip"
CHECKSUM_URL = f"{RELEASES}/{ADDON_ID}.zip.sha256"
USER_AGENT = f"krstream-addon/{__version__} (+https://github.com/blastbeng/krstream)"

TIMEOUT = 15
# A whole add-on is tens of kilobytes; this only stops a wrong URL from filling the box's storage.
PACKAGE_LIMIT = 8 * 1024 * 1024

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


def read_package(payload: bytes, version: str, addon_id: str = ADDON_ID) -> dict[str, bytes]:
    """Unpack a downloaded zip into ``{relative path: bytes}``, refusing anything unexpected."""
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
        package_url: str = PACKAGE_URL,
        checksum_url: str = CHECKSUM_URL,
        addon_id: str = ADDON_ID,
    ) -> None:
        self.addon = addon
        self.cursor = cursor
        self._fetch = fetch or fetch_url
        self._log = log or (lambda *_args, **_kwargs: None)
        self._now = now or (lambda: datetime.now(timezone.utc).replace(tzinfo=None))
        self._rescan = rescan or (lambda: xbmc.executebuiltin("UpdateLocalAddons"))
        self.version_url = version_url
        self.package_url = package_url
        self.checksum_url = checksum_url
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
            return (self.addon.getAddonInfo("path") or "").strip()
        except Exception:  # noqa: BLE001 - same
            return ""

    # -- the check ---------------------------------------------------------

    def run(self, *, force: bool = False) -> Outcome:
        """Install the published release when it is newer, or unconditionally with ``force``.

        ``force`` is what the installer bootstrap uses: the bootstrap carries the same version as
        the release it installs, so a version comparison alone would leave it a bootstrap.
        """
        running = self.running_version()
        if not force and not self.enabled():
            return Outcome(False, running, "disabled")
        try:
            return self._check(running, force=force)
        except SelfUpdateError as error:
            self._mark_checked()
            self._log(f"self-update failed: {error}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")
        except Exception as error:  # noqa: BLE001 - the menu must survive anything here
            self._mark_checked()
            self._log(f"self-update failed: {error!r}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")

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
        payload = self._fetch(self.package_url)
        if len(payload) > PACKAGE_LIMIT:
            raise SelfUpdateError(f"package is {len(payload)} bytes, over the limit")
        verify_checksum(payload, expected_checksum(self._fetch(self.checksum_url)))
        return read_package(payload, version, self.addon_id)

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
