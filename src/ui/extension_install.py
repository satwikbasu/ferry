"""Install guide for the capture extension while it is not in the stores.

Store buttons pointed at placeholder listings ("Add to Chrome" opened a page
that doesn't exist). Until ``EXTENSION_PUBLISHED`` is True, Connect and
Settings open this guide instead: it opens the bundled extension folder and
walks through Load unpacked in Chrome, Edge or Brave, or adds the signed Firefox file.
The app notices the extension by itself afterwards (Connect's existing wait), so
there is no "done" bookkeeping.
"""

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

import flet as ft

from config import app_config
from src.ui import kit, theme
from src.ui.theme import RADIUS

logger = logging.getLogger(__name__)

# The source folder (not extension/dist, gitignored build output), or the
# installed app's copy when frozen; see app_config.extension_dir(). Its manifest
# carries the "key", so Load unpacked gives the pinned extension ID.
EXTENSION_DIR = Path(app_config.extension_dir())

# The supported browsers, in the order offered.
# browser key -> (name, address of its extensions page)
BROWSERS = {
    "chrome": ("Chrome", "chrome://extensions"),
    "edge": ("Edge", "edge://extensions"),
    "brave": ("Brave", "brave://extensions"),
    "firefox": ("Firefox", "about:addons"),
}
# Firefox only installs add-ons Mozilla has signed. The release build puts the signed file in the
# extension folder (the Chromium browsers ignore it); the installer and AppImage carry it along.
FIREFOX_ADDON = "ferry-connector.xpi"
# Where each browser puts its Developer mode switch.
_DEV_MODE_WHERE = {"chrome": "top right", "edge": "on the left", "brave": "top right"}


def open_extension_folder(path: Optional[Path] = None) -> bool:
    """Show the unpacked extension in the OS file manager. False if it can't."""
    path = path or EXTENSION_DIR
    if not path.is_dir():
        logger.error("Extension folder missing: %s", path)
        return False
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa: S606 - a folder we ship
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not open the extension folder: %s", e)
        return False


def firefox_addon_path(folder: Optional[Path] = None) -> Path:
    return (folder or EXTENSION_DIR) / FIREFOX_ADDON


def find_firefox() -> Optional[str]:
    """The Firefox program, or None. Looks where each system keeps it."""
    found = shutil.which("firefox")
    if found:
        return found
    if sys.platform.startswith("win"):
        try:
            import winreg
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe") as k:
                        path = winreg.QueryValue(k, None)
                        if path and os.path.isfile(path):
                            return path
                except OSError:
                    continue
        except ImportError:
            pass
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base and os.path.isfile(os.path.join(base, "Mozilla Firefox", "firefox.exe")):
                return os.path.join(base, "Mozilla Firefox", "firefox.exe")
    elif sys.platform == "darwin":
        for app in ("/Applications/Firefox.app", os.path.expanduser("~/Applications/Firefox.app")):
            if os.path.isdir(app):
                return app
    return None


def _readable_copy(addon: Path) -> Path:
    """Firefox from a Linux snap cannot read hidden folders such as ~/.local, so the file is copied
    to the Downloads folder (or the home folder) first. Everywhere else the file is used where it is."""
    if not sys.platform.startswith("linux"):
        return addon
    home = Path.home()
    target_dir = home / "Downloads" if (home / "Downloads").is_dir() else home
    target = target_dir / FIREFOX_ADDON
    try:
        shutil.copyfile(addon, target)
        return target
    except OSError as e:
        logger.warning("Could not copy the Firefox add-on to %s: %s", target_dir, e)
        return addon


def open_in_firefox(addon: Optional[Path] = None) -> bool:
    """Open the signed add-on in Firefox, which then asks the person to add it. False if that can't be done."""
    addon = addon or firefox_addon_path()
    if not addon.is_file():
        logger.error("Firefox add-on missing: %s", addon)
        return False
    firefox = find_firefox()
    if not firefox:
        logger.warning("Firefox was not found")
        return False
    addon = _readable_copy(addon)
    try:
        if firefox.endswith(".app"):
            subprocess.Popen(["open", "-a", firefox, str(addon)])
        else:
            subprocess.Popen([firefox, str(addon)])
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not start Firefox: %s", e)
        return False


def steps(browser: str) -> list:
    name, address = BROWSERS[browser]
    if browser == "firefox":
        return [
            "Click Add to Firefox below. Firefox opens and asks whether to add Ferry Connector.",
            "Click Add in Firefox's message. That's all: Ferry notices it by itself.",
            "",
        ]
    return [
        f"In {name}, open {address} (paste it into the address bar).",
        f"Turn on Developer mode, {_DEV_MODE_WHERE[browser]}.",
        "Click Load unpacked. Paste the folder location below into the bar at the top "
        f"of the window that opens, press Enter, then click {_PICK_BUTTON}.",
    ]


# The folder picker's confirm button ("Select Folder" on Windows).
_PICK_BUTTON = "Select Folder" if sys.platform == "win32" else "Select"


def open_install_guide(page: ft.Page, browser: str = "chrome",
                       on_close: Optional[Callable[[], None]] = None) -> ft.AlertDialog:
    """Show the guide (opening the folder for the Chromium browsers). ``on_close`` runs when it is dismissed.

    The guide opens on ``browser`` and has a Chrome / Edge / Brave / Firefox switch, so
    whoever uses another browser can follow it too.
    """
    if browser not in BROWSERS:
        browser = "chrome"
    c = lambda role: theme.role_color(page, role)  # noqa: E731
    folder_opened = open_extension_folder() if browser != "firefox" else True
    state = {"browser": browser}

    copy_label = ft.Text("Copy", style=theme.text_style("labelLarge"), color=c("primary"))
    folder_copy_label = ft.Text("Copy", style=theme.text_style("labelLarge"), color=c("primary"))
    title = kit.text("", page, "headlineSmall")
    address_text = ft.Text("", style=theme.text_style("mono"), color=c("onSurface"), expand=True,
                           selectable=True)
    step_texts = [kit.text("", page, "bodyLarge") for _ in steps(browser)]
    intro = kit.text("", page, "bodyLarge", "onSurfaceVariant")
    chooser = ft.Row(spacing=0)
    firefox_note = kit.text("", page, "bodyMedium", "onSurfaceVariant")

    def copy(_=None):
        try:
            page.set_clipboard(BROWSERS[state["browser"]][1])
            copy_label.value = "Copied"
            folder_copy_label.value = "Copy"
            page.update()
        except Exception as e:  # noqa: BLE001 - clipboard is a convenience
            logger.debug("Clipboard unavailable: %s", e)

    def copy_folder(_=None):
        try:
            page.set_clipboard(str(EXTENSION_DIR))
            folder_copy_label.value = "Copied"
            copy_label.value = "Copy"
            page.update()
        except Exception as e:  # noqa: BLE001 - clipboard is a convenience
            logger.debug("Clipboard unavailable: %s", e)

    def close(_=None):
        dialog.open = False
        try:
            page.update()
        except Exception:  # noqa: BLE001
            pass
        if on_close:
            on_close()

    def choose(key):
        state["browser"] = key
        render()
        try:
            page.update()
        except Exception:  # noqa: BLE001
            pass

    def add_to_firefox(_=None):
        ok = open_in_firefox()
        firefox_note.value = ("" if ok else
                              "Couldn't open Firefox. Is it installed? You can also open Firefox, then drag "
                              f"the file {firefox_addon_path()} onto it.")
        firefox_note.visible = not ok
        try:
            page.update()
        except Exception:  # noqa: BLE001
            pass

    def render():
        key = state["browser"]
        name, address = BROWSERS[key]
        is_firefox = key == "firefox"
        title.value = f"Add the extension to {name}"
        address_text.value = address
        copy_label.value = "Copy"
        lines = steps(key)
        for text_control, line in zip(step_texts, lines):
            text_control.value = line
        for row, line in zip(rows, lines):
            row.visible = bool(line)
        address_row.visible = not is_firefox
        folder_row.visible = not is_firefox
        firefox_button.visible = is_firefox
        firefox_note.visible = is_firefox and bool(firefox_note.value)
        intro.value = ("It isn't in the store yet, so it's added from a file. Two steps:" if is_firefox else
                       "It isn't in the store yet, so it's added by hand once. Three steps:")
        if len(dialog.actions) > 1:
            dialog.actions[0].visible = not is_firefox
        segments = []
        for i, (k, (label, _address)) in enumerate(BROWSERS.items()):
            selected = k == key
            segments.append(ft.Container(
                ft.Text(label, style=theme.text_style("labelLarge"),
                        color=c("onSecondaryContainer" if selected else "onSurface")),
                expand=1, height=36, alignment=ft.alignment.center,
                bgcolor=c("secondaryContainer") if selected else None,
                border=ft.border.only(left=ft.BorderSide(1, c("outline"))) if i else None,
                on_click=lambda e, k=k: choose(k), data=f"browser:{k}"))
        chooser.controls = segments
        dialog.data = f"install-guide:{key}"

    rows = []
    for i, text_control in enumerate(step_texts, 1):
        rows.append(ft.Row([
            ft.Container(kit.text(str(i), page, "labelLarge", "onPrimaryContainer"),
                         width=28, height=28, border_radius=RADIUS["full"],
                         bgcolor=c("primaryContainer"), alignment=ft.alignment.center),
            ft.Container(text_control, expand=True),
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.START))
    address_row = ft.Container(ft.Row([
        address_text,
        ft.TextButton(content=copy_label, on_click=copy, data="copy_address"),
    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=c("surfaceContainerHighest"), border_radius=RADIUS["md"],
        padding=ft.padding.only(left=14, right=4, top=2, bottom=2))
    folder_row = ft.Container(ft.Row([
        ft.Text(str(EXTENSION_DIR), style=theme.text_style("mono"), color=c("onSurface"),
                expand=True, selectable=True),
        ft.TextButton(content=folder_copy_label, on_click=copy_folder, data="copy_folder"),
    ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor=c("surfaceContainerHighest"), border_radius=RADIUS["md"],
        padding=ft.padding.only(left=14, right=4, top=2, bottom=2), data="folder_row")
    chooser_box = ft.Container(chooser, height=38, padding=1, border=ft.border.all(1, c("outline")),
                               border_radius=RADIUS["full"], clip_behavior=ft.ClipBehavior.HARD_EDGE,
                               data="browser-chooser")
    firefox_button = ft.Row([kit.primary_button(page, "Add to Firefox", add_to_firefox, large=False)],
                            data="firefox_button")
    firefox_note.visible = False
    notes = [firefox_note,
             kit.text("We'll notice it as soon as it's added. No need to come back and click anything.",
                      page, "bodyMedium", "onSurfaceVariant")]
    if not folder_opened:
        notes.insert(0, kit.banner(page, "warning",
                                   f"Couldn't open the folder. It's here: {EXTENSION_DIR}"))

    dialog = ft.AlertDialog(
        modal=True, bgcolor=c("surfaceContainerHigh"),
        shape=ft.RoundedRectangleBorder(radius=RADIUS["xl"]),
        title=title,
        content=ft.Container(ft.Column(
            [chooser_box, intro,
             rows[0], address_row, firefox_button, *rows[1:], folder_row, *notes],
            spacing=14, tight=True), width=440),
        actions=[kit.outlined_button(page, "Open the folder again",
                                     on_click=lambda e: open_extension_folder()),
                 kit.primary_button(page, "Done", on_click=close, large=False)],
        actions_alignment=ft.MainAxisAlignment.END)
    render()
    dialog.copy_label = copy_label
    dialog.folder_copy_label = folder_copy_label
    dialog.choose = choose
    try:
        page.open(dialog)
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not open dialog: %s", e)
    return dialog
