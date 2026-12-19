"""In-app update checker, verifier, and platform applier for Windows and Linux.

Checks GitHub Releases anonymously (sending only ``User-Agent: Ferry``), verifies
downloads against ``SHA256SUMS`` from the same release before touching the
installed app, defers restarts while a migration playlist job is running, and
tracks unpacked browser extension changes across updates.
"""

from __future__ import annotations

import enum
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit

import requests

from config import app_config
from src.utils import user_config
from src.utils.network import is_network_error
from src.utils.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

# Strict stable semver tags only (e.g. "0.9.3" or "v0.9.3"). Suffixed prerelease
# tags like "v0.9.0-rc1" or "v1.0.0-beta.1" are rejected.
_STABLE_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

ALLOWED_EXACT_HOSTS = frozenset({"api.github.com", "github.com"})
ALLOWED_HOST_SUFFIX = ".githubusercontent.com"
MAX_REDIRECTS = 5
REQUEST_TIMEOUT = (10, 30)  # (connect, read) seconds
DOWNLOAD_CHUNK_SIZE = 64 * 1024
MAX_CHECKSUMS_BYTES = 1024 * 1024  # 1 MB sanity cap for SHA256SUMS
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
DEFAULT_BACKOFF_SECONDS = 15 * 60
MAX_BACKOFF_SECONDS = 60 * 60
STALE_TEMP_AGE_SECONDS = 24 * 60 * 60
WINDOWS_TEMP_PREFIX = "ferry-update-"
LINUX_PART_PREFIX = ".Ferry.AppImage.part."
WINDOWS_UNINSTALLER_NAME = "unins000.exe"

# Files excluded from the unpacked Chromium extension fingerprint. Matches
# packaging/build.py EXTENSION_EXCLUDE plus Firefox-only / metadata files.
_EXT_EXCLUDE_NAMES = frozenset({
    "build.sh",
    "dist",
    "node_modules",
    ".DS_Store",
    "manifest.firefox.json",
    "ferry-connector.xpi",
    ".ferry-version",
    "README.md",
})

# Environment variables injected by the AppImage runtime or PyInstaller
# bootloader that must not leak into a freshly relaunched AppImage.
_RELAUNCH_DROP_VARS = (
    "APPDIR",
    "APPIMAGE",
    "ARGV0",
    "OWD",
    "FLET_VIEW_PATH",
    "FERRY_EXTENSION_DIR",
    "_MEIPASS2",
)

EXTENSION_RELOAD_MESSAGE = (
    "The browser helper was updated. If you loaded Ferry Connector in Chrome, "
    "Edge, or Brave, click Reload on your browser's extensions page."
)
TOO_MANY_CHECKS_MESSAGE = "Too many update checks right now. Try again later."
MANUAL_UPDATE_MESSAGE = (
    "This copy of Ferry can't update itself. Download the new version from GitHub."
)


class UpdateStatus(str, enum.Enum):
    IDLE = "idle"
    CHECKING = "checking"
    UP_TO_DATE = "up_to_date"
    AVAILABLE = "available"
    DOWNLOADING = "downloading"
    VERIFYING = "verifying"
    WAITING_FOR_MIGRATION = "waiting_for_migration"
    READY_TO_CONFIRM_WINDOWS = "ready_to_confirm_windows"
    APPLYING = "applying"
    ERROR = "error"


class UpdateError(Exception):
    """Recoverable updater error with user-facing copy and classification."""

    def __init__(self, message: str, kind: str = "error", can_retry: bool = True):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.can_retry = can_retry


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    release_url: str
    asset_name: str = ""
    asset_url: str = ""
    asset_size: Optional[int] = None
    checksums_url: str = ""

    @property
    def has_download_urls(self) -> bool:
        return bool(self.asset_name and self.asset_url and self.checksums_url)


@dataclass(frozen=True)
class UpdateSnapshot:
    status: UpdateStatus = UpdateStatus.IDLE
    current_version: str = app_config.APP_VERSION
    available: Optional[UpdateInfo] = None
    apply_mode: str = "manual"  # "windows_installer" | "linux_appimage" | "manual"
    progress: Optional[float] = None
    bytes_downloaded: int = 0
    total_bytes: Optional[int] = None
    message: str = ""
    error_kind: Optional[str] = None
    can_retry: bool = False
    extension_reload_needed: bool = False
    last_checked_at: Optional[float] = None
    migration_paused: bool = False
    manual_relaunch_needed: bool = False


# ---------------------------------------------------------------- pure helpers

def parse_stable_version(tag: Optional[str]) -> Optional[Tuple[int, int, int]]:
    """Return ``(major, minor, patch)`` for a strict stable tag, else None."""
    if not isinstance(tag, str):
        return None
    match = _STABLE_TAG_RE.match(tag.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_newer_version(candidate: Optional[str], current: str) -> bool:
    """True only when ``candidate`` is a strict stable version newer than ``current``."""
    cand = parse_stable_version(candidate)
    curr = parse_stable_version(current)
    if cand is None or curr is None:
        return False
    return cand > curr


def validate_github_url(url: Optional[str]) -> bool:
    """True when ``url`` uses HTTPS and points at an allowed GitHub host."""
    if not isinstance(url, str) or not url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return False
    return host in ALLOWED_EXACT_HOSTS or host.endswith(ALLOWED_HOST_SUFFIX)


def _safe_release_url(url: Optional[str]) -> str:
    if isinstance(url, str) and validate_github_url(url):
        parsed = urlsplit(url)
        repo_path = urlsplit(app_config.REPO_URL).path.rstrip("/") + "/"
        if (parsed.hostname or "").lower() == "github.com" and parsed.path.startswith(repo_path):
            return url
    return app_config.RELEASES_PAGE_URL


def _select_os_asset(assets: List[Dict[str, Any]], version: str, platform_name: str) -> Optional[Dict[str, Any]]:
    by_name = {
        a.get("name"): a
        for a in assets
        if isinstance(a, dict) and isinstance(a.get("name"), str)
    }
    if platform_name.startswith("win"):
        candidates = (
            app_config.UPDATE_WINDOWS_ASSET,
            f"Ferry-Setup-{version}-x64.exe",
        )
    elif platform_name.startswith("linux"):
        candidates = (
            app_config.UPDATE_LINUX_ASSET,
            f"Ferry-{version}-x86_64.AppImage",
        )
    else:
        return None
    for name in candidates:
        asset = by_name.get(name)
        if asset is not None and validate_github_url(asset.get("browser_download_url")):
            return asset
    return None


def select_release_update(
    payload: Any,
    current_version: str,
    platform_name: str = sys.platform,
) -> Optional[UpdateInfo]:
    """Extract an ``UpdateInfo`` from a GitHub latest-release JSON payload.

    Returns None when the release is a draft, prerelease, non-stable tag, not
    strictly newer than ``current_version``, or missing the required asset or
    ``SHA256SUMS`` entry from the same release.
    """
    if not isinstance(payload, dict):
        return None
    if payload.get("draft") is True or payload.get("prerelease") is True:
        return None
    tag = payload.get("tag_name")
    parsed = parse_stable_version(tag)
    if parsed is None or not is_newer_version(tag, current_version):
        return None
    version = ".".join(str(part) for part in parsed)
    assets = payload.get("assets")
    if not isinstance(assets, list):
        return None
    release_url = _safe_release_url(payload.get("html_url"))
    checksums_asset = next(
        (
            a for a in assets
            if isinstance(a, dict)
            and a.get("name") == app_config.UPDATE_CHECKSUMS_ASSET
            and validate_github_url(a.get("browser_download_url"))
        ),
        None,
    )
    os_asset = _select_os_asset(assets, version, platform_name)
    if os_asset is None or checksums_asset is None:
        return None
    raw_size = os_asset.get("size")
    size = int(raw_size) if isinstance(raw_size, int) and not isinstance(raw_size, bool) and raw_size > 0 else None
    return UpdateInfo(
        version=version,
        tag=str(tag).strip(),
        release_url=release_url,
        asset_name=str(os_asset["name"]),
        asset_url=str(os_asset["browser_download_url"]),
        asset_size=size,
        checksums_url=str(checksums_asset["browser_download_url"]),
    )


def parse_sha256sums(text: str, filename: str) -> Optional[str]:
    """Return the expected lowercase SHA-256 hex digest for ``filename``.

    Accepts standard ``sha256sum`` output with two spaces or a leading ``*``
    binary-mode marker. Rejects malformed lines and ambiguous duplicate entries
    with conflicting digests.
    """
    if not isinstance(text, str) or not filename:
        return None
    matches: set = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, name = parts[0], parts[1].strip()
        if name.startswith("*"):
            name = name[1:]
        if name.startswith("./"):
            name = name[2:]
        if name != filename:
            continue
        if not _SHA256_RE.match(digest):
            return None
        matches.add(digest.lower())
    if len(matches) != 1:
        return None
    return next(iter(matches))


def compute_extension_fingerprint(ext_dir: Optional[Path] = None) -> Tuple[Optional[str], Optional[str]]:
    """Compute ``(manifest_version, sha256_hex)`` for the unpacked Chromium extension.

    Ignores Firefox-only files (``manifest.firefox.json``, ``ferry-connector.xpi``),
    AppImage marker files (``.ferry-version``), ``README.md``, and build leftovers.
    """
    base = Path(ext_dir) if ext_dir is not None else Path(app_config.extension_dir())
    if not base.is_dir():
        return (None, None)
    manifest_version: Optional[str] = None
    manifest_path = base / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            raw_ver = manifest.get("version")
            if isinstance(raw_ver, str) and raw_ver.strip():
                manifest_version = raw_ver.strip()
        except (OSError, ValueError):
            manifest_version = None

    entries: List[Tuple[str, str]] = []
    try:
        for root, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in _EXT_EXCLUDE_NAMES)
            for name in sorted(files):
                if name in _EXT_EXCLUDE_NAMES:
                    continue
                full = Path(root) / name
                if full.is_symlink() or not full.is_file():
                    continue
                rel = full.relative_to(base).as_posix()
                file_hash = hashlib.sha256(full.read_bytes()).hexdigest()
                entries.append((rel, file_hash))
    except OSError as exc:
        logger.debug("Could not hash extension directory %s: %s", base, exc)
        return (manifest_version, None)

    if not entries:
        return (manifest_version, None)
    overall = hashlib.sha256()
    for rel, file_hash in sorted(entries):
        overall.update(rel.encode("utf-8"))
        overall.update(b"\0")
        overall.update(file_hash.encode("ascii"))
        overall.update(b"\n")
    return (manifest_version, overall.hexdigest())


def resolve_appimage_target(environ: Optional[Dict[str, str]] = None) -> Optional[Path]:
    """Return the resolved target ``.AppImage`` path when running inside one."""
    env = environ if environ is not None else os.environ
    raw = env.get("APPIMAGE")
    if not raw:
        return None
    try:
        resolved = Path(os.path.realpath(raw))
    except OSError:
        return None
    return resolved if resolved.is_file() else None


def detect_apply_mode(
    platform_name: Optional[str] = None,
    frozen: Optional[bool] = None,
    executable: Optional[str] = None,
    environ: Optional[Dict[str, str]] = None,
) -> str:
    """Return ``'windows_installer'``, ``'linux_appimage'``, or ``'manual'``."""
    plat = platform_name if platform_name is not None else sys.platform
    is_pkg = app_config.is_frozen() if frozen is None else bool(frozen)
    if not is_pkg:
        return "manual"
    if plat.startswith("win"):
        exe = Path(executable if executable is not None else sys.executable)
        # Only Inno Setup installs carry unins000.exe; portable zips stay manual
        # so Setup never redirects the user into a second install folder.
        if (exe.parent / WINDOWS_UNINSTALLER_NAME).is_file():
            return "windows_installer"
        return "manual"
    if plat.startswith("linux"):
        target = resolve_appimage_target(environ)
        if target is None:
            return "manual"
        parent = target.parent
        if os.access(parent, os.W_OK | os.X_OK) and os.access(target, os.W_OK):
            return "linux_appimage"
        return "manual"
    return "manual"


def sanitized_relaunch_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Return a copy of ``environ`` cleared of AppImage/PyInstaller runtime vars."""
    source = dict(environ if environ is not None else os.environ)
    ld_orig = source.pop("LD_LIBRARY_PATH_ORIG", None)
    for key in _RELAUNCH_DROP_VARS:
        source.pop(key, None)
    for key in [k for k in source if k.startswith("_PYI_")]:
        source.pop(key, None)
    if ld_orig:
        source["LD_LIBRARY_PATH"] = ld_orig
    else:
        source.pop("LD_LIBRARY_PATH", None)
    return source


def is_migration_blocking_update(app_state: Optional[Dict[str, Any]]) -> bool:
    """True only when a playlist job is actively executing right now.

    Unlike ``main.is_migration_active()``, a migration paused at a playlist
    boundary (``current_job`` is None, ``in_progress_jobs == 0``) or parked as
    ``paused_auth`` is safe to restart because its state is checkpointed.
    """
    manager = app_state.get("migration_manager") if app_state else None
    if manager is None:
        return False
    try:
        status = manager.get_migration_status()
        if not status.get("is_running", False):
            return False
        return bool(status.get("current_job") or status.get("in_progress_jobs", 0) > 0)
    except Exception as exc:
        logger.debug("Could not read migration status for update gate: %s", exc)
        return False


def _has_queued_migrations(app_state: Optional[Dict[str, Any]]) -> bool:
    manager = app_state.get("migration_manager") if app_state else None
    if manager is None:
        return False
    try:
        status = manager.get_migration_status()
        return bool(status.get("queued_jobs", 0) > 0 or status.get("queue_size", 0) > 0)
    except Exception:
        return False


def _is_migration_paused(app_state: Optional[Dict[str, Any]]) -> bool:
    manager = app_state.get("migration_manager") if app_state else None
    if manager is None:
        return False
    try:
        return bool(manager.get_migration_status().get("is_paused", False))
    except Exception:
        return False


def cleanup_stale_temp_files(
    temp_root: Optional[Path] = None,
    appimage_target: Optional[Path] = None,
    now: Optional[float] = None,
    max_age_seconds: float = STALE_TEMP_AGE_SECONDS,
) -> None:
    """Best-effort cleanup of abandoned updater staging files from earlier runs."""
    current_time = time.time() if now is None else now
    root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())
    try:
        if root.is_dir():
            for entry in root.iterdir():
                if not entry.name.startswith(WINDOWS_TEMP_PREFIX) or entry.is_symlink() or not entry.is_dir():
                    continue
                try:
                    if current_time - entry.stat().st_mtime >= max_age_seconds:
                        shutil.rmtree(entry, ignore_errors=True)
                except OSError:
                    continue
    except OSError:
        pass

    target = appimage_target if appimage_target is not None else resolve_appimage_target()
    if target is not None:
        try:
            for entry in target.parent.iterdir():
                if not entry.name.startswith(LINUX_PART_PREFIX) or entry.is_symlink() or not entry.is_file():
                    continue
                try:
                    if current_time - entry.stat().st_mtime >= max_age_seconds:
                        entry.unlink(missing_ok=True)
                except OSError:
                    continue
        except OSError:
            pass


def _parse_backoff_seconds(response: Any, now: float) -> float:
    headers = getattr(response, "headers", None) or {}
    retry_after = headers.get("Retry-After")
    if retry_after is not None:
        try:
            secs = float(str(retry_after).strip())
            if secs > 0:
                return min(secs, MAX_BACKOFF_SECONDS)
        except ValueError:
            pass
    reset_at = headers.get("X-RateLimit-Reset")
    if reset_at is not None:
        try:
            delta = float(str(reset_at).strip()) - now
            if delta > 0:
                return min(delta, MAX_BACKOFF_SECONDS)
        except ValueError:
            pass
    return float(DEFAULT_BACKOFF_SECONDS)


def _default_background_runner(fn: Callable[[], None]) -> threading.Thread:
    thread = threading.Thread(target=fn, name="ferry-updater", daemon=True)
    thread.start()
    return thread


def _default_spawn_windows_installer(installer_path: Path) -> None:
    flags = 0
    if sys.platform.startswith("win"):
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    subprocess.Popen(
        [str(installer_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=flags,
    )


def _default_spawn_linux_appimage(target_path: Path, env: Dict[str, str]) -> None:
    subprocess.Popen(
        [str(target_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        start_new_session=True,
        env=env,
    )


# ---------------------------------------------------------------- controller

class UpdateController:
    """Thread-safe coordinator for checking, downloading, verifying, and applying updates."""

    def __init__(
        self,
        app_state: Dict[str, Any],
        current_version: str = app_config.APP_VERSION,
        api_url: str = app_config.RELEASES_API_URL,
        platform_name: Optional[str] = None,
        frozen: Optional[bool] = None,
        executable: Optional[str] = None,
        environ: Optional[Dict[str, str]] = None,
        extension_dir_fn: Optional[Callable[[], str]] = None,
        http_get: Optional[Callable[..., Any]] = None,
        spawn_windows: Optional[Callable[[Path], None]] = None,
        spawn_linux: Optional[Callable[[Path, Dict[str, str]], None]] = None,
        quit_fn: Optional[Callable[..., None]] = None,
        now_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        temp_root: Optional[Path] = None,
        poll_interval: float = 1.0,
        background_runner: Optional[Callable[[Callable[[], None]], Any]] = None,
    ):
        self.app_state = app_state
        self.current_version = current_version
        self.api_url = api_url
        self.platform_name = platform_name if platform_name is not None else sys.platform
        self._frozen = frozen
        self._executable = executable
        self._environ = environ
        self._extension_dir_fn = extension_dir_fn or app_config.extension_dir
        self._http_get = http_get
        self._spawn_windows = spawn_windows or _default_spawn_windows_installer
        self._spawn_linux = spawn_linux or _default_spawn_linux_appimage
        self._quit_fn = quit_fn
        self._now = now_fn or time.time
        self._sleep = sleep_fn or time.sleep
        self._temp_root = Path(temp_root) if temp_root is not None else None
        self._poll_interval = poll_interval
        self._run_bg = background_runner or _default_background_runner

        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._confirm_event = threading.Event()
        self._confirm_accepted = False
        self._shutting_down = False
        self._handoff_to_installer = False
        self._staged_path: Optional[Path] = None
        self._staged_dir: Optional[Path] = None
        self._last_failed_phase: Optional[str] = None
        self._listeners: List[Callable[[UpdateSnapshot], None]] = []

        self._rate_limiter = RateLimiter(
            daily_limit=None,
            per_minute_limit=10,
            min_interval=1.0,
            jitter=0.0,
            db_path=None,
            interrupt_event=self._cancel_event,
        )

        apply_mode = detect_apply_mode(
            platform_name=self.platform_name,
            frozen=self._frozen,
            executable=self._executable,
            environ=self._environ,
        )
        last_checked = user_config.get_last_update_check_at()
        cached_info = self._load_initial_cached_update()
        initial_status = UpdateStatus.AVAILABLE if cached_info is not None else UpdateStatus.IDLE
        initial_message = f"Ferry {cached_info.version} is available" if cached_info is not None else ""
        self._snapshot = UpdateSnapshot(
            status=initial_status,
            current_version=self.current_version,
            available=cached_info,
            apply_mode=apply_mode,
            message=initial_message,
            last_checked_at=last_checked,
        )

    def _load_initial_cached_update(self) -> Optional[UpdateInfo]:
        cached = user_config.get_cached_update()
        if cached is None:
            return None
        version = cached["version"]
        if not is_newer_version(version, self.current_version):
            user_config.clear_cached_update()
            return None
        return UpdateInfo(
            version=version,
            tag=f"v{version}",
            release_url=cached["release_url"],
        )

    # ------------------------------------------------------------ observer API

    def snapshot(self) -> UpdateSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: Callable[[UpdateSnapshot], None]) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[UpdateSnapshot], None]) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _set_snapshot(self, **changes: Any) -> UpdateSnapshot:
        with self._lock:
            self._snapshot = replace(self._snapshot, **changes)
            snap = self._snapshot
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(snap)
            except Exception as exc:
                logger.debug("Update listener failed: %s", exc)
        return snap

    # ------------------------------------------------------------ startup helpers

    def record_extension_state_on_startup(self) -> bool:
        """Detect whether the bundled Chromium extension changed since last run.

        On a brand-new install (no prior fingerprint stored), seeds the stored
        fingerprint silently without showing a reload notice.
        """
        cur_version, cur_hash = compute_extension_fingerprint(Path(self._extension_dir_fn()))
        if cur_hash is None:
            return False
        pre = user_config.get_pre_update_extension()
        last = user_config.get_last_seen_extension()
        pending = user_config.get_extension_reload_pending_hash()

        baseline = pre["hash"] or last["hash"]
        if baseline is not None and baseline != cur_hash:
            pending = cur_hash
            user_config.set_extension_reload_pending_hash(cur_hash)
        elif pending is not None and pending != cur_hash:
            # Keep pending notice alive until explicitly dismissed.
            pending = cur_hash
            user_config.set_extension_reload_pending_hash(cur_hash)

        user_config.set_last_seen_extension(cur_version, cur_hash)
        user_config.clear_pre_update_extension()
        needed = bool(pending)
        self._set_snapshot(extension_reload_needed=needed)
        return needed

    def dismiss_extension_reload(self) -> None:
        user_config.set_extension_reload_pending_hash(None)
        self._set_snapshot(extension_reload_needed=False)

    def cleanup_stale_files(self) -> None:
        target = resolve_appimage_target(self._environ) if self.platform_name.startswith("linux") else None
        cleanup_stale_temp_files(temp_root=self._temp_root, appimage_target=target, now=self._now())

    # ------------------------------------------------------------ HTTP helpers

    def _get_with_redirects(self, url: str, stream: bool = False) -> Any:
        current = url
        getter = self._http_get or requests.get
        for hop in range(MAX_REDIRECTS + 1):
            if self._cancel_event.is_set():
                raise UpdateError("Update canceled.", kind="canceled", can_retry=False)
            if not validate_github_url(current):
                raise UpdateError(
                    "The update link was rejected because it didn't point to GitHub.",
                    kind="unsafe_url",
                    can_retry=False,
                )
            host = (urlsplit(current).hostname or "").lower()
            headers = {"User-Agent": "Ferry"}
            if host == "api.github.com":
                headers["Accept"] = "application/vnd.github+json"

            self._rate_limiter.check_limit()
            if self._cancel_event.is_set():
                raise UpdateError("Update canceled.", kind="canceled", can_retry=False)
            resp = getter(
                current,
                headers=headers,
                timeout=REQUEST_TIMEOUT,
                stream=stream,
                allow_redirects=False,
            )
            self._rate_limiter.record_request()

            if resp.status_code in REDIRECT_STATUSES:
                location = (getattr(resp, "headers", None) or {}).get("Location")
                close = getattr(resp, "close", None)
                if callable(close):
                    close()
                if not location:
                    raise UpdateError(
                        "Couldn't download the update. Please try again.",
                        kind="http",
                    )
                if hop >= MAX_REDIRECTS:
                    raise UpdateError(
                        "Too many redirects while reaching GitHub. Try again later.",
                        kind="http",
                    )
                current = urljoin(current, location)
                continue
            return resp
        raise UpdateError("Too many redirects while reaching GitHub. Try again later.", kind="http")

    def _fetch_latest_release(self, manual: bool) -> Optional[UpdateInfo]:
        now = self._now()
        try:
            resp = self._get_with_redirects(self.api_url, stream=False)
        except UpdateError:
            raise
        except Exception as exc:
            if is_network_error(exc):
                raise UpdateError(
                    "Couldn't reach GitHub. Check your internet connection and try again.",
                    kind="network",
                ) from exc
            raise UpdateError(
                "Couldn't check for updates right now. Try again later.",
                kind="error",
            ) from exc

        try:
            status_code = resp.status_code
            if status_code in (403, 429):
                backoff = _parse_backoff_seconds(resp, now)
                user_config.set_update_backoff_until(now + backoff)
                raise UpdateError(TOO_MANY_CHECKS_MESSAGE, kind="throttled")
            if status_code >= 400:
                raise UpdateError(
                    "Couldn't check for updates right now. Try again later.",
                    kind="http",
                )
            try:
                payload = resp.json()
            except ValueError as exc:
                raise UpdateError(
                    "Couldn't read the release information from GitHub. Try again later.",
                    kind="invalid_response",
                ) from exc
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                close()

        user_config.set_last_update_check_at(now)
        user_config.set_update_backoff_until(None)
        if not isinstance(payload, dict):
            raise UpdateError(
                "Couldn't read the release information from GitHub. Try again later.",
                kind="invalid_response",
            )
        if payload.get("draft") is True or payload.get("prerelease") is True:
            user_config.clear_cached_update()
            return None
        tag = payload.get("tag_name")
        if parse_stable_version(tag) is None or not is_newer_version(tag, self.current_version):
            user_config.clear_cached_update()
            return None
        info = select_release_update(payload, self.current_version, self.platform_name)
        if info is None:
            if manual:
                raise UpdateError(
                    "This release is missing its installer or checksum file. Check GitHub instead.",
                    kind="missing_asset",
                    can_retry=False,
                )
            return None
        user_config.set_cached_update(info.version, info.release_url)
        return info

    # ------------------------------------------------------------ check API

    def should_auto_check(self, force_throttle: bool = False) -> bool:
        """True when an automatic check is permitted by opt-out, backoff, and 24 h cadence."""
        if not user_config.get_auto_update_check():
            return False
        now = self._now()
        backoff_until = user_config.get_update_backoff_until()
        if backoff_until is not None and backoff_until > now:
            return False
        if force_throttle:
            return True
        last_checked = user_config.get_last_update_check_at()
        if last_checked is None:
            return True
        return (now - last_checked) >= app_config.UPDATE_CHECK_INTERVAL_SECONDS

    def check_for_updates(self, force: bool = False, reason: str = "auto") -> bool:
        """Kick off a background check against GitHub Releases.

        - ``reason="startup"`` with ``force=False`` obeys opt-out, backoff, and 24 h throttle.
        - ``reason="settings"`` with ``force=True`` obeys opt-out and backoff, ignores 24 h throttle.
        - ``reason="manual"`` runs even when automatic checks are disabled.
        """
        manual = reason == "manual"
        if not manual:
            if not self.should_auto_check(force_throttle=force):
                return False

        with self._lock:
            if self._snapshot.status in (
                UpdateStatus.CHECKING,
                UpdateStatus.DOWNLOADING,
                UpdateStatus.VERIFYING,
                UpdateStatus.WAITING_FOR_MIGRATION,
                UpdateStatus.READY_TO_CONFIRM_WINDOWS,
                UpdateStatus.APPLYING,
            ):
                return False
            self._cancel_event.clear()

        self._set_snapshot(
            status=UpdateStatus.CHECKING,
            message="Checking for updates...",
            error_kind=None,
            can_retry=False,
        )

        def run() -> None:
            try:
                info = self._fetch_latest_release(manual=manual)
            except UpdateError as exc:
                if manual:
                    with self._lock:
                        self._last_failed_phase = "check"
                    self._set_snapshot(
                        status=UpdateStatus.ERROR,
                        message=exc.message,
                        error_kind=exc.kind,
                        can_retry=exc.can_retry,
                    )
                else:
                    logger.info("Automatic update check skipped: %s", exc.message)
                    cached = self._snapshot.available
                    self._set_snapshot(
                        status=UpdateStatus.AVAILABLE if cached is not None else UpdateStatus.IDLE,
                        message=f"Ferry {cached.version} is available" if cached is not None else "",
                        error_kind=None,
                        can_retry=False,
                    )
                return

            last_checked = user_config.get_last_update_check_at()
            if info is None:
                self._set_snapshot(
                    status=UpdateStatus.UP_TO_DATE,
                    available=None,
                    message="You're up to date.",
                    progress=None,
                    error_kind=None,
                    can_retry=False,
                    last_checked_at=last_checked,
                )
            else:
                self._set_snapshot(
                    status=UpdateStatus.AVAILABLE,
                    available=info,
                    message=f"Ferry {info.version} is available",
                    progress=None,
                    error_kind=None,
                    can_retry=False,
                    last_checked_at=last_checked,
                )

        self._run_bg(run)
        return True

    # ------------------------------------------------------------ download / apply

    def _delete_staged_files(self) -> None:
        with self._lock:
            staged_path, self._staged_path = self._staged_path, None
            staged_dir, self._staged_dir = self._staged_dir, None
        if staged_path is not None:
            try:
                staged_path.unlink(missing_ok=True)
            except OSError:
                pass
        if staged_dir is not None:
            shutil.rmtree(staged_dir, ignore_errors=True)

    def _stage_paths(self, info: UpdateInfo) -> Tuple[Path, Optional[Path]]:
        if self._snapshot.apply_mode == "linux_appimage":
            target = resolve_appimage_target(self._environ)
            if target is None:
                raise UpdateError(MANUAL_UPDATE_MESSAGE, kind="manual", can_retry=False)
            staged = target.parent / f"{LINUX_PART_PREFIX}{os.getpid()}.{secrets.token_hex(4)}"
            return (staged, None)
        root = str(self._temp_root) if self._temp_root is not None else None
        temp_dir = Path(tempfile.mkdtemp(prefix=WINDOWS_TEMP_PREFIX, dir=root))
        return (temp_dir / info.asset_name, temp_dir)

    def _download_checksums(self, url: str, filename: str) -> str:
        try:
            resp = self._get_with_redirects(url, stream=False)
        except UpdateError:
            raise
        except Exception as exc:
            if is_network_error(exc):
                raise UpdateError(
                    "Couldn't download the update. Check your internet connection and try again.",
                    kind="network",
                ) from exc
            raise UpdateError("Couldn't download the checksum file. Please try again.", kind="http") from exc
        try:
            if resp.status_code in (403, 429):
                raise UpdateError(TOO_MANY_CHECKS_MESSAGE, kind="throttled")
            if resp.status_code >= 400:
                raise UpdateError(
                    f"The download failed (HTTP {resp.status_code}). Please try again.",
                    kind="http",
                )
            text = resp.text
            if len(text.encode("utf-8", errors="ignore")) > MAX_CHECKSUMS_BYTES:
                raise UpdateError(
                    "This release's checksum file looks invalid. Download it from GitHub instead.",
                    kind="missing_checksum",
                    can_retry=False,
                )
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                close()
        expected = parse_sha256sums(text, filename)
        if expected is None:
            raise UpdateError(
                "This release is missing its checksum file. Download it from GitHub instead.",
                kind="missing_checksum",
                can_retry=False,
            )
        return expected

    def _download_asset(self, info: UpdateInfo, staged_path: Path) -> Tuple[str, int]:
        try:
            resp = self._get_with_redirects(info.asset_url, stream=True)
        except UpdateError:
            raise
        except Exception as exc:
            if is_network_error(exc):
                raise UpdateError(
                    "Couldn't download the update. Check your internet connection and try again.",
                    kind="network",
                ) from exc
            raise UpdateError("Couldn't download the update. Please try again.", kind="http") from exc

        total_bytes: Optional[int] = info.asset_size
        hasher = hashlib.sha256()
        downloaded = 0
        try:
            if resp.status_code in (403, 429):
                raise UpdateError(TOO_MANY_CHECKS_MESSAGE, kind="throttled")
            if resp.status_code >= 400:
                raise UpdateError(
                    f"The download failed (HTTP {resp.status_code}). Please try again.",
                    kind="http",
                )
            content_length = (getattr(resp, "headers", None) or {}).get("Content-Length")
            expected_len: Optional[int] = None
            if content_length is not None:
                try:
                    parsed_len = int(str(content_length).strip())
                    if parsed_len > 0:
                        expected_len = parsed_len
                        total_bytes = parsed_len
                except ValueError:
                    expected_len = None

            open_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                open_flags |= os.O_NOFOLLOW
            if hasattr(os, "O_BINARY"):
                open_flags |= os.O_BINARY
            fd = os.open(staged_path, open_flags, 0o600)
            with os.fdopen(fd, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                    if self._cancel_event.is_set():
                        raise UpdateError("Update canceled.", kind="canceled", can_retry=False)
                    if not chunk:
                        continue
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    progress = (downloaded / total_bytes) if total_bytes else None
                    self._set_snapshot(
                        status=UpdateStatus.DOWNLOADING,
                        bytes_downloaded=downloaded,
                        total_bytes=total_bytes,
                        progress=min(progress, 1.0) if progress is not None else None,
                        message=f"Downloading Ferry {info.version}...",
                    )
                fh.flush()
                os.fsync(fh.fileno())
        except UpdateError:
            raise
        except OSError as exc:
            raise UpdateError(
                "Couldn't write the update file. Check folder permissions or download it from GitHub.",
                kind="io",
            ) from exc
        except Exception as exc:
            if is_network_error(exc):
                raise UpdateError(
                    "Couldn't download the update. Check your internet connection and try again.",
                    kind="network",
                ) from exc
            raise UpdateError("Couldn't download the update. Please try again.", kind="download") from exc
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                close()

        if expected_len is not None and downloaded != expected_len:
            raise UpdateError(
                "The download was incomplete. Please try again.",
                kind="truncated",
            )
        if downloaded == 0:
            raise UpdateError(
                "The download was incomplete. Please try again.",
                kind="truncated",
            )
        return (hasher.hexdigest(), downloaded)

    def _wait_for_migration_gate(self, info: UpdateInfo) -> bool:
        """Wait until no playlist job is running. Returns False if canceled."""
        while True:
            if self._cancel_event.is_set() or self._shutting_down:
                return False
            if not is_migration_blocking_update(self.app_state):
                # Close the inter-job race window if another playlist is queued.
                if _has_queued_migrations(self.app_state) and not _is_migration_paused(self.app_state):
                    self.pause_after_current_playlist()
                    if is_migration_blocking_update(self.app_state):
                        continue
                return True
            paused = _is_migration_paused(self.app_state)
            self._set_snapshot(
                status=UpdateStatus.WAITING_FOR_MIGRATION,
                progress=1.0,
                migration_paused=paused,
                message=f"Ferry {info.version} is ready. Waiting for the current playlist to finish before restarting.",
            )
            self._sleep(self._poll_interval)

    def pause_after_current_playlist(self) -> None:
        """Ask the migration engine to pause cleanly after the current playlist."""
        manager = self.app_state.get("migration_manager") if self.app_state else None
        if manager is not None and hasattr(manager, "pause_migrations"):
            try:
                manager.pause_migrations()
            except Exception as exc:
                logger.warning("Could not pause migration for update: %s", exc)
                return
            if self._snapshot.status == UpdateStatus.WAITING_FOR_MIGRATION:
                self._set_snapshot(migration_paused=True)

    def _record_pre_update_extension(self) -> None:
        cur_version, cur_hash = compute_extension_fingerprint(Path(self._extension_dir_fn()))
        user_config.set_pre_update_extension(cur_version, cur_hash)

    def _invoke_quit(self, post_cleanup: Optional[Callable[[], None]] = None) -> None:
        quit_fn = self._quit_fn or self.app_state.get("quit_for_update")
        if callable(quit_fn):
            quit_fn(post_cleanup=post_cleanup)

    def _apply_windows(self, info: UpdateInfo, staged_path: Path) -> None:
        self._confirm_event.clear()
        self._confirm_accepted = False
        self._set_snapshot(
            status=UpdateStatus.READY_TO_CONFIRM_WINDOWS,
            progress=1.0,
            message=f"Ferry {info.version} is ready to install.",
        )
        while not self._confirm_event.is_set():
            if self._cancel_event.is_set() or self._shutting_down:
                self._delete_staged_files()
                self._set_snapshot(
                    status=UpdateStatus.AVAILABLE,
                    progress=None,
                    message=f"Ferry {info.version} is available",
                )
                return
            self._sleep(min(0.2, self._poll_interval))

        if not self._confirm_accepted:
            self._delete_staged_files()
            self._set_snapshot(
                status=UpdateStatus.AVAILABLE,
                progress=None,
                message=f"Ferry {info.version} is available",
            )
            return

        self._set_snapshot(status=UpdateStatus.APPLYING, message=f"Installing Ferry {info.version}...")
        self._record_pre_update_extension()
        # Spawn detached installer BEFORE cleanup and shutdown so any Popen
        # failure leaves Ferry running and recovers cleanly to ERROR.
        try:
            self._spawn_windows(staged_path)
        except Exception as exc:
            logger.error("Could not start Windows installer: %s", exc)
            user_config.clear_pre_update_extension()
            self._delete_staged_files()
            self._set_snapshot(
                status=UpdateStatus.ERROR,
                message="Couldn't start the installer. Your current copy of Ferry was not changed.",
                error_kind="spawn",
                can_retry=True,
                progress=None,
            )
            return

        with self._lock:
            self._handoff_to_installer = True
            # Temp folder must stay alive for the detached Setup process.
            self._staged_path = None
            self._staged_dir = None
        self._invoke_quit(post_cleanup=None)

    def _apply_linux(self, info: UpdateInfo, staged_path: Path) -> None:
        target = resolve_appimage_target(self._environ)
        if target is None:
            self._delete_staged_files()
            self._set_snapshot(
                status=UpdateStatus.ERROR,
                message=MANUAL_UPDATE_MESSAGE,
                error_kind="manual",
                can_retry=False,
                progress=None,
            )
            return

        self._set_snapshot(status=UpdateStatus.APPLYING, message=f"Restarting Ferry {info.version}...")
        self._record_pre_update_extension()
        try:
            mode = stat.S_IMODE(os.stat(target).st_mode) | 0o700
            os.chmod(staged_path, mode)
            os.replace(staged_path, target)
        except OSError as exc:
            logger.error("Could not replace AppImage %s: %s", target, exc)
            user_config.clear_pre_update_extension()
            self._delete_staged_files()
            self._set_snapshot(
                status=UpdateStatus.ERROR,
                message="Couldn't replace the app file. Your current copy of Ferry was not changed.",
                error_kind="replace",
                can_retry=True,
                progress=None,
            )
            return

        with self._lock:
            self._staged_path = None
            self._staged_dir = None

        relaunch_env = sanitized_relaunch_env(self._environ)

        def relaunch() -> None:
            lock = self.app_state.get("instance_lock")
            if lock is not None:
                try:
                    lock.release()
                except Exception:
                    pass
            try:
                self._spawn_linux(target, relaunch_env)
            except Exception as exc:
                logger.error("Updated AppImage replaced but relaunch failed: %s", exc)
                self._set_snapshot(
                    status=UpdateStatus.ERROR,
                    message="Ferry was updated, but couldn't reopen automatically. Please open Ferry again.",
                    error_kind="relaunch",
                    can_retry=False,
                    manual_relaunch_needed=True,
                )

        self._invoke_quit(post_cleanup=relaunch)

    def start_update(self) -> bool:
        """Download, verify, wait for any running playlist job, and apply."""
        with self._lock:
            snap = self._snapshot
            if snap.status not in (UpdateStatus.AVAILABLE, UpdateStatus.ERROR):
                return False
            if snap.apply_mode == "manual":
                return False
            info = snap.available
            if info is None:
                return False
            self._cancel_event.clear()
            self._confirm_event.clear()
            self._confirm_accepted = False
            self._handoff_to_installer = False

        self._set_snapshot(
            status=UpdateStatus.DOWNLOADING,
            message=f"Downloading Ferry {info.version}...",
            progress=0.0,
            bytes_downloaded=0,
            total_bytes=info.asset_size,
            error_kind=None,
            can_retry=False,
            migration_paused=False,
        )

        def run() -> None:
            current_info = info
            try:
                if not current_info.has_download_urls:
                    resolved = self._fetch_latest_release(manual=True)
                    if resolved is None:
                        self._set_snapshot(
                            status=UpdateStatus.UP_TO_DATE,
                            available=None,
                            message="You're up to date.",
                            progress=None,
                            error_kind=None,
                            can_retry=False,
                        )
                        return
                    current_info = resolved
                    self._set_snapshot(available=current_info, total_bytes=current_info.asset_size)

                staged_path, staged_dir = self._stage_paths(current_info)
                with self._lock:
                    self._staged_path = staged_path
                    self._staged_dir = staged_dir

                expected_sha256 = self._download_checksums(
                    current_info.checksums_url, current_info.asset_name
                )
                actual_sha256, downloaded = self._download_asset(current_info, staged_path)

                self._set_snapshot(
                    status=UpdateStatus.VERIFYING,
                    bytes_downloaded=downloaded,
                    progress=1.0,
                    message="Checking the download...",
                )
                if not hmac.compare_digest(actual_sha256.lower(), expected_sha256.lower()):
                    raise UpdateError(
                        "The download didn't pass the safety check (checksum mismatch). Please try again.",
                        kind="checksum_mismatch",
                    )

                if not self._wait_for_migration_gate(current_info):
                    self._delete_staged_files()
                    self._set_snapshot(
                        status=UpdateStatus.AVAILABLE,
                        progress=None,
                        message=f"Ferry {current_info.version} is available",
                        migration_paused=False,
                    )
                    return

                if self._snapshot.apply_mode == "windows_installer":
                    self._apply_windows(current_info, staged_path)
                elif self._snapshot.apply_mode == "linux_appimage":
                    self._apply_linux(current_info, staged_path)
                else:
                    raise UpdateError(MANUAL_UPDATE_MESSAGE, kind="manual", can_retry=False)

            except UpdateError as exc:
                self._delete_staged_files()
                if exc.kind == "canceled":
                    self._set_snapshot(
                        status=UpdateStatus.AVAILABLE,
                        progress=None,
                        message=f"Ferry {current_info.version} is available",
                        error_kind=None,
                        can_retry=False,
                        migration_paused=False,
                    )
                    return
                with self._lock:
                    self._last_failed_phase = "update"
                self._set_snapshot(
                    status=UpdateStatus.ERROR,
                    message=exc.message,
                    error_kind=exc.kind,
                    can_retry=exc.can_retry,
                    progress=None,
                    migration_paused=False,
                )
            except OSError as exc:
                logger.error("Unexpected updater filesystem error: %s", exc)
                self._delete_staged_files()
                with self._lock:
                    self._last_failed_phase = "update"
                self._set_snapshot(
                    status=UpdateStatus.ERROR,
                    message="Couldn't write the update file. Check folder permissions or download it from GitHub.",
                    error_kind="io",
                    can_retry=True,
                    progress=None,
                    migration_paused=False,
                )

        self._run_bg(run)
        return True

    def retry(self) -> bool:
        """Retry whichever phase (check or download/apply) last failed."""
        with self._lock:
            phase = self._last_failed_phase
            available = self._snapshot.available
            apply_mode = self._snapshot.apply_mode
        if phase == "update" and available is not None and apply_mode != "manual":
            return self.start_update()
        return self.check_for_updates(force=True, reason="manual")

    def confirm_windows_launch(self) -> None:
        self._confirm_accepted = True
        self._confirm_event.set()

    def cancel_update(self) -> None:
        """Cancel an active download, migration wait, or Windows confirmation dialog."""
        self._cancel_event.set()
        self._confirm_accepted = False
        self._confirm_event.set()
        with self._lock:
            status = self._snapshot.status
            info = self._snapshot.available
        if status == UpdateStatus.ERROR:
            self._delete_staged_files()
            if info is not None:
                self._set_snapshot(
                    status=UpdateStatus.AVAILABLE,
                    message=f"Ferry {info.version} is available",
                    error_kind=None,
                    can_retry=False,
                    progress=None,
                )
            else:
                self._set_snapshot(
                    status=UpdateStatus.IDLE,
                    message="",
                    error_kind=None,
                    can_retry=False,
                    progress=None,
                )

    def shutdown(self) -> None:
        """Cancel background work and delete incomplete temp files on app quit."""
        self._shutting_down = True
        self._cancel_event.set()
        self._confirm_accepted = False
        self._confirm_event.set()
        with self._lock:
            handoff = self._handoff_to_installer
        if not handoff:
            self._delete_staged_files()
