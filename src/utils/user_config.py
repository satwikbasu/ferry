"""Tiny JSON-backed user settings store.

Holds the few values the user should only ever have to enter once, most
importantly their own Spotify Client ID (the Client ID wizard). It lives under ``~/.ferry/`` (``app_config.APP_DATA_DIR``),
never in the repo. A Client ID is a public identifier, not a secret (PKCE uses
no client secret), so the file is plain JSON; tokens stay Fernet-encrypted by
``TokenManager``.

Shape of ``user_config.json``::

    {"spotify_client_id": "<32 lowercase hex characters>"}
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

from config import app_config

logger = logging.getLogger(__name__)

CONFIG_FILE_NAME = "user_config.json"
SPOTIFY_CLIENT_ID_KEY = "spotify_client_id"
INCLUDE_LIKED_SONGS_KEY = "include_liked_songs"
# Settings > Appearance: "light" | "dark" | "system" (default).
APPEARANCE_KEY = "appearance"
# Settings > Matching: minimum match score, 60-95 (default app_config.DEFAULT_MATCH_THRESHOLD).
MATCH_THRESHOLD_KEY = "match_threshold"
MATCH_THRESHOLD_MIN = 60
MATCH_THRESHOLD_MAX = 95
# Settings > Notifications: desktop notifications on/off (default on).
NOTIFICATIONS_KEY = "notifications_enabled"
# Settings > About: opt-outable update checks against GitHub Releases (default on).
AUTO_UPDATE_CHECK_KEY = "auto_update_check"
LAST_UPDATE_CHECK_AT_KEY = "last_update_check_at"
UPDATE_BACKOFF_UNTIL_KEY = "update_backoff_until"
CACHED_UPDATE_KEY = "cached_update"
# Browser helper fingerprint tracking (for post-update reload notice).
LAST_SEEN_EXT_VERSION_KEY = "last_seen_extension_version"
LAST_SEEN_EXT_HASH_KEY = "last_seen_extension_hash"
PRE_UPDATE_EXT_VERSION_KEY = "pre_update_extension_version"
PRE_UPDATE_EXT_HASH_KEY = "pre_update_extension_hash"
EXT_RELOAD_PENDING_HASH_KEY = "extension_reload_pending_hash"
APPEARANCE_CHOICES = ("light", "dark", "system")

_CLIENT_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def config_path() -> Path:
    """Path of the settings file (resolved on every call so tests can redirect it)."""
    return Path(app_config.APP_DATA_DIR) / CONFIG_FILE_NAME


def clean_client_id(value: Optional[str]) -> str:
    """Trim surrounding whitespace from a pasted Client ID."""
    return (value or "").strip()


def is_valid_client_id(value: Optional[str]) -> bool:
    """True when the trimmed value is exactly 32 lowercase hex characters."""
    return bool(_CLIENT_ID_RE.match(clean_client_id(value)))


def load() -> Dict[str, Any]:
    """Read all settings. A missing or corrupt file yields an empty dict."""
    try:
        with open(config_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning("Could not read user config, ignoring it: %s", e)
        return {}


def _save(data: Dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def get(key: str, default: Any = None) -> Any:
    """Return one stored value, or ``default``."""
    return load().get(key, default)


def set(key: str, value: Any) -> None:  # noqa: A001 - mirrors dict-style API
    """Store one value (atomic write)."""
    data = load()
    data[key] = value
    _save(data)


def remove(key: str) -> None:
    """Delete one value if present."""
    data = load()
    if key in data:
        del data[key]
        _save(data)


def clear() -> None:
    """Delete the settings file entirely."""
    try:
        config_path().unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning("Could not delete user config: %s", e)


def get_spotify_client_id() -> Optional[str]:
    """The saved Spotify Client ID, or None if none is saved or it is malformed."""
    value = get(SPOTIFY_CLIENT_ID_KEY)
    if isinstance(value, str) and is_valid_client_id(value):
        return clean_client_id(value)
    return None


def set_spotify_client_id(value: str) -> str:
    """Validate, trim and save the Spotify Client ID.

    Raises:
        ValueError: If the value is not 32 lowercase hex characters.
    """
    cleaned = clean_client_id(value)
    if not is_valid_client_id(cleaned):
        raise ValueError("Spotify Client ID must be 32 lowercase letters/numbers")
    set(SPOTIFY_CLIENT_ID_KEY, cleaned)
    return cleaned


def get_include_liked_songs() -> bool:
    """Whether Liked Songs is migrated as a playlist (default True)."""
    value = get(INCLUDE_LIKED_SONGS_KEY, True)
    return value if isinstance(value, bool) else True


def set_include_liked_songs(value: bool) -> None:
    """Remember the "Include Liked Songs" choice."""
    set(INCLUDE_LIKED_SONGS_KEY, bool(value))


def get_match_threshold() -> int:
    """Match threshold for the next migration, clamped to 60-95 (default 75)."""
    value = get(MATCH_THRESHOLD_KEY, app_config.DEFAULT_MATCH_THRESHOLD)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return app_config.DEFAULT_MATCH_THRESHOLD
    return max(MATCH_THRESHOLD_MIN, min(MATCH_THRESHOLD_MAX, int(round(value))))


def set_match_threshold(value: int) -> int:
    """Save the match threshold (clamped to 60-95) and return what was stored."""
    clamped = max(MATCH_THRESHOLD_MIN, min(MATCH_THRESHOLD_MAX, int(round(value))))
    set(MATCH_THRESHOLD_KEY, clamped)
    return clamped


def get_notifications_enabled() -> bool:
    """Whether desktop notifications are on (default True)."""
    value = get(NOTIFICATIONS_KEY, True)
    return value if isinstance(value, bool) else True


def set_notifications_enabled(value: bool) -> None:
    set(NOTIFICATIONS_KEY, bool(value))


def get_appearance() -> str:
    """'light' | 'dark' | 'system' (default; anything unknown is 'system')."""
    value = get(APPEARANCE_KEY, "system")
    return value if value in APPEARANCE_CHOICES else "system"


def _update_fields(updates: Dict[str, Any], removals: tuple = ()) -> None:
    """Apply several updates/removals in a single atomic file write."""
    data = load()
    for key, value in updates.items():
        data[key] = value
    for key in removals:
        data.pop(key, None)
    _save(data)


def get_auto_update_check() -> bool:
    """Whether automatic GitHub Releases update checks are enabled (default True)."""
    value = get(AUTO_UPDATE_CHECK_KEY, True)
    return value if isinstance(value, bool) else True


def set_auto_update_check(enabled: bool) -> None:
    set(AUTO_UPDATE_CHECK_KEY, bool(enabled))


def get_last_update_check_at() -> Optional[float]:
    """Epoch timestamp of the last completed update check, or None."""
    value = get(LAST_UPDATE_CHECK_AT_KEY)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def set_last_update_check_at(timestamp: float) -> None:
    set(LAST_UPDATE_CHECK_AT_KEY, float(timestamp))


def get_update_backoff_until() -> Optional[float]:
    """Epoch timestamp until which automatic update checks should wait."""
    value = get(UPDATE_BACKOFF_UNTIL_KEY)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def set_update_backoff_until(timestamp: Optional[float]) -> None:
    if timestamp is None:
        remove(UPDATE_BACKOFF_UNTIL_KEY)
    else:
        set(UPDATE_BACKOFF_UNTIL_KEY, float(timestamp))


def get_cached_update() -> Optional[Dict[str, str]]:
    """Last discovered newer release metadata ({'version', 'release_url'}) or None."""
    value = get(CACHED_UPDATE_KEY)
    if not isinstance(value, dict):
        return None
    version = value.get("version")
    release_url = value.get("release_url")
    if not isinstance(version, str) or not version:
        return None
    prefix = app_config.REPO_URL.rstrip("/") + "/"
    if not isinstance(release_url, str) or not release_url.startswith(prefix):
        release_url = app_config.RELEASES_PAGE_URL
    return {"version": version, "release_url": release_url}


def set_cached_update(version: str, release_url: str) -> None:
    prefix = app_config.REPO_URL.rstrip("/") + "/"
    safe_url = release_url if release_url.startswith(prefix) else app_config.RELEASES_PAGE_URL
    set(CACHED_UPDATE_KEY, {"version": version, "release_url": safe_url})


def clear_cached_update() -> None:
    remove(CACHED_UPDATE_KEY)


def get_last_seen_extension() -> Dict[str, Optional[str]]:
    data = load()
    version = data.get(LAST_SEEN_EXT_VERSION_KEY)
    ext_hash = data.get(LAST_SEEN_EXT_HASH_KEY)
    return {
        "version": version if isinstance(version, str) and version else None,
        "hash": ext_hash if isinstance(ext_hash, str) and ext_hash else None,
    }


def set_last_seen_extension(version: Optional[str], ext_hash: Optional[str]) -> None:
    updates: Dict[str, Any] = {}
    removals = []
    if version:
        updates[LAST_SEEN_EXT_VERSION_KEY] = version
    else:
        removals.append(LAST_SEEN_EXT_VERSION_KEY)
    if ext_hash:
        updates[LAST_SEEN_EXT_HASH_KEY] = ext_hash
    else:
        removals.append(LAST_SEEN_EXT_HASH_KEY)
    _update_fields(updates, tuple(removals))


def get_pre_update_extension() -> Dict[str, Optional[str]]:
    data = load()
    version = data.get(PRE_UPDATE_EXT_VERSION_KEY)
    ext_hash = data.get(PRE_UPDATE_EXT_HASH_KEY)
    return {
        "version": version if isinstance(version, str) and version else None,
        "hash": ext_hash if isinstance(ext_hash, str) and ext_hash else None,
    }


def set_pre_update_extension(version: Optional[str], ext_hash: Optional[str]) -> None:
    updates: Dict[str, Any] = {}
    removals = []
    if version:
        updates[PRE_UPDATE_EXT_VERSION_KEY] = version
    else:
        removals.append(PRE_UPDATE_EXT_VERSION_KEY)
    if ext_hash:
        updates[PRE_UPDATE_EXT_HASH_KEY] = ext_hash
    else:
        removals.append(PRE_UPDATE_EXT_HASH_KEY)
    _update_fields(updates, tuple(removals))


def clear_pre_update_extension() -> None:
    _update_fields({}, (PRE_UPDATE_EXT_VERSION_KEY, PRE_UPDATE_EXT_HASH_KEY))


def get_extension_reload_pending_hash() -> Optional[str]:
    value = get(EXT_RELOAD_PENDING_HASH_KEY)
    return value if isinstance(value, str) and value else None


def set_extension_reload_pending_hash(ext_hash: Optional[str]) -> None:
    if ext_hash:
        set(EXT_RELOAD_PENDING_HASH_KEY, ext_hash)
    else:
        remove(EXT_RELOAD_PENDING_HASH_KEY)
