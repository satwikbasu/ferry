"""Unit tests for src/utils/updater.py (no real network, home dir, or processes)."""

import hashlib
import os
import stat
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from config import app_config
from src.utils import updater as up
from src.utils import user_config
from src.utils.background_worker import BackgroundWorker
from src.utils.cache_manager import CacheManager

REPO = Path(__file__).resolve().parent.parent
BANNED_SETTINGS_WORDS = (
    "save", "rate limit", "daily operation", "client secret",
    "oauth", "advanced", ".env", "headers.json",
)


@pytest.fixture
def app_dir(tmp_path, monkeypatch):
    data = tmp_path / ".ferry"
    data.mkdir()
    monkeypatch.setattr(app_config, "APP_DATA_DIR", str(data))
    return data


@pytest.fixture
def ext_dir(tmp_path):
    d = tmp_path / "extension"
    (d / "icons").mkdir(parents=True)
    (d / "manifest.json").write_text('{"version": "0.9.2", "name": "Ferry Connector"}', encoding="utf-8")
    (d / "background.js").write_text("console.log('v1');", encoding="utf-8")
    (d / "icons" / "icon-16.png").write_bytes(b"png-v1")
    return d


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text="", content=b"", headers=None, chunks=None):
        self.status_code = status_code
        self._json = json_data
        self.text = text
        self._content = content
        self.headers = dict(headers or {})
        self._chunks = chunks
        self.closed = False

    def json(self):
        if isinstance(self._json, Exception):
            raise self._json
        return self._json

    def iter_content(self, chunk_size=65536):
        if self._chunks is not None:
            for chunk in self._chunks:
                yield chunk
            return
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i:i + chunk_size]

    def close(self):
        self.closed = True


def _release_payload(version="0.9.3", tag=None, draft=False, prerelease=False,
                     win_name="Ferry-Setup-x64.exe",
                     linux_name="Ferry-x86_64.AppImage",
                     include_checksums=True,
                     win_url=None, linux_url=None, checksums_url=None,
                     asset_size=12):
    tag = tag or f"v{version}"
    base = f"https://github.com/satwikbasu/ferry/releases/download/{tag}"
    assets = []
    if win_name:
        assets.append({
            "name": win_name,
            "size": asset_size,
            "browser_download_url": win_url or f"{base}/{win_name}",
        })
    if linux_name:
        assets.append({
            "name": linux_name,
            "size": asset_size,
            "browser_download_url": linux_url or f"{base}/{linux_name}",
        })
    if include_checksums:
        assets.append({
            "name": "SHA256SUMS",
            "size": 128,
            "browser_download_url": checksums_url or f"{base}/SHA256SUMS",
        })
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": f"https://github.com/satwikbasu/ferry/releases/tag/{tag}",
        "assets": assets,
    }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_controller(tmp_path, ext_dir, app_state=None, **kwargs):
    defaults = dict(
        app_state=app_state if app_state is not None else {},
        current_version="0.9.2",
        extension_dir_fn=lambda: str(ext_dir),
        temp_root=tmp_path / "tmp",
        background_runner=lambda fn: fn(),
        sleep_fn=lambda s: None,
        now_fn=lambda: 1_000_000.0,
    )
    (tmp_path / "tmp").mkdir(exist_ok=True)
    defaults.update(kwargs)
    return up.UpdateController(**defaults)


# ---------------------------------------------------------------- pure helpers

class TestVersionAndReleaseFiltering:
    @pytest.mark.parametrize("tag,expected", [
        ("0.9.3", (0, 9, 3)),
        ("v0.9.3", (0, 9, 3)),
        ("v1.10.2", (1, 10, 2)),
        ("v0.9.0-rc1", None),
        ("v0.9.3-beta.1", None),
        ("0.9.3-alpha", None),
        ("v1.0", None),
        ("v1.0.0.1", None),
        ("v1.0.0+meta", None),
        ("nightly", None),
        ("", None),
        (None, None),
    ])
    def test_parse_stable_version(self, tag, expected):
        assert up.parse_stable_version(tag) == expected

    def test_is_newer_version(self):
        assert up.is_newer_version("0.9.3", "0.9.2") is True
        assert up.is_newer_version("v0.9.10", "0.9.2") is True
        assert up.is_newer_version("1.0.0", "0.9.9") is True
        assert up.is_newer_version("0.9.2", "0.9.2") is False
        assert up.is_newer_version("0.9.1", "0.9.2") is False
        assert up.is_newer_version("v0.9.3-rc1", "0.9.2") is False

    def test_select_release_rejects_draft_prerelease_and_test_tags(self):
        assert up.select_release_update(_release_payload(draft=True), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(prerelease=True), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(tag="v0.9.3-rc1"), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(version="0.9.2"), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(include_checksums=False), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(linux_name=None), "0.9.2", "linux") is None
        assert up.select_release_update(_release_payload(win_name=None), "0.9.2", "win32") is None

    def test_select_release_picks_platform_assets_from_same_payload(self):
        payload = _release_payload(version="0.9.3")
        win = up.select_release_update(payload, "0.9.2", "win32")
        assert win.asset_name == "Ferry-Setup-x64.exe"
        assert "/v0.9.3/Ferry-Setup-x64.exe" in win.asset_url
        assert "/v0.9.3/SHA256SUMS" in win.checksums_url

        lin = up.select_release_update(payload, "0.9.2", "linux")
        assert lin.asset_name == "Ferry-x86_64.AppImage"
        assert "/v0.9.3/Ferry-x86_64.AppImage" in lin.asset_url
        assert "/v0.9.3/SHA256SUMS" in lin.checksums_url

    def test_select_release_falls_back_to_versioned_appimage(self):
        payload = _release_payload(version="0.9.3", linux_name="Ferry-0.9.3-x86_64.AppImage")
        lin = up.select_release_update(payload, "0.9.2", "linux")
        assert lin.asset_name == "Ferry-0.9.3-x86_64.AppImage"

    def test_select_release_rejects_untrusted_urls(self):
        bad = _release_payload(linux_url="https://evil.example/Ferry-x86_64.AppImage")
        assert up.select_release_update(bad, "0.9.2", "linux") is None
        http_bad = _release_payload(checksums_url="http://github.com/satwikbasu/ferry/SHA256SUMS")
        assert up.select_release_update(http_bad, "0.9.2", "linux") is None
        other_repo = _release_payload()
        other_repo["html_url"] = "https://github.com/someone-else/repo/releases/tag/v0.9.3"
        selected = up.select_release_update(other_repo, "0.9.2", "linux")
        assert selected.release_url == app_config.RELEASES_PAGE_URL


class TestSha256Sums:
    def test_parses_standard_and_binary_marker_lines(self):
        d = "a" * 64
        text = f"{d}  Ferry-x86_64.AppImage\n{'b' * 64} *Ferry-Setup-x64.exe\n"
        assert up.parse_sha256sums(text, "Ferry-x86_64.AppImage") == d
        assert up.parse_sha256sums(text, "Ferry-Setup-x64.exe") == "b" * 64
        assert up.parse_sha256sums(text.upper(), "Ferry-x86_64.AppImage") is None  # case-sensitive filename
        text_upper_hex = f"{'A' * 64}  ./Ferry-x86_64.AppImage\n"
        assert up.parse_sha256sums(text_upper_hex, "Ferry-x86_64.AppImage") == "a" * 64

    def test_rejects_missing_malformed_or_conflicting_entries(self):
        assert up.parse_sha256sums("", "Ferry-x86_64.AppImage") is None
        assert up.parse_sha256sums("deadbeef  Ferry-x86_64.AppImage\n", "Ferry-x86_64.AppImage") is None
        conflict = f"{'a' * 64}  Ferry-x86_64.AppImage\n{'b' * 64}  Ferry-x86_64.AppImage\n"
        assert up.parse_sha256sums(conflict, "Ferry-x86_64.AppImage") is None


# ---------------------------------------------------------------- redirects / privacy / throttle

class TestCheckCadenceAndPrivacy:
    def test_requests_follow_redirects_manually_with_minimal_headers(self, app_dir, tmp_path, ext_dir):
        calls = []

        def fake_get(url, headers=None, timeout=None, stream=False, allow_redirects=True):
            calls.append((url, dict(headers or {}), timeout, allow_redirects))
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(
                    status_code=302,
                    headers={"Location": "https://api.github.com/repos/satwikbasu/ferry/releases/123"},
                )
            if url.endswith("/123"):
                return FakeResponse(status_code=200, json_data=_release_payload())
            return FakeResponse(status_code=404)

        ctrl = _make_controller(tmp_path, ext_dir, platform_name="linux", http_get=fake_get)
        with patch.object(ctrl._rate_limiter, "check_limit", wraps=ctrl._rate_limiter.check_limit) as chk, \
             patch.object(ctrl._rate_limiter, "record_request", wraps=ctrl._rate_limiter.record_request) as rec:
            assert ctrl.check_for_updates(force=True, reason="manual") is True
            assert chk.call_count == 2 and rec.call_count == 2

        assert ctrl.snapshot().status == up.UpdateStatus.AVAILABLE
        assert all(timeout == (10, 30) and allow_redirects is False for _, _, timeout, allow_redirects in calls)
        assert calls[0][1] == {"User-Agent": "Ferry", "Accept": "application/vnd.github+json"}

    def test_accept_header_only_sent_to_api_github_com(self, app_dir, tmp_path, ext_dir):
        seen = []

        def fake_get(url, headers=None, timeout=None, stream=False, allow_redirects=True):
            seen.append((url, dict(headers or {})))
            if "github.com/satwikbasu/ferry/releases/download/" in url:
                return FakeResponse(
                    status_code=302,
                    headers={"Location": "https://objects.githubusercontent.com/file/SHA256SUMS"},
                )
            return FakeResponse(status_code=200, text=f"{'a' * 64}  Ferry-x86_64.AppImage\n")

        ctrl = _make_controller(tmp_path, ext_dir, platform_name="linux", http_get=fake_get)
        ctrl._get_with_redirects(
            "https://github.com/satwikbasu/ferry/releases/download/v0.9.3/SHA256SUMS"
        )
        assert len(seen) == 2
        for _, headers in seen:
            assert headers == {"User-Agent": "Ferry"}
            assert "Accept" not in headers

    def test_rejects_bad_redirect_scheme_host_and_excess_hops(self, app_dir, tmp_path, ext_dir):
        def to_http(url, **kw):
            return FakeResponse(status_code=302, headers={"Location": "http://github.com/x"})

        ctrl = _make_controller(tmp_path, ext_dir, http_get=to_http)
        with pytest.raises(up.UpdateError) as exc:
            ctrl._get_with_redirects(app_config.RELEASES_API_URL)
        assert exc.value.kind == "unsafe_url"

        def to_evil(url, **kw):
            return FakeResponse(status_code=302, headers={"Location": "https://evil.example/x"})

        ctrl2 = _make_controller(tmp_path, ext_dir, http_get=to_evil)
        with pytest.raises(up.UpdateError) as exc:
            ctrl2._get_with_redirects(app_config.RELEASES_API_URL)
        assert exc.value.kind == "unsafe_url"

        def loop_redirect(url, **kw):
            return FakeResponse(status_code=302, headers={"Location": "https://github.com/loop"})

        ctrl3 = _make_controller(tmp_path, ext_dir, http_get=loop_redirect)
        with pytest.raises(up.UpdateError):
            ctrl3._get_with_redirects(app_config.RELEASES_API_URL)

    def test_24h_throttle_and_opt_out_toggle(self, app_dir, tmp_path, ext_dir):
        now = {"t": 100_000.0}
        calls = []

        def fake_get(url, **kw):
            calls.append(url)
            return FakeResponse(status_code=200, json_data=_release_payload(version="0.9.2"))

        ctrl = _make_controller(tmp_path, ext_dir, http_get=fake_get, now_fn=lambda: now["t"])
        assert ctrl.check_for_updates(force=False, reason="startup") is True
        assert len(calls) == 1

        # Within 24 h: startup check skipped, settings check still runs.
        now["t"] += 3600
        assert ctrl.check_for_updates(force=False, reason="startup") is False
        assert len(calls) == 1
        assert ctrl.check_for_updates(force=True, reason="settings") is True
        assert len(calls) == 2

        # After 24 h: startup check runs again.
        now["t"] += app_config.UPDATE_CHECK_INTERVAL_SECONDS
        assert ctrl.check_for_updates(force=False, reason="startup") is True
        assert len(calls) == 3

        # Opt-out disables startup and settings checks, but manual still works.
        user_config.set_auto_update_check(False)
        now["t"] += app_config.UPDATE_CHECK_INTERVAL_SECONDS * 2
        assert ctrl.check_for_updates(force=False, reason="startup") is False
        assert ctrl.check_for_updates(force=True, reason="settings") is False
        assert len(calls) == 3
        assert ctrl.check_for_updates(force=True, reason="manual") is True
        assert len(calls) == 4

    def test_offline_auto_check_stays_silent_and_does_not_stamp_last_check(self, app_dir, tmp_path, ext_dir):
        def boom(url, **kw):
            raise requests.exceptions.ConnectionError("offline")

        ctrl = _make_controller(tmp_path, ext_dir, http_get=boom)
        assert ctrl.check_for_updates(force=False, reason="startup") is True
        assert ctrl.snapshot().status == up.UpdateStatus.IDLE
        assert user_config.get_last_update_check_at() is None

    @pytest.mark.parametrize("code", [403, 429])
    def test_http_403_429_backoff_and_clean_copy(self, app_dir, tmp_path, ext_dir, code):
        def throttled(url, **kw):
            return FakeResponse(status_code=code, headers={"Retry-After": "120"})

        ctrl = _make_controller(tmp_path, ext_dir, http_get=throttled, now_fn=lambda: 5000.0)
        ctrl.check_for_updates(force=True, reason="manual")
        snap = ctrl.snapshot()
        assert snap.status == up.UpdateStatus.ERROR
        assert snap.message == "Too many update checks right now. Try again later."
        assert "—" not in snap.message
        for banned in BANNED_SETTINGS_WORDS:
            assert banned not in snap.message.lower()
        assert user_config.get_update_backoff_until() == 5120.0
        assert ctrl.should_auto_check(force_throttle=True) is False


# ---------------------------------------------------------------- cached update

class TestCachedUpdate:
    def test_stale_cached_update_discarded_on_startup(self, app_dir, tmp_path, ext_dir):
        user_config.set_cached_update("0.9.2", "https://github.com/satwikbasu/ferry/releases/tag/v0.9.2")
        ctrl = _make_controller(tmp_path, ext_dir, current_version="0.9.2")
        assert ctrl.snapshot().status == up.UpdateStatus.IDLE
        assert ctrl.snapshot().available is None
        assert user_config.get_cached_update() is None

    def test_clicking_update_on_cached_metadata_resolves_release_urls_first(self, app_dir, tmp_path, ext_dir):
        appimage = tmp_path / "Ferry.AppImage"
        appimage.write_bytes(b"old-binary")
        os.chmod(appimage, 0o755)
        new_bytes = b"new-appimage-bytes"
        user_config.set_cached_update("0.9.3", "https://github.com/satwikbasu/ferry/releases/tag/v0.9.3")
        seen = []

        def fake_get(url, **kw):
            seen.append(url)
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(version="0.9.3", asset_size=len(new_bytes)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(new_bytes)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=new_bytes, headers={"Content-Length": str(len(new_bytes))})

        quit_mock = Mock()
        ctrl = _make_controller(
            tmp_path, ext_dir,
            platform_name="linux", frozen=True, environ={"APPIMAGE": str(appimage)},
            http_get=fake_get, spawn_linux=Mock(), quit_fn=quit_mock,
        )
        assert ctrl.snapshot().available.has_download_urls is False
        assert ctrl.start_update() is True
        assert seen[0] == app_config.RELEASES_API_URL
        assert appimage.read_bytes() == new_bytes
        quit_mock.assert_called_once()


# ---------------------------------------------------------------- download / verify

class TestDownloadAndVerify:
    def _setup_linux_ctrl(self, tmp_path, ext_dir, fake_get, **extra):
        appimage = tmp_path / "Ferry.AppImage"
        appimage.write_bytes(b"old")
        os.chmod(appimage, 0o755)
        ctrl = _make_controller(
            tmp_path, ext_dir,
            platform_name="linux", frozen=True, environ={"APPIMAGE": str(appimage)},
            http_get=fake_get, **extra,
        )
        return ctrl, appimage

    def test_checksum_mismatch_deletes_temp_and_keeps_app_untouched(self, app_dir, tmp_path, ext_dir):
        data = b"corrupted-download"

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(data)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{'0' * 64}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=data, headers={"Content-Length": str(len(data))})

        ctrl, appimage = self._setup_linux_ctrl(tmp_path, ext_dir, fake_get)
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        assert ctrl.snapshot().status == up.UpdateStatus.ERROR
        assert ctrl.snapshot().error_kind == "checksum_mismatch"
        assert appimage.read_bytes() == b"old"
        assert list(tmp_path.glob(".Ferry.AppImage.part.*")) == []

    def test_truncated_download_deletes_temp_file(self, app_dir, tmp_path, ext_dir):
        full = b"abcdefghij"
        partial = b"abcd"

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(full)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(full)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=partial, headers={"Content-Length": str(len(full))})

        ctrl, appimage = self._setup_linux_ctrl(tmp_path, ext_dir, fake_get)
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        assert ctrl.snapshot().status == up.UpdateStatus.ERROR
        assert ctrl.snapshot().error_kind == "truncated"
        assert appimage.read_bytes() == b"old"
        assert list(tmp_path.glob(".Ferry.AppImage.part.*")) == []

    def test_cancel_during_download_cleans_part_file_and_returns_available(self, app_dir, tmp_path, ext_dir):
        data = b"chunk1chunk2"

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(data)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(data)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, chunks=[b"chunk1", b"chunk2"], headers={"Content-Length": str(len(data))})

        ctrl, appimage = self._setup_linux_ctrl(tmp_path, ext_dir, fake_get)
        ctrl.check_for_updates(force=True, reason="manual")

        def cancel_after_first(snap):
            if snap.status == up.UpdateStatus.DOWNLOADING and snap.bytes_downloaded > 0:
                ctrl.cancel_update()

        ctrl.subscribe(cancel_after_first)
        ctrl.start_update()
        assert ctrl.snapshot().status == up.UpdateStatus.AVAILABLE
        assert appimage.read_bytes() == b"old"
        assert list(tmp_path.glob(".Ferry.AppImage.part.*")) == []


# ---------------------------------------------------------------- platform apply

class TestLinuxApply:
    def test_fsync_mode_preservation_symlink_lock_release_and_env_sanitize(self, app_dir, tmp_path, ext_dir):
        real_dir = tmp_path / "real"
        real_dir.mkdir()
        target = real_dir / "Ferry.AppImage"
        target.write_bytes(b"old-app")
        os.chmod(target, 0o644)  # verify | 0o700 keeps group/other read bits -> 0o744 on POSIX
        expected_mode = stat.S_IMODE(target.stat().st_mode) | 0o700
        symlink = tmp_path / "ferry"
        symlink.symlink_to(target)

        new_bytes = b"new-appimage-v093"
        events = []
        lock = Mock(release=lambda: events.append("lock_released"))

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(new_bytes)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(new_bytes)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=new_bytes, headers={"Content-Length": str(len(new_bytes))})

        def fake_spawn(path, env):
            events.append(("spawn", str(path), env))

        def fake_quit(post_cleanup=None):
            events.append("cleanup")
            lock.release()
            if post_cleanup:
                post_cleanup()

        env = {
            "PATH": "/usr/bin",
            "APPDIR": "/tmp/.mount_old",
            "APPIMAGE": str(symlink),
            "ARGV0": "./Ferry.AppImage",
            "OWD": "/home/u",
            "FLET_VIEW_PATH": "/tmp/.mount_old/flet",
            "FERRY_EXTENSION_DIR": "/home/u/.local/share/ferry/extension",
            "_PYI_APPLICATION_HOME_DIR": "/tmp/.mount_old",
            "_MEIPASS2": "/tmp/.mount_old",
            "LD_LIBRARY_PATH": "/tmp/.mount_old/lib",
            "LD_LIBRARY_PATH_ORIG": "/usr/lib64",
        }
        ctrl = _make_controller(
            tmp_path, ext_dir,
            app_state={"instance_lock": lock},
            platform_name="linux", frozen=True, environ=env,
            http_get=fake_get, spawn_linux=fake_spawn, quit_fn=fake_quit,
        )
        ctrl.check_for_updates(force=True, reason="manual")
        with patch.object(up.os, "fsync", wraps=os.fsync) as fsync_spy, \
             patch.object(up.os, "chmod", wraps=os.chmod) as chmod_spy:
            ctrl.start_update()
            fsync_spy.assert_called_once()
            chmod_spy.assert_called_once()
            assert chmod_spy.call_args.args[1] == expected_mode

        assert symlink.is_symlink() and symlink.resolve() == target
        assert target.read_bytes() == new_bytes
        if not sys.platform.startswith("win"):
            assert stat.S_IMODE(target.stat().st_mode) == 0o744
        assert events[0] == "cleanup"
        assert events[1] == "lock_released"
        spawn_event = [e for e in events if isinstance(e, tuple) and e[0] == "spawn"][0]
        assert spawn_event[1] == str(target)
        spawn_env = spawn_event[2]
        for key in ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "FLET_VIEW_PATH",
                    "FERRY_EXTENSION_DIR", "_PYI_APPLICATION_HOME_DIR", "_MEIPASS2"):
            assert key not in spawn_env
        assert spawn_env["LD_LIBRARY_PATH"] == "/usr/lib64"

    def test_os_replace_failure_leaves_ferry_running(self, app_dir, tmp_path, ext_dir):
        target = tmp_path / "Ferry.AppImage"
        target.write_bytes(b"old")
        os.chmod(target, 0o755)
        new_bytes = b"new"

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(new_bytes)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(new_bytes)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=new_bytes, headers={"Content-Length": str(len(new_bytes))})

        quit_mock = Mock()
        ctrl = _make_controller(
            tmp_path, ext_dir,
            platform_name="linux", frozen=True, environ={"APPIMAGE": str(target)},
            http_get=fake_get, quit_fn=quit_mock,
        )
        ctrl.check_for_updates(force=True, reason="manual")
        with patch.object(up.os, "replace", side_effect=OSError("EXDEV")):
            ctrl.start_update()
        assert ctrl.snapshot().status == up.UpdateStatus.ERROR
        assert target.read_bytes() == b"old"
        quit_mock.assert_not_called()
        assert list(tmp_path.glob(".Ferry.AppImage.part.*")) == []

    def test_source_and_readonly_fallback_to_manual(self, app_dir, tmp_path, ext_dir):
        src_ctrl = _make_controller(tmp_path, ext_dir, platform_name="linux", frozen=False)
        assert src_ctrl.snapshot().apply_mode == "manual"
        assert src_ctrl.start_update() is False

        no_appimage = _make_controller(tmp_path, ext_dir, platform_name="linux", frozen=True, environ={})
        assert no_appimage.snapshot().apply_mode == "manual"

        ro_file = tmp_path / "ro.AppImage"
        ro_file.write_bytes(b"x")
        with patch.object(up.os, "access", return_value=False):
            ro_ctrl = _make_controller(
                tmp_path, ext_dir,
                platform_name="linux", frozen=True, environ={"APPIMAGE": str(ro_file)},
            )
            assert ro_ctrl.snapshot().apply_mode == "manual"


class TestWindowsApply:
    def _win_install(self, tmp_path):
        install_dir = tmp_path / "Programs" / "Ferry"
        install_dir.mkdir(parents=True)
        exe = install_dir / "Ferry.exe"
        exe.write_bytes(b"exe")
        (install_dir / "unins000.exe").write_bytes(b"unins")
        return exe

    def test_spawns_installer_before_quit_and_keeps_temp_dir(self, app_dir, tmp_path, ext_dir):
        exe = self._win_install(tmp_path)
        data = b"installer-bytes"
        order = []

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(data)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(data)}  Ferry-Setup-x64.exe\n")
            return FakeResponse(200, content=data, headers={"Content-Length": str(len(data))})

        spawned_paths = []

        def fake_spawn(path):
            spawned_paths.append(path)
            order.append("spawn")

        def fake_quit(post_cleanup=None):
            order.append("quit")

        ctrl = _make_controller(
            tmp_path, ext_dir,
            platform_name="win32", frozen=True, executable=str(exe),
            http_get=fake_get, spawn_windows=fake_spawn, quit_fn=fake_quit,
        )
        assert ctrl.snapshot().apply_mode == "windows_installer"
        ctrl.subscribe(lambda s: ctrl.confirm_windows_launch()
                       if s.status == up.UpdateStatus.READY_TO_CONFIRM_WINDOWS else None)
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        assert order == ["spawn", "quit"]
        assert spawned_paths[0].is_file()
        assert user_config.get_pre_update_extension()["version"] == "0.9.2"
        # shutdown() during quit must NOT delete the handed-off installer
        ctrl.shutdown()
        assert spawned_paths[0].is_file()

    def test_spawn_oserror_keeps_ferry_running_and_cleans_up(self, app_dir, tmp_path, ext_dir):
        exe = self._win_install(tmp_path)
        data = b"installer-bytes"

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(data)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(data)}  Ferry-Setup-x64.exe\n")
            return FakeResponse(200, content=data, headers={"Content-Length": str(len(data))})

        quit_mock = Mock()
        ctrl = _make_controller(
            tmp_path, ext_dir,
            platform_name="win32", frozen=True, executable=str(exe),
            http_get=fake_get, spawn_windows=Mock(side_effect=OSError("blocked")), quit_fn=quit_mock,
        )
        ctrl.subscribe(lambda s: ctrl.confirm_windows_launch()
                       if s.status == up.UpdateStatus.READY_TO_CONFIRM_WINDOWS else None)
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        assert ctrl.snapshot().status == up.UpdateStatus.ERROR
        assert ctrl.snapshot().can_retry is True
        quit_mock.assert_not_called()
        assert user_config.get_pre_update_extension()["hash"] is None
        assert list((tmp_path / "tmp").glob("ferry-update-*")) == []

    def test_portable_zip_without_uninstaller_falls_back_to_manual(self, app_dir, tmp_path, ext_dir):
        portable = tmp_path / "Portable" / "Ferry.exe"
        portable.parent.mkdir()
        portable.write_bytes(b"exe")
        ctrl = _make_controller(tmp_path, ext_dir, platform_name="win32", frozen=True, executable=str(portable))
        assert ctrl.snapshot().apply_mode == "manual"

    def test_stale_temp_cleanup_removes_only_old_entries(self, tmp_path):
        old_dir = tmp_path / "ferry-update-old"
        new_dir = tmp_path / "ferry-update-new"
        old_dir.mkdir()
        new_dir.mkdir()
        os.utime(old_dir, (1000, 1000))
        os.utime(new_dir, (99_000, 99_000))
        appimage = tmp_path / "Ferry.AppImage"
        appimage.write_bytes(b"app")
        old_part = tmp_path / ".Ferry.AppImage.part.111"
        old_part.write_bytes(b"part")
        os.utime(old_part, (1000, 1000))

        up.cleanup_stale_temp_files(temp_root=tmp_path, appimage_target=appimage, now=100_000.0)
        assert not old_dir.exists()
        assert new_dir.exists()
        assert not old_part.exists()


# ---------------------------------------------------------------- migration gate

class TestMigrationDeferral:
    def test_waits_for_active_job_and_proceeds_when_paused_between_playlists(self, app_dir, tmp_path, ext_dir):
        appimage = tmp_path / "Ferry.AppImage"
        appimage.write_bytes(b"old")
        os.chmod(appimage, 0o755)
        new_bytes = b"new-binary"

        statuses = iter([
            {"is_running": True, "current_job": {"id": "1"}, "in_progress_jobs": 1, "queued_jobs": 1, "is_paused": False},
            {"is_running": True, "current_job": {"id": "1"}, "in_progress_jobs": 1, "queued_jobs": 1, "is_paused": False},
            {"is_running": True, "current_job": None, "in_progress_jobs": 0, "queued_jobs": 1, "is_paused": True},
        ])
        current_status = {"s": next(statuses)}

        manager = Mock(
            get_migration_status=lambda: current_status["s"],
            pause_migrations=Mock(),
            cancel_all=Mock(),
        )
        seen_statuses = []

        def fake_sleep(_s):
            current_status["s"] = next(statuses)

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(new_bytes)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(new_bytes)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=new_bytes, headers={"Content-Length": str(len(new_bytes))})

        quit_mock = Mock()
        ctrl = _make_controller(
            tmp_path, ext_dir,
            app_state={"migration_manager": manager},
            platform_name="linux", frozen=True, environ={"APPIMAGE": str(appimage)},
            http_get=fake_get, spawn_linux=Mock(), quit_fn=quit_mock, sleep_fn=fake_sleep,
        )
        ctrl.subscribe(lambda s: seen_statuses.append(s.status))
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        assert up.UpdateStatus.WAITING_FOR_MIGRATION in seen_statuses
        assert appimage.read_bytes() == new_bytes
        quit_mock.assert_called_once()
        manager.cancel_all.assert_not_called()

    def test_inter_job_gap_calls_pause_migrations_and_resumes_after_restart(self, app_dir, tmp_path, ext_dir):
        appimage = tmp_path / "Ferry.AppImage"
        appimage.write_bytes(b"old")
        os.chmod(appimage, 0o755)
        new_bytes = b"new-binary"

        manager = Mock(
            get_migration_status=lambda: {
                "is_running": True, "current_job": None,
                "in_progress_jobs": 0, "queued_jobs": 2, "is_paused": False,
            },
            pause_migrations=Mock(),
            cancel_all=Mock(),
        )

        def fake_get(url, **kw):
            if url == app_config.RELEASES_API_URL:
                return FakeResponse(200, json_data=_release_payload(asset_size=len(new_bytes)))
            if url.endswith("SHA256SUMS"):
                return FakeResponse(200, text=f"{_sha256(new_bytes)}  Ferry-x86_64.AppImage\n")
            return FakeResponse(200, content=new_bytes, headers={"Content-Length": str(len(new_bytes))})

        ctrl = _make_controller(
            tmp_path, ext_dir,
            app_state={"migration_manager": manager},
            platform_name="linux", frozen=True, environ={"APPIMAGE": str(appimage)},
            http_get=fake_get, spawn_linux=Mock(), quit_fn=Mock(),
        )
        ctrl.check_for_updates(force=True, reason="manual")
        ctrl.start_update()
        manager.pause_migrations.assert_called_once()
        manager.cancel_all.assert_not_called()

    def test_paused_auth_is_safe_to_restart_and_resumes_cleanly(self, app_dir):
        db = app_dir / "cache.db"
        cm = CacheManager(db_path=str(db))
        try:
            cm.cache_tracks([{"id": "t1", "name": "Song", "artists": ["A"]}], "p1")
            worker = BackgroundWorker(cm)
            job_id = worker.add_job("Mix", "p1", [{"id": "t1", "name": "Song", "artists": ["A"]}], lambda *a, **k: {})
            worker._update_job_status(job_id, worker.PAUSED_AUTH_STATUS)
            state = {"migration_manager": Mock(get_migration_status=lambda: {
                "is_running": True, "current_job": None, "in_progress_jobs": 0,
                "paused_auth_jobs": 1, "queued_jobs": 0, "is_paused": False,
            })}
            assert up.is_migration_blocking_update(state) is False
            requeued = worker.resume_incomplete_migrations(migrator_func=lambda *a, **k: {})
            assert requeued == [job_id]
        finally:
            cm.close()


# ---------------------------------------------------------------- extension detection & isolation

class TestExtensionFingerprintAndIsolation:
    def test_fresh_install_seeds_without_notice_then_detects_content_change(self, app_dir, tmp_path, ext_dir):
        ctrl = _make_controller(tmp_path, ext_dir)
        assert ctrl.record_extension_state_on_startup() is False
        assert ctrl.snapshot().extension_reload_needed is False

        # Firefox / metadata files do not trigger Chromium reload notice.
        (ext_dir / "manifest.firefox.json").write_text('{"version": "0.9.9"}', encoding="utf-8")
        (ext_dir / "ferry-connector.xpi").write_bytes(b"xpi")
        (ext_dir / ".ferry-version").write_text("0.9.3", encoding="utf-8")
        (ext_dir / "README.md").write_text("updated docs", encoding="utf-8")
        assert ctrl.record_extension_state_on_startup() is False

        # Silent JS change with unchanged manifest version still triggers reload notice.
        (ext_dir / "background.js").write_text("console.log('v2');", encoding="utf-8")
        assert ctrl.record_extension_state_on_startup() is True
        assert ctrl.snapshot().extension_reload_needed is True

        # Persists across restart until dismissed.
        ctrl2 = _make_controller(tmp_path, ext_dir)
        assert ctrl2.record_extension_state_on_startup() is True
        ctrl2.dismiss_extension_reload()
        assert ctrl2.snapshot().extension_reload_needed is False
        ctrl3 = _make_controller(tmp_path, ext_dir)
        assert ctrl3.record_extension_state_on_startup() is False

    def test_pre_update_extension_hash_triggers_notice_from_092_baseline(self, app_dir, tmp_path, ext_dir):
        old_ver, old_hash = up.compute_extension_fingerprint(ext_dir)
        user_config.set_pre_update_extension(old_ver, old_hash)
        (ext_dir / "background.js").write_text("console.log('updated');", encoding="utf-8")
        ctrl = _make_controller(tmp_path, ext_dir)
        assert ctrl.record_extension_state_on_startup() is True

    def test_native_host_never_imports_updater(self, tmp_path):
        script = (
            "import runpy, sys; sys.argv = ['main.py', '--native-host']\n"
            "try:\n    runpy.run_path('main.py', run_name='__main__')\n"
            "except SystemExit:\n    pass\n"
            "sys.stderr.write('HAS_UPDATER:' + str('src.utils.updater' in sys.modules))\n"
        )
        env = dict(os.environ, HOME=str(tmp_path), USERPROFILE=str(tmp_path))
        env.pop("FERRY_NO_HUB", None)
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=REPO,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        )
        assert b"HAS_UPDATER:False" in proc.stderr, proc.stderr

