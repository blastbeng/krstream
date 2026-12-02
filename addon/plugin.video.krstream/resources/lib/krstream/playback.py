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


def write_record(profile: str, record: dict) -> None:
    """Leave the hand-over where the service can find it; a failure here costs the fallback only."""
    record = {**record, "written_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
    path = _record_file(profile)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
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
