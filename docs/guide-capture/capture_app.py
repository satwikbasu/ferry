"""Screenshots of the Ferry app itself, for the guide.

The real app runs in Flet's web mode (one process per screen state, each with
a brand-new temporary HOME, so nothing touches real data and nothing is signed
in). Playwright opens it at the app's window size and device scale 2. Screen
states that need accounts use small stand-ins with made-up sample data; no
network call is made.

    .venv/bin/python docs/guide-capture/capture_app.py            # every app shot
    .venv/bin/python docs/guide-capture/capture_app.py app-08-choose app-12-settings

Buttons named in shots.yaml ``mark`` get a highlight ring. Flet draws on a
canvas, so the script switches on Flutter's accessibility tree to find them.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCALE = 2

# Made-up sample library (no real people or accounts).
SAMPLE_PLAYLISTS = [
    ("liked_songs", "Liked Songs", 1284, False),
    ("pl1", "Road trip 2024", 212, True),
    ("pl2", "Sunday morning", 87, True),
    ("pl3", "Gym mix", 143, False),
    ("pl4", "Rainy day piano", 64, True),
    ("pl5", "Throwbacks", 5630, False),
    ("pl6", "Dinner party", 58, True),
    ("pl7", "Focus", 301, False),
]
# Made-up songs for the "couldn't find" list.
SAMPLE_MISSING = [
    ("Paper Lanterns (Live)", "The Quiet Hours"), ("Tidewater", "Mara Ellison"),
    ("Kitchen Radio", "Low Orchard"), ("Northbound (Demo)", "Fen & Field"),
    ("Small Hours", "June Okafor"), ("Glasshouse", "The Quiet Hours"),
    ("Saltwater Waltz", "Ines Varga"), ("Copper Sky", "Low Orchard"),
    ("Late Bloom", "Theo Brandt"), ("Signal Fire", "Fen & Field"),
    ("Blue Hour Bus", "Mara Ellison"), ("Lantern Street", "Ines Varga"),
]
SAMPLE_CLIENT_ID = "0123456789abcdef0123456789abcdef"   # not a real Client ID
# Made-up song titles shown on the "moving" screen.
SAMPLE_SONGS = [
    "Paper Boats", "Harbour Lights", "Slow Tide", "Neon Orchard", "Quiet Engines", "Winter Sun",
    "Coastal Drive", "Marigold", "Night Bus Home", "Open Window", "Static Garden", "Long Way Round",
    "Pocket Compass", "Velvet Hour", "Cinder and Sky", "Loose Change", "Afterglow Avenue", "Tin Roof",
    "Highway Hymn", "Second Wind", "Salt and Lime", "Daybreak Parade", "Backroom Blues", "Feather Weight",
]


# ----------------------------------------------------------------------------
# Inside the app process
# ----------------------------------------------------------------------------

def _serve_moving(page, st) -> None:
    """The 'Moving your music' screen, fed by a stand-in migration whose progress (0 to 1) is
    read from the file named in FERRY_SHOT_PROGRESS_FILE, so a driver can step through it."""
    import threading
    from src.ui.screens.migration_progress_screen import MigrationProgressScreen

    plist = [("j1", "Road trip 2024", 212), ("j2", "Sunday morning", 87), ("j3", "Gym mix", 143)]
    total = sum(n for _, _, n in plist)
    matched_share = 430 / 442
    path = os.environ["FERRY_SHOT_PROGRESS_FILE"]

    def progress() -> float:
        try:
            return min(1.0, max(0.0, float(Path(path).read_text().strip())))
        except (OSError, ValueError):
            return 0.0

    def jobs():
        done = int(progress() * total)
        out, start, running_set = [], 0, False
        for jid, name, n in plist:
            got = max(0, min(n, done - start))
            start += n
            if got >= n:
                status = "completed"
            elif not running_set:
                status, running_set = "in_progress", True      # the first unfinished playlist is moving
            else:
                status = "queued"
            m = round(got * matched_share)
            out.append({"job_id": jid, "playlist_id": jid, "playlist_name": name, "status": status,
                        "processed_tracks": got, "total_tracks": n, "matched_tracks": m,
                        "failed_tracks": got - m, "youtube_playlist_ids": ["x"] if status == "completed" else [],
                        "error_message": None})
        return out

    class StandIn:
        """The few engine calls the screen makes. Everything else is not needed here."""
        def get_active_job_ids(self): return [j[0] for j in plist]
        def get_last_unreadable(self): return []
        def get_migration_status(self): return {"is_paused": False, "throttle": {}}
        def pause_migrations(self): pass
        def resume_migrations(self): pass
        def get_batch_progress(self, ids):
            js = jobs()
            n = lambda k, v: sum(1 for j in js if j["status"] == v)  # noqa: E731
            return {"total_jobs": 3, "completed_jobs": n("x", "completed"), "failed_jobs": 0,
                    "in_progress_jobs": n("x", "in_progress"), "queued_jobs": n("x", "queued"),
                    "paused_auth_jobs": 0, "processed_tracks": sum(j["processed_tracks"] for j in js),
                    "total_tracks": total, "matched_tracks": sum(j["matched_tracks"] for j in js),
                    "failed_tracks": sum(j["failed_tracks"] for j in js), "playlists_created": 0,
                    "all_done": False, "auth_required": False, "throttle": {}, "offline": False, "jobs": js}

    MigrationProgressScreen.POLL_INTERVAL_SECONDS = 0.25
    st.update({"spotify_client": object(), "youtube_client": object(), "cache_manager": object(),
               "resume_job_ids": [j[0] for j in plist], "migration_manager": StandIn(),
               "selected_playlists": [{"name": n, "tracks_count": c} for _, n, c in plist]})
    screen = MigrationProgressScreen(page, st)
    screen.resumed = False          # the stand-in reuses the resume path only to skip the real engine

    def estimate() -> str:
        # The screen's own wording, at a believable pace of about one song a second.
        if screen.processed_tracks < 25:
            return "Working out how long this will take…"
        return screen.format_eta(max(0, total - screen.processed_tracks) / 1.1)
    screen.calculate_estimated_time = estimate
    screen.show(show_back=False, progress_text="Step 3 of 5")

    def feed():
        """The 'right now' line comes from the engine's per-song callback."""
        i = 0
        while True:
            time.sleep(0.2)
            done = int(progress() * total)
            left, cur = done, plist[0]
            for entry in plist:
                cur = entry
                if left < entry[2]:
                    break
                left -= entry[2]
            if done:
                screen.on_progress_update(cur[1], min(left, cur[2]), cur[2],
                                          SAMPLE_SONGS[(done + i) % len(SAMPLE_SONGS)])
            i += 1
    threading.Thread(target=feed, daemon=True).start()


def serve(state: str, port: int) -> None:
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)
    os.environ["FERRY_NO_HUB"] = "1"
    os.environ["PLAYLIST_MIGRATOR_NO_HUB"] = "1"
    import flet as ft
    from config import app_config
    from src.utils import user_config

    user_config.set(user_config.APPEARANCE_KEY, os.environ.get("FERRY_SHOT_THEME", "light"))
    try:
        user_config.set_notifications_enabled(False)
    except Exception:  # noqa: BLE001
        pass

    import main as app_main
    from src.ui.screens import welcome_screen as ws_mod

    grabbed = {}
    real_show = ws_mod.WelcomeScreen.show

    def show(self, *a, **k):
        grabbed["welcome"] = self
        return real_show(self, *a, **k)
    ws_mod.WelcomeScreen.show = show
    ws_mod.WelcomeScreen.restore_session = lambda self, *a, **k: None
    ws_mod.WelcomeScreen._open_url = lambda self, *a, **k: None

    def target(page: ft.Page):
        app_main.main(page)
        w = grabbed.get("welcome")
        st = w.app_state if w else {}

        def connected():
            w._update_card_state(True, True, "Alex")
            w._update_card_state(False, True, "Alex")

        if state in ("connect",):
            pass
        elif state == "spotify-connected":
            w._update_card_state(True, True, "Alex")
        elif state == "moving":
            _serve_moving(page, st)
        elif state.startswith("wizard-"):
            step = state.split("-")[1].upper()
            w._open_wizard("A0")
            if step in ("A1", "A2", "A3"):
                w._wizard_go("A1")
            if step in ("A2", "A3"):
                w._wizard_go("A2")
                w.client_id_field.value = SAMPLE_CLIENT_ID
                w._validate_client_id_field()
                w._safe_update()
            if step == "A3":
                w._wizard_go("A3")
        elif state == "youtube-guide":
            from src.ui import extension_install as ei
            ei.open_extension_folder = lambda *a, **k: True
            ei.open_install_guide(page, "chrome")
        elif state == "both-connected":
            connected()
        elif state == "choose":
            from src.ui.screens.playlist_selection_screen import PlaylistSelectionScreen

            class SampleFetcher:
                def get_user_playlists(self, **kw):
                    return [{"id": i, "name": n, "tracks_count": c, "public": p,
                             "collaborative": False, "image_url": None}
                            for i, n, c, p in SAMPLE_PLAYLISTS]
            st["spotify_client"] = object()
            st["spotify_name"] = "Alex"
            screen = PlaylistSelectionScreen(page, st)
            screen.fetcher = SampleFetcher()
            screen._youtube_library_ids = lambda: None
            screen.show(show_back=True, progress_text="Step 2 of 5")
        elif state in ("results", "not-found"):
            from src.ui.screens.results_screen import ResultsScreen
            st["migration_results"] = {
                "total_playlists": 3, "total_tracks": 442, "matched_count": 430,
                "failed_count": 12, "duration": 16 * 60 + 40, "playlists_created": 3,
                "failed_playlists": 0, "sessions": 1}
            fails = iter(SAMPLE_MISSING)
            st["playlist_results"] = [
                {"name": n, "playlist_id": i, "total_tracks": c, "matched_tracks": c - f,
                 "failed_count": f, "status": "completed",
                 "failed_tracks": [dict(zip(("name", "artist"), next(fails)),
                                        failure_reason="not_found") for _ in range(f)]}
                for (i, n, c, _), f in zip(SAMPLE_PLAYLISTS[1:4], (5, 3, 4))]
            ResultsScreen(page, st).show(show_back=False, progress_text="Step 4 of 5")
        elif state in ("settings", "delete-confirm"):
            from src.ui.screens.settings_screen import SettingsScreen
            s = SettingsScreen(page, {"token_manager": None, "capture_hub": None,
                                      "cache_manager": None})
            s.show()
            if state == "delete-confirm":
                s._delete_step_one()
        else:
            raise SystemExit(f"unknown state {state}")
        page.update()

    ft.app(target=target, view=ft.AppView.WEB_BROWSER, port=port,
           assets_dir=app_config.assets_dir())


# ----------------------------------------------------------------------------
# Driver
# ----------------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def shoot(shot: dict, out_dir: Path, theme: str, keep_log: Path) -> bool:
    from PIL import Image
    from playwright.sync_api import sync_playwright
    sys.path.insert(0, str(HERE))
    from annotate import Mark, Style, annotate

    sys.path.insert(0, str(REPO))
    from config import app_config
    w, h = app_config.WINDOW_WIDTH, app_config.WINDOW_HEIGHT

    port = free_port()
    home = Path(tempfile.mkdtemp(prefix="ferry-shot-home-"))
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), BROWSER="/bin/true",
               FERRY_SHOT_THEME=theme, PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    if shot["state"] == "moving":
        progress_file = home / "progress.txt"
        progress_file.write_text(str(shot.get("progress", 0.42)))
        env["FERRY_SHOT_PROGRESS_FILE"] = str(progress_file)
    log = open(keep_log, "w")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve",
                             shot["state"], str(port)], env=env, stdout=log, stderr=log)
    ok = False
    try:
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", port), 0.5).close()
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=SCALE,
                            color_scheme=theme)
            pg.goto(f"http://127.0.0.1:{port}")
            time.sleep(shot.get("wait", 9))
            if shot["state"] == "moving":
                time.sleep(2.5)        # a few polls, so the numbers and the "right now" line are filled in
            marks = []
            if shot.get("mark") or shot.get("click"):
                # Turn on Flutter's accessibility tree so buttons become findable.
                pg.evaluate("() => { const el = document.querySelector('flt-semantics-placeholder');"
                            " if (el) el.click(); }")
                time.sleep(1.5)
            if shot.get("click"):
                pg.get_by_role("button", name=shot["click"]).first.click(timeout=5000)
                time.sleep(1.5)
                pg.mouse.move(2, 2)
                time.sleep(0.5)
            if shot.get("mark"):
                loc = pg.get_by_role("button", name=shot["mark"]).first
                try:
                    bb = loc.bounding_box(timeout=5000)
                    if bb:
                        marks.append(Mark(box=[v * SCALE for v in (bb["x"], bb["y"],
                                                                   bb["width"], bb["height"])],
                                          pad=6))
                except Exception as e:  # noqa: BLE001
                    print(f"  could not find button {shot['mark']!r}: {e}", flush=True)
            raw = out_dir / f".{shot['file']}.raw.png"
            pg.screenshot(path=str(raw))
            b.close()
        img = Image.open(raw)
        img = annotate(img, marks, Style(scale=SCALE))
        suffix = "" if theme == "light" else "-dark"
        img.save(out_dir / f"{shot['file']}{suffix}.png", optimize=True)
        raw.unlink()
        ok = True
        print("saved", f"{shot['file']}{suffix}.png", img.size, flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(home, ignore_errors=True)
    return ok


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "--serve":
        serve(argv[1], int(argv[2]))
        return
    import yaml
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="*", help="only these shots (file names from shots.yaml)")
    ap.add_argument("--theme", default="light", choices=["light", "dark"])
    ap.add_argument("--log-dir", default=tempfile.gettempdir())
    a = ap.parse_args(argv)
    cfg = yaml.safe_load((HERE / "shots.yaml").read_text())
    out_dir = REPO / cfg["defaults"]["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    failed = []
    for shot in cfg["app_shots"]:
        if shot.get("manual"):
            continue
        if a.files and shot["file"] not in a.files:
            continue
        print("shot", shot["file"], f"({shot['state']})", flush=True)
        try:
            if not shoot(shot, out_dir, a.theme, Path(a.log_dir) / f"{shot['file']}.log"):
                failed.append(shot["file"])
        except Exception as e:  # noqa: BLE001
            print("  failed:", e, flush=True)
            failed.append(shot["file"])
    if failed:
        print("failed:", ", ".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    main()
