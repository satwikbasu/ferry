"""Compact in-app update bar, extension reload prompt, and SmartScreen notice.

All colors and type styles come from ``src.ui.theme`` and ``src.ui.kit``.
Subscribes safely to ``UpdateController`` and unsubscribes automatically when
another screen mounts its host or ``detach()`` is called.
"""

from __future__ import annotations

import logging
import webbrowser
from typing import Any, Callable, Dict, List, Optional

import flet as ft

from config import app_config
from src.ui import kit, theme
from src.ui.theme import RADIUS, SPACE
from src.utils.updater import (
    EXTENSION_RELOAD_MESSAGE,
    UpdateController,
    UpdateSnapshot,
    UpdateStatus,
)

logger = logging.getLogger(__name__)

SMARTSCREEN_TITLE = "Ready to install update"
SMARTSCREEN_BODY = (
    "Windows may show a SmartScreen warning because Ferry's installer is not "
    "signed yet. If you see \"Windows protected your PC\", click More info and "
    "then Run anyway. Your Ferry data and playlists stay intact."
)


def _open_url(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception as exc:
        logger.debug("Could not open browser URL: %s", exc)


def show_windows_smartscreen_dialog(
    page: ft.Page,
    controller: UpdateController,
    version: str,
    on_close: Optional[Callable[[], None]] = None,
) -> ft.AlertDialog:
    """Warn the user that Windows SmartScreen may appear before running Setup."""
    c = lambda role: theme.role_color(page, role)  # noqa: E731
    closed = {"done": False}

    def finish(accepted: bool) -> None:
        if closed["done"]:
            return
        closed["done"] = True
        try:
            page.close(dialog)
        except Exception:
            dialog.open = False
            try:
                page.update()
            except Exception:
                pass
        if on_close is not None:
            on_close()
        if accepted:
            controller.confirm_windows_launch()
        else:
            controller.cancel_update()

    dialog = ft.AlertDialog(
        modal=True,
        bgcolor=c("surfaceContainerHigh"),
        shape=ft.RoundedRectangleBorder(radius=RADIUS["xl"]),
        title=ft.Text(
            f"{SMARTSCREEN_TITLE} ({version})",
            style=theme.text_style("titleLarge"),
            color=c("onSurface"),
        ),
        content=ft.Container(
            kit.text(SMARTSCREEN_BODY, page, "bodyMedium", "onSurfaceVariant"),
            width=440,
        ),
        actions=[
            kit.text_button(page, "Cancel", lambda e: finish(False)),
            kit.primary_button(
                page,
                "Install and restart",
                lambda e: finish(True),
                large=False,
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
        data="smartscreen_dialog",
    )
    try:
        page.open(dialog)
    except Exception:
        try:
            page.overlay.append(dialog)
            dialog.open = True
            page.update()
        except Exception:
            pass
    return dialog


class UpdateBannerHost(ft.Container):
    """Reactive slim bar placed below the header on redesigned screens."""

    def __init__(
        self,
        page: ft.Page,
        app_state: Dict[str, Any],
        open_url: Optional[Callable[[str], None]] = None,
        show_extension_guide: Optional[Callable[[], None]] = None,
        open_smartscreen: Optional[Callable[[ft.Page, UpdateController, str, Callable[[], None]], Any]] = None,
        show_errors: bool = True,
        on_snapshot: Optional[Callable[[UpdateSnapshot], None]] = None,
    ):
        self._page = page
        self._app_state = app_state
        self._controller: Optional[UpdateController] = app_state.get("update_controller")
        self._open_url = open_url or _open_url
        self._show_extension_guide = show_extension_guide
        self._open_smartscreen = open_smartscreen or show_windows_smartscreen_dialog
        self._show_errors = show_errors
        self._on_snapshot_cb = on_snapshot
        self._mounted = True
        self._smartscreen_open = False
        self._error_dismissed = False
        self._last_error_message = ""
        self._column = ft.Column([], spacing=SPACE["xs"], tight=True)

        super().__init__(
            content=self._column,
            padding=ft.padding.symmetric(horizontal=SPACE["xl"], vertical=SPACE["xs"]),
            visible=False,
            data="update_banner",
        )
        self._attach()
        if self._controller is not None:
            self.render_snapshot(self._controller.snapshot())

    def _attach(self) -> None:
        previous = self._app_state.get("_active_update_banner")
        if previous is not None and previous is not self:
            try:
                previous.detach()
            except Exception:
                pass
        self._app_state["_active_update_banner"] = self
        if self._controller is not None:
            self._controller.subscribe(self._on_snapshot)

    def detach(self) -> None:
        """Stop receiving controller updates once this screen is replaced."""
        if not self._mounted:
            return
        self._mounted = False
        if self._controller is not None:
            self._controller.unsubscribe(self._on_snapshot)
        if self._app_state.get("_active_update_banner") is self:
            self._app_state["_active_update_banner"] = None

    def _c(self, role: str) -> str:
        return theme.role_color(self._page, role)

    def _on_snapshot(self, snap: UpdateSnapshot) -> None:
        if not self._mounted:
            return
        self.render_snapshot(snap)
        if self._on_snapshot_cb is not None:
            try:
                self._on_snapshot_cb(snap)
            except Exception as exc:
                logger.debug("Update snapshot callback failed: %s", exc)
        if (
            snap.status == UpdateStatus.READY_TO_CONFIRM_WINDOWS
            and snap.available is not None
            and not self._smartscreen_open
            and self._controller is not None
        ):
            self._smartscreen_open = True

            def on_close() -> None:
                self._smartscreen_open = False

            try:
                self._open_smartscreen(self._page, self._controller, snap.available.version, on_close)
            except Exception as exc:
                self._smartscreen_open = False
                logger.debug("Could not open SmartScreen dialog: %s", exc)
        elif snap.status != UpdateStatus.READY_TO_CONFIRM_WINDOWS:
            self._smartscreen_open = False

        if self._mounted:
            try:
                self._page.update()
            except Exception:
                pass

    def refresh(self) -> None:
        """Re-render with the current snapshot and theme colors (no unsubscribe)."""
        if not self._mounted or self._controller is None:
            return
        self.render_snapshot(self._controller.snapshot())

    def _small_bar(self, kind: str, content: ft.Control, data: str) -> ft.Container:
        bg_role, fg_role, _icon = kit._BANNERS[kind]
        return ft.Container(
            content=content,
            bgcolor=self._c(bg_role),
            border_radius=RADIUS["md"],
            padding=ft.padding.symmetric(horizontal=SPACE["lg"], vertical=SPACE["sm"]),
            data=data,
        )

    def _link_button(self, label: str, fg_role: str, on_click, data: str) -> ft.TextButton:
        return ft.TextButton(
            text=label,
            on_click=on_click,
            height=32,
            data=data,
            style=ft.ButtonStyle(
                shape=ft.StadiumBorder(),
                color=self._c(fg_role),
                padding=ft.padding.symmetric(horizontal=10),
                text_style=theme.text_style("labelLarge"),
            ),
        )

    def _pill_action(self, label: str, bg_role: str, fg_role: str, on_click, data: str) -> ft.FilledButton:
        return ft.FilledButton(
            text=label,
            on_click=on_click,
            height=32,
            data=data,
            style=ft.ButtonStyle(
                shape=ft.StadiumBorder(),
                bgcolor=self._c(bg_role),
                color=self._c(fg_role),
                padding=ft.padding.symmetric(horizontal=14),
                text_style=theme.text_style("labelLarge"),
            ),
        )

    def _build_extension_bar(self) -> ft.Control:
        bg_role, fg_role, _icon = kit._BANNERS["warning"]
        actions: List[ft.Control] = []

        def open_guide(e=None) -> None:
            if self._show_extension_guide is not None:
                self._show_extension_guide()
                return
            from src.ui.extension_install import open_install_guide
            open_install_guide(self._page, "chrome")

        def dismiss(e=None) -> None:
            if self._controller is not None:
                self._controller.dismiss_extension_reload()

        actions.append(self._link_button("How to reload", fg_role, open_guide, "update:ext_guide"))
        actions.append(self._pill_action("Got it", fg_role, bg_role, dismiss, "update:ext_dismiss"))
        row = ft.Row(
            [
                ft.Icon(ft.Icons.EXTENSION_OUTLINED, size=18, color=self._c(fg_role)),
                ft.Text(
                    EXTENSION_RELOAD_MESSAGE,
                    style=theme.text_style("bodyMedium"),
                    color=self._c(fg_role),
                    expand=True,
                ),
                *actions,
            ],
            spacing=SPACE["sm"],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        return self._small_bar("warning", row, "update_banner:extension_reload")

    def _build_update_bar(self, snap: UpdateSnapshot) -> Optional[ft.Control]:
        ctrl = self._controller
        if ctrl is None:
            return None
        info = snap.available

        if snap.status == UpdateStatus.AVAILABLE and info is not None:
            release_url = info.release_url or app_config.RELEASES_PAGE_URL
            bg_role, fg_role, _icon = kit._BANNERS["info"]
            actions: List[ft.Control] = [
                self._link_button(
                    "What changed",
                    fg_role,
                    lambda e, u=release_url: self._open_url(u),
                    "update:what_changed",
                )
            ]
            if snap.apply_mode == "manual":
                actions.append(
                    self._pill_action(
                        "Download",
                        fg_role,
                        bg_role,
                        lambda e, u=release_url: self._open_url(u),
                        "update:download_manual",
                    )
                )
            else:
                actions.append(
                    self._pill_action(
                        "Update",
                        fg_role,
                        bg_role,
                        lambda e: ctrl.start_update(),
                        "update:start",
                    )
                )
            row = ft.Row(
                [
                    ft.Icon(ft.Icons.SYSTEM_UPDATE_ALT_ROUNDED, size=18, color=self._c(fg_role)),
                    ft.Text(
                        f"Ferry {info.version} is available",
                        style=theme.text_style("bodyMedium"),
                        color=self._c(fg_role),
                        expand=True,
                    ),
                    *actions,
                ],
                spacing=SPACE["sm"],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            return self._small_bar("info", row, "update_banner:available")

        if snap.status in (UpdateStatus.DOWNLOADING, UpdateStatus.VERIFYING):
            bg_role, fg_role, _icon = kit._BANNERS["info"]
            pct = f" {int(snap.progress * 100)}%" if snap.progress is not None else ""
            label = (
                "Checking the download..."
                if snap.status == UpdateStatus.VERIFYING
                else f"{snap.message}{pct}"
            )
            row = ft.Row(
                [
                    ft.ProgressRing(width=16, height=16, stroke_width=2, color=self._c(fg_role)),
                    ft.Column(
                        [
                            ft.Text(
                                label,
                                style=theme.text_style("bodyMedium"),
                                color=self._c(fg_role),
                            ),
                            ft.ProgressBar(
                                value=snap.progress,
                                color=self._c(fg_role),
                                bgcolor=self._c("surfaceContainerHighest"),
                                height=4,
                                border_radius=2,
                            ),
                        ],
                        spacing=4,
                        expand=True,
                    ),
                    self._link_button("Cancel", fg_role, lambda e: ctrl.cancel_update(), "update:cancel"),
                ],
                spacing=SPACE["sm"],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            return self._small_bar("info", row, "update_banner:downloading")

        if snap.status == UpdateStatus.WAITING_FOR_MIGRATION:
            bg_role, fg_role, _icon = kit._BANNERS["warning"]
            actions = []
            if not snap.migration_paused:
                actions.append(
                    self._pill_action(
                        "Pause after this playlist",
                        fg_role,
                        bg_role,
                        lambda e: ctrl.pause_after_current_playlist(),
                        "update:pause_migration",
                    )
                )
            actions.append(
                self._link_button("Cancel", fg_role, lambda e: ctrl.cancel_update(), "update:cancel")
            )
            row = ft.Row(
                [
                    ft.Icon(ft.Icons.HOURGLASS_TOP_ROUNDED, size=18, color=self._c(fg_role)),
                    ft.Text(
                        snap.message,
                        style=theme.text_style("bodyMedium"),
                        color=self._c(fg_role),
                        expand=True,
                    ),
                    *actions,
                ],
                spacing=SPACE["sm"],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            return self._small_bar("warning", row, "update_banner:waiting")

        if snap.status == UpdateStatus.APPLYING:
            bg_role, fg_role, _icon = kit._BANNERS["info"]
            row = ft.Row(
                [
                    ft.ProgressRing(width=16, height=16, stroke_width=2, color=self._c(fg_role)),
                    ft.Text(
                        snap.message,
                        style=theme.text_style("bodyMedium"),
                        color=self._c(fg_role),
                        expand=True,
                    ),
                ],
                spacing=SPACE["sm"],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            return self._small_bar("info", row, "update_banner:applying")

        if snap.status == UpdateStatus.ERROR and self._show_errors and snap.message:
            if snap.message != self._last_error_message:
                self._error_dismissed = False
                self._last_error_message = snap.message
            if self._error_dismissed:
                return None
            bg_role, fg_role, _icon = kit._BANNERS["error"]
            actions = []
            if snap.can_retry:
                actions.append(
                    self._pill_action(
                        "Retry",
                        fg_role,
                        bg_role,
                        lambda e: ctrl.retry(),
                        "update:retry",
                    )
                )

            def dismiss_error(e=None) -> None:
                self._error_dismissed = True
                if self._controller is not None and snap.available is not None and not snap.manual_relaunch_needed:
                    self._controller.cancel_update()
                else:
                    self.render_snapshot(snap)
                    try:
                        self._page.update()
                    except Exception:
                        pass

            actions.append(self._link_button("Dismiss", fg_role, dismiss_error, "update:dismiss_error"))
            row = ft.Row(
                [
                    ft.Icon(ft.Icons.ERROR_OUTLINE_ROUNDED, size=18, color=self._c(fg_role)),
                    ft.Text(
                        snap.message,
                        style=theme.text_style("bodyMedium"),
                        color=self._c(fg_role),
                        expand=True,
                    ),
                    *actions,
                ],
                spacing=SPACE["sm"],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            return self._small_bar("error", row, "update_banner:error")

        if snap.status != UpdateStatus.ERROR:
            self._error_dismissed = False
            self._last_error_message = ""
        return None

    def render_snapshot(self, snap: UpdateSnapshot) -> None:
        bars: List[ft.Control] = []
        if snap.extension_reload_needed:
            bars.append(self._build_extension_bar())
        update_bar = self._build_update_bar(snap)
        if update_bar is not None:
            bars.append(update_bar)
        self._column.controls = bars
        self.bgcolor = self._c("surface")
        self.visible = bool(bars)


def make_update_banner(
    page: ft.Page,
    app_state: Dict[str, Any],
    show_errors: bool = True,
) -> Optional[UpdateBannerHost]:
    """Return a mounted ``UpdateBannerHost`` when an updater controller exists."""
    if not app_state or app_state.get("update_controller") is None:
        return None
    return UpdateBannerHost(page, app_state, show_errors=show_errors)
