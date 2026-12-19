"""UI tests for UpdateBannerHost, SmartScreen dialog, and Settings > About updater controls."""

import asyncio
from unittest.mock import Mock, patch

import flet as ft
import pytest

from config import app_config
from src.ui import theme
from src.ui import update_banner as ub
from src.ui.screens import settings_screen as ss
from src.ui.screens.settings_screen import SettingsScreen
from src.utils import updater as up
from src.utils import user_config

BANNED_SETTINGS_WORDS = (
    "save", "rate limit", "daily operation", "client secret",
    "oauth", "advanced", ".env", "headers.json",
)


def _all_text(control) -> str:
    found = []

    def walk(c):
        if c is None:
            return
        if isinstance(getattr(c, "text", None), str) and not isinstance(c, ft.Text):
            found.append(c.text)
        if isinstance(c, ft.Text):
            found.append(c.value or "")
            for span in c.spans or []:
                found.append(span.text or "")
        for attr in ("content", "controls", "actions"):
            child = getattr(c, attr, None)
            if isinstance(child, list):
                for x in child:
                    walk(x)
            elif child is not None and hasattr(child, "__dict__"):
                walk(child)

    walk(control)
    return " | ".join(found)


def _find_data(control, data):
    stack = [control]
    while stack:
        c = stack.pop(0)
        if c is None:
            continue
        if getattr(c, "data", None) == data:
            return c
        for attr in ("content", "controls", "actions"):
            child = getattr(c, attr, None)
            if isinstance(child, list):
                stack.extend(child)
            elif child is not None and hasattr(child, "__dict__"):
                stack.append(child)
    raise LookupError(data)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    app_dir = tmp_path / ".ferry"
    app_dir.mkdir()
    monkeypatch.setattr(app_config, "APP_DATA_DIR", str(app_dir))
    monkeypatch.setattr(ss, "run_in_background", lambda fn: fn())
    return tmp_path


@pytest.fixture
def page():
    p = Mock(spec=ft.Page)
    p.theme_mode = ft.ThemeMode.LIGHT
    p.overlay = []
    return p


def _fake_controller(snap: up.UpdateSnapshot):
    listeners = []
    ctrl = Mock()
    ctrl.snapshot = Mock(return_value=snap)
    ctrl.subscribe = Mock(side_effect=lambda cb: listeners.append(cb))
    ctrl.unsubscribe = Mock(side_effect=lambda cb: listeners.remove(cb) if cb in listeners else None)
    ctrl._emit = lambda s: (ctrl.snapshot.configure_mock(return_value=s), [cb(s) for cb in list(listeners)])
    ctrl._listeners = listeners
    return ctrl


class TestUpdateBannerHost:
    def test_available_banner_shows_compact_copy_and_actions(self, isolated_env, page):
        info = up.UpdateInfo(
            version="0.9.3",
            tag="v0.9.3",
            release_url="https://github.com/satwikbasu/ferry/releases/tag/v0.9.3",
            asset_name="Ferry-x86_64.AppImage",
            asset_url="https://github.com/satwikbasu/ferry/releases/download/v0.9.3/Ferry-x86_64.AppImage",
            checksums_url="https://github.com/satwikbasu/ferry/releases/download/v0.9.3/SHA256SUMS",
        )
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.AVAILABLE,
            available=info,
            apply_mode="linux_appimage",
            message="Ferry 0.9.3 is available",
        ))
        opened = []
        host = ub.UpdateBannerHost(page, {"update_controller": ctrl}, open_url=opened.append)
        text = _all_text(host)
        assert host.visible is True
        assert "Ferry 0.9.3 is available" in text
        assert "Update" in text
        assert "What changed" in text
        _find_data(host, "update:what_changed").on_click(None)
        assert opened == [info.release_url]
        _find_data(host, "update:start").on_click(None)
        ctrl.start_update.assert_called_once()

    def test_manual_mode_offers_download_link_instead_of_update(self, isolated_env, page):
        info = up.UpdateInfo(
            version="0.9.3", tag="v0.9.3",
            release_url="https://github.com/satwikbasu/ferry/releases/tag/v0.9.3",
        )
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.AVAILABLE, available=info, apply_mode="manual",
        ))
        opened = []
        host = ub.UpdateBannerHost(page, {"update_controller": ctrl}, open_url=opened.append)
        _find_data(host, "update:download_manual").on_click(None)
        assert opened == [info.release_url]

    def test_waiting_for_migration_and_extension_reload_copy(self, isolated_env, page):
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.WAITING_FOR_MIGRATION,
            message="Ferry 0.9.3 is ready. Waiting for the current playlist to finish before restarting.",
            migration_paused=False,
            extension_reload_needed=True,
        ))
        host = ub.UpdateBannerHost(page, {"update_controller": ctrl})
        text = _all_text(host)
        assert "If you loaded Ferry Connector in Chrome, Edge, or Brave" in text
        assert "Reload" in text
        assert "Pause after this playlist" in text
        _find_data(host, "update:pause_migration").on_click(None)
        ctrl.pause_after_current_playlist.assert_called_once()
        _find_data(host, "update:ext_dismiss").on_click(None)
        ctrl.dismiss_extension_reload.assert_called_once()

    def test_error_banner_retries_and_avoids_banned_copy(self, isolated_env, page):
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.ERROR,
            message=up.TOO_MANY_CHECKS_MESSAGE,
            can_retry=True,
        ))
        host = ub.UpdateBannerHost(page, {"update_controller": ctrl})
        text = _all_text(host)
        assert up.TOO_MANY_CHECKS_MESSAGE in text
        assert "—" not in text
        for word in BANNED_SETTINGS_WORDS:
            assert word not in text.lower()
        _find_data(host, "update:retry").on_click(None)
        ctrl.retry.assert_called_once()

    def test_smartscreen_dialog_copy_and_callbacks(self, isolated_env, page):
        ctrl = Mock()
        dialog = ub.show_windows_smartscreen_dialog(page, ctrl, "0.9.3")
        text = _all_text(dialog.content)
        assert "SmartScreen" in text
        assert "More info" in text and "Run anyway" in text
        dialog.actions[1].on_click(None)
        ctrl.confirm_windows_launch.assert_called_once()

        ctrl2 = Mock()
        dialog2 = ub.show_windows_smartscreen_dialog(page, ctrl2, "0.9.3")
        dialog2.actions[0].on_click(None)
        ctrl2.cancel_update.assert_called_once()

    def test_screen_transition_detaches_old_host_and_ignores_late_snapshots(self, isolated_env, page):
        ctrl = _fake_controller(up.UpdateSnapshot(status=up.UpdateStatus.IDLE))
        state = {"update_controller": ctrl}
        first = ub.UpdateBannerHost(page, state)
        assert len(ctrl._listeners) == 1
        second = ub.UpdateBannerHost(page, state)
        assert len(ctrl._listeners) == 1
        assert first._mounted is False
        assert state["_active_update_banner"] is second

        page.update.reset_mock()
        page.update.side_effect = RuntimeError("detached page")
        # Late update on second must never raise; first is unsubscribed.
        ctrl._emit(up.UpdateSnapshot(status=up.UpdateStatus.DOWNLOADING, progress=0.5, message="Downloading..."))
        assert page.update.call_count == 1
        assert first.visible is False


class TestSettingsAboutUpdater:
    def test_about_controls_and_auto_check_behavior(self, isolated_env, page):
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.UP_TO_DATE,
            message="You're up to date.",
        ))
        screen = SettingsScreen(page, {"token_manager": None, "capture_hub": None, "cache_manager": None,
                                       "update_controller": ctrl})
        screen.show()
        ctrl.check_for_updates.assert_called_once_with(force=True, reason="settings")

        text = _all_text(screen._root_column)
        assert f"Version {app_config.APP_VERSION}" in text
        assert "Check for updates" in text
        assert "You're up to date." in text
        assert "Check for updates automatically" in text
        assert ss.UPDATE_PRIVACY_NOTE in text
        assert "—" not in text
        for word in BANNED_SETTINGS_WORDS:
            assert word not in text.lower(), word

        # Disabling auto-check skips Settings-open check, manual button still works.
        screen.auto_update_switch.on_change(Mock(control=Mock(value=False)))
        assert user_config.get_auto_update_check() is False
        ctrl.check_for_updates.reset_mock()
        screen.show()
        ctrl.check_for_updates.assert_not_called()
        screen.check_updates_button.on_click(None)
        ctrl.check_for_updates.assert_called_once_with(force=True, reason="manual")

    def test_theme_switch_keeps_scroll_container_with_update_banner_present(self, isolated_env):
        from flet.core.connection import Connection

        class RecordingConnection(Connection):
            def __init__(self):
                super().__init__()
                self.batches = []
                self._next_id = 10

            def send_commands(self, session_id, commands):
                self.batches.append(commands)
                results = []
                for cmd in commands:
                    if cmd.name == "add":
                        ids = [str(self._next_id + i) for i in range(len(cmd.commands))]
                        self._next_id += len(cmd.commands)
                        results.append(" ".join(ids))
                return Mock(results=results)

        info = up.UpdateInfo(
            version="0.9.3", tag="v0.9.3",
            release_url="https://github.com/satwikbasu/ferry/releases/tag/v0.9.3",
        )
        ctrl = _fake_controller(up.UpdateSnapshot(
            status=up.UpdateStatus.AVAILABLE,
            available=info,
            apply_mode="linux_appimage",
            message="Ferry 0.9.3 is available",
        ))
        conn = RecordingConnection()
        loop = asyncio.new_event_loop()
        try:
            real_page = ft.Page(conn, "update-settings-test", loop)
            real_page._set_attr("platformBrightness", "light", False)
            theme.apply(real_page, "light")
            s = SettingsScreen(real_page, {"token_manager": None, "capture_hub": None,
                                           "cache_manager": None, "update_controller": ctrl})
            s.show()
            scroll_uid = s._scroll_column._Control__uid
            assert scroll_uid is not None
            assert s._update_banner_host.bgcolor == ft.Colors.SURFACE
            assert _find_data(s._update_banner_host, "update_banner:available").bgcolor == theme.TOKENS["color"]["light"]["infoContainer"]

            conn.batches.clear()
            s.set_appearance("dark")
            assert s._scroll_column._Control__uid == scroll_uid
            assert s._update_banner_host.bgcolor == ft.Colors.SURFACE
            assert _find_data(s._update_banner_host, "update_banner:available").bgcolor == theme.TOKENS["color"]["dark"]["infoContainer"]
            cmds = conn.batches[0]
            assert not any(c.name == "remove" and scroll_uid in c.values for c in cmds)
        finally:
            loop.close()

