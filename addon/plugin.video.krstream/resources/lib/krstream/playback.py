"""What one way to play looks like to Kodi, and the note the service reads back.

A click has two halves. The plugin answers Kodi's request with the first way to play, which is what
makes Kodi open the stream and say nothing else. From that moment the plugin's script is gone: Kodi
stops it as soon as the item is resolved, which was measured on the box — not one line after
``setResolvedUrl`` ever ran. The second half therefore belongs to the add-on's service, and the two
halves talk through the small note this module writes and reads: which item is playing, on which way,
and which ways were already reported dead.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

import xbmc
import xbmcgui
import xbmcvfs

INPUTSTREAM = "inputstream.adaptive"
# ``license_key`` is "<license url>|<headers for the licence request>|<challenge>|<response type>",
# and the challenge placeholder is what inputstream.adaptive fills in with the CDM's own data.
LICENSE_KEY_FORMAT = "{}|{}|R{{SSM}}|"
MANIFEST_TYPES = {".m3u8": "hls", ".mpd": "mpd", ".ism": "smooth"}
RECORD_NAME = "handover.json"


def profile_path(addon) -> str:
    """The add-on profile directory, where the note and the cursor live."""
    raw = addon.getAddonInfo("profile")
    try:
        return xbmcvfs.translatePath(raw)
    except AttributeError:  # very old Kodi exposed it on xbmc
        return xbmc.translatePath(raw)


def header_pairs(headers: dict, *, encode: bool = False) -> str:
    """The ``Key=value&Key2=value2`` form, in a stable order so a cached answer looks the same."""
    pairs = [
        f"{key}={quote_plus(value) if encode else value}"
        for key, value in sorted((headers or {}).items())
        if isinstance(key, str) and isinstance(value, str) and value
    ]
    return "&".join(pairs)


def with_headers(url: str, headers: dict) -> str:
    """Kodi's ffmpeg input accepts ``url|Header=value&Header=value`` for a direct stream."""
    pairs = header_pairs(headers)
    return url if not pairs else url + "|" + pairs


def manifest_type(url: str, declared: str | None) -> str | None:
    """Which manifest Kodi is being handed: the payload decides, the extension is the fallback."""
    if declared:
        return declared
    path = urlsplit(url).path.lower()
    for suffix, kind in MANIFEST_TYPES.items():
        if path.endswith(suffix):
            return kind
    return None


def drm_fields(drm: dict) -> tuple[str, str, dict, str | None]:
    """Licence address, key system, extra licence headers and manifest type, as the payload gives them."""
    license_url = drm.get("license_url") if isinstance(drm.get("license_url"), str) else ""
    keysystem = drm.get("keysystem") if isinstance(drm.get("keysystem"), str) else ""
    license_headers = (
        drm.get("license_headers") if isinstance(drm.get("license_headers"), dict) else {}
    )
    declared = drm.get("manifest_type") if isinstance(drm.get("manifest_type"), str) else None
    return license_url, keysystem, license_headers, declared


def subtitle_paths(subtitles) -> list[str]:
    """Subtitle addresses the backend handed over, in the order it listed them."""
    paths: list[str] = []
    for subtitle in subtitles or []:
        if not isinstance(subtitle, dict):
            continue
        url = subtitle.get("url")
        if isinstance(url, str) and url:
            paths.append(url)
    return paths


def apply_drm(item, url: str, drm: dict, headers: dict) -> int | None:
    """Set the properties that let the player open a DRM manifest and fetch its own licence.

    Returns the id of the message explaining why the hand-over cannot happen, or ``None``.
    """
    license_url, keysystem, license_headers, declared = drm_fields(drm)
    if not license_url:
        return 30029
    manifest = manifest_type(url, declared)
    if manifest is None:
        return 30024
    item.setContentLookup(False)
    item.setProperty("inputstream", INPUTSTREAM)
    item.setProperty(f"{INPUTSTREAM}.manifest_type", manifest)
    if keysystem:
        item.setProperty(f"{INPUTSTREAM}.license_type", keysystem)
    item.setProperty(
        f"{INPUTSTREAM}.license_key",
        LICENSE_KEY_FORMAT.format(license_url, header_pairs(license_headers, encode=True)),
    )
    stream_headers = header_pairs(headers, encode=True)
    if stream_headers:
        item.setProperty(f"{INPUTSTREAM}.stream_headers", stream_headers)
    return None


def rung_name(label) -> str:
    """Which rung of the ladder a route label names, with no address and no token in it.

    A label is minted by the service and echoed back verbatim, because it is the only name that
    tells one pool route from the next (see ``_method_label``); for a pool or a tunnel route it
    carries the exit that was tried, which is runtime data (§13.3) and never a log line's business
    (§11 keeps the log redacted whatever the verbosity). What is left is the kind: ``direct``,
    ``relay``, ``relay-proxy:sticky``, ``relay-vpn:KR`` — enough to read a fallback, useless as an
    address.
    """
    head, _, rest = str(label or "").partition(":")
    head = head.strip().lower()
    if head in ("relay-proxy", "proxy"):
        # ``relay-proxy:sticky 203.0.113.9:8080`` / ``proxy:sticky 203.0.113.9:8080``: the word
        # before the address says what kind of route it was. Anything that is not a plain word is
        # dropped, so an address can never survive as if it were the kind.
        kind = rest.strip().split(" ", 1)[0].split(":", 1)[0].strip().lower()
        if kind.isalpha():
            return f"{head}:{kind}"
        return head
    if head == "relay-vpn":
        # The country of a tunnel is what makes it readable, and what §9.2b.9 asks to keep.
        country = rest.strip().split(":", 1)[0].strip().upper()
        return f"relay-vpn:{country}" if country.isalpha() else "relay-vpn"
    if head in ("relay-alt", "alt"):
        kind = rest.strip().split(":", 1)[0].strip().lower()
        return f"{head}:{kind}" if kind.isalpha() else head
    return head or "?"


def build_item(method: dict, *, title: str | None = None) -> tuple[object | None, int | None]:
    """The Kodi item for one way to play, or the message id that says why it cannot be built."""
    url = method.get("url") if isinstance(method.get("url"), str) else ""
    if not url:
        return None, 30031
    headers = dict(method.get("headers") or {}) if isinstance(method.get("headers"), dict) else {}
    tls = method.get("tls") if isinstance(method.get("tls"), dict) else None
    if tls is not None and tls.get("verify") is False:
        # The service proved this media host serves a certificate this box will not accept; Kodi
        # can be told to skip that check for this one address, and nothing else.
        headers["verifypeer"] = "false"
    drm = method.get("drm") if isinstance(method.get("drm"), dict) else None
    item = xbmcgui.ListItem(path=url if drm else with_headers(url, headers))
    item.setProperty("IsPlayable", "true")
    if drm:
        reason = apply_drm(item, url, drm, headers)
        if reason is not None:
            return None, reason
    subtitles = subtitle_paths(method.get("subtitles"))
    if subtitles:
        item.setSubtitles(subtitles)
    if title:
        item.setInfo("video", {"title": title})
    return item, None


# -- the note the service reads back ---------------------------------------


def _record_file(profile: str) -> Path:
    """The note's file, with Kodi's ``special://`` form turned into a real path."""
    try:
        profile = xbmcvfs.translatePath(profile)
    except AttributeError:  # very old Kodi exposed it on xbmc
        profile = xbmc.translatePath(profile)
    return Path(profile) / RECORD_NAME


# What the note carries. The service reads the item, the address Kodi was handed, the route's name
# and the routes already reported dead — nothing else. The method behind a route is where its
# capabilities live (a relay token, the source's headers, a session cookie), and a note is a file on
# disk: one click's credential must not outlive the click it belongs to (§9.2b.5, §13.1).
RECORD_KEYS = ("source", "id", "title", "url", "label", "tried", "replaces", "resume_at")


def write_record(profile: str, record: dict) -> None:
    """Leave the hand-over where the service can find it; a failure here costs the fallback only.

    Only the keys above are written, and the file is readable by its owner alone: it names the
    stream the device is playing, which is runtime data about one click, not something a backup or
    another account on the box has any use for.
    """
    kept = {key: record[key] for key in RECORD_KEYS if key in record}
    kept["written_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    path = _record_file(profile)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(kept, ensure_ascii=False))
        temporary.replace(path)
    except OSError:
        return


def read_record(profile: str) -> dict | None:
    """The hand-over in progress, or ``None`` when nothing is being played."""
    try:
        raw = _record_file(profile).read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        record = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(record, dict) or not record.get("url"):
        return None
    return record


def clear_record(profile: str) -> None:
    """Forget the hand-over: playback ended, on its own or because the user stopped it."""
    with_name = _record_file(profile)
    try:
        with_name.unlink()
    except OSError:
        return
