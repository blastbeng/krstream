"""The add-on keeps itself current, at launch, without a click.

A Kodi plugin is allowed to replace its own files while it runs; that was measured on Kodi 21.3 on
the target box, not assumed (the numbers are in ``docs/en/self-update.md``). So the whole mechanism
is four steps, all inside the add-on:

1. read the published catalogue (``addons.xml`` from the Pages repository) and the version it lists
   for this add-on;
2. if that version is newer than the running one, download the matching zip over HTTPS;
3. unpack it over the running add-on's own directory, clearing stale bytecode;
4. ask Kodi to rescan local add-ons, so the new version is reported immediately.

``Kodi's own installer`` stays untouched: with *Update automatically* on a fresh install it can sit a
day behind, it checks every six hours on its own clock, and reaching it from a plugin needs either a
modal file browser or a settings write. This lane is one conditional HTTPS request per interval, no
dialog, no Kodi setting changed. What it does change is the add-on's own code: the setting
``self_update`` turns it off, and the version the catalogue must beat.

Nothing here is source-specific and nothing here talks to the backend.
"""

from __future__ import annotations

import io
import os
import shutil
import zipfile
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
from xml.etree import ElementTree

import xbmc

from krstream import __version__
from krstream.transport import Session, TransportError

ADDON_ID = "plugin.video.krstream"
# Our own published repository, rebuilt from every release by the docs workflow. Public by design.
MANIFEST_URL = "https://blastbeng.github.io/krstream/repo/addons.xml"
USER_AGENT = f"krstream-addon/{__version__} (+https://github.com/blastbeng/krstream)"

# Six hours: the rate Kodi itself would use, so the add-on never asks more often than the box's own
# updater would, and the Pages site sees one request per installation per interval.
CHECK_INTERVAL = 6 * 60 * 60
TIMEOUT = 15
# A whole add-on is tens of kilobytes; this only stops a wrong URL from filling the box's storage.
PACKAGE_LIMIT = 8 * 1024 * 1024

# state.json keys, so a failed check does not turn into a request per menu open.
CHECKED_KEY = "selfupdate_checked"
VERSION_KEY = "selfupdate_version"

SETTING = "self_update"


class SelfUpdateError(RuntimeError):
    """One failure shape: whatever went wrong, the add-on goes on working with what it has."""


class Outcome(NamedTuple):
    installed: bool
    version: str
    reason: str  # installed | current | disabled | throttled | failed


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


def published_version(manifest: str, addon_id: str = ADDON_ID) -> str:
    """The version the catalogue lists for this add-on; empty when it does not list it."""
    try:
        root = ElementTree.fromstring(manifest)
    except ElementTree.ParseError as error:
        raise SelfUpdateError(f"catalogue is not readable: {error}") from error
    for addon in root.iter("addon"):
        if addon.get("id") == addon_id:
            return (addon.get("version") or "").strip()
    return ""


def package_url(version: str, addon_id: str = ADDON_ID, manifest_url: str = MANIFEST_URL) -> str:
    """Where the repository keeps the zip: ``<dir>/<addon-id>/<addon-id>-<version>.zip``."""
    base = manifest_url.rsplit("/", 1)[0]
    return f"{base}/{addon_id}/{addon_id}-{version}.zip"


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
        raise SelfUpdateError(f"package says {declared or 'no version'}, catalogue says {version}")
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


def _fetch(url: str) -> bytes:
    # The catalogue is public and is fetched directly: a borrowed proxy in the environment (see
    # ``kodiproxy``) belongs to a stream, never to this check, and the transport ignores it.
    try:
        response = Session().get(url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    except TransportError as error:
        raise SelfUpdateError(f"{url} could not be read: {error}") from error
    if response.status_code != 200:
        raise SelfUpdateError(f"{url} answered {response.status_code}")
    return response.content


def _parse_moment(text) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text)).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


class Updater:
    """One check per interval, at launch, from inside the running add-on."""

    def __init__(
        self,
        addon,
        cursor,
        *,
        fetch: Callable[[str], bytes] | None = None,
        log: Callable[..., None] | None = None,
        now: Callable[[], datetime] | None = None,
        rescan: Callable[[], None] | None = None,
        manifest_url: str = MANIFEST_URL,
        interval: int = CHECK_INTERVAL,
        addon_id: str = ADDON_ID,
    ) -> None:
        self.addon = addon
        self.cursor = cursor
        self._fetch = fetch or _fetch
        self._log = log or (lambda *_args, **_kwargs: None)
        self._now = now or (lambda: datetime.now(timezone.utc).replace(tzinfo=None))
        self._rescan = rescan or (lambda: xbmc.executebuiltin("UpdateLocalAddons"))
        self.manifest_url = manifest_url
        self.interval = interval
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

    def due(self) -> bool:
        last = _parse_moment(self.cursor.get(CHECKED_KEY))
        if last is None:
            return True
        return self._now() - last >= timedelta(seconds=self.interval)

    # -- the check ---------------------------------------------------------

    def run(self) -> Outcome:
        running = self.running_version()
        if not self.enabled():
            return Outcome(False, running, "disabled")
        if not self.due():
            return Outcome(False, running, "throttled")
        try:
            return self._check(running)
        except SelfUpdateError as error:
            self._mark_checked()
            self._log(f"self-update failed: {error}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")
        except Exception as error:  # noqa: BLE001 - the menu must survive anything here
            self._mark_checked()
            self._log(f"self-update failed: {error!r}", xbmc.LOGWARNING)
            return Outcome(False, running, "failed")

    def _check(self, running: str) -> Outcome:
        manifest = self._fetch(self.manifest_url)
        published = published_version(manifest.decode("utf-8", "replace"), self.addon_id)
        if not published:
            self._mark_checked()
            self._log("self-update: catalogue does not list this add-on", xbmc.LOGWARNING)
            return Outcome(False, running, "current")
        if not is_newer(published, running):
            self._mark_checked()
            self._log(f"self-update: running {running}, published {published}")
            return Outcome(False, running, "current")
        target = self.target_dir()
        if not target:
            raise SelfUpdateError("the add-on directory is unknown")
        self._log(f"self-update: {running} -> {published}")
        payload = self._fetch(package_url(published, self.addon_id, self.manifest_url))
        if len(payload) > PACKAGE_LIMIT:
            raise SelfUpdateError(f"package is {len(payload)} bytes, over the limit")
        files = read_package(payload, published, self.addon_id)
        written = install(files, target)
        self._rescan()
        self.cursor.set(**{CHECKED_KEY: self._stamp(), VERSION_KEY: published})
        self._log(f"self-update: wrote {written} files for {published}, Kodi rescans local add-ons")
        return Outcome(True, published, "installed")

    def _mark_checked(self) -> None:
        # A state file we cannot write only costs a second check later on.
        with suppress(Exception):
            self.cursor.set(**{CHECKED_KEY: self._stamp()})

    def _stamp(self) -> str:
        return self._now().replace(microsecond=0).isoformat()
