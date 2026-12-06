"""Frames of the real Ferry window for the home page video.

Runs the app in Flet's web mode with made-up data (a throwaway home folder, no accounts, no
network) and takes pictures at device scale 2 of each stage the video shows: both accounts
being connected, playlists being picked with real clicks, a migration moving along, and the
results. The pictures go to hero/frames/ (not committed; run this again to make them).

    python docs/guide-capture/hero/capture_frames.py
"""

from __future__ import annotations

import contextlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import capture_app as ca  # noqa: E402

OUT = HERE / "frames"
W, H, SCALE = 1100, 760, 2
MOVE_STEPS = [round(i * 0.04, 2) for i in range(24)]       # 0 to 92 percent


@contextlib.contextmanager
def running_app(state: str, extra_env: dict = None):
    port = ca.free_port()
    home = Path(tempfile.mkdtemp(prefix="ferry-hero-"))
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), BROWSER="/bin/true",
               FERRY_SHOT_THEME="light", PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    env.update(extra_env or {})
    log = open(home / "app.log", "w")
    proc = subprocess.Popen([sys.executable, str(HERE.parent / "capture_app.py"), "--serve", state, str(port)],
                            env=env, stdout=log, stderr=log)
    try:
        for _ in range(80):
            try:
                socket.create_connection(("127.0.0.1", port), 0.5).close()
                break
            except OSError:
                time.sleep(0.5)
        yield port, home
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def page_for(p, port):
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=SCALE)
    pg.goto(f"http://127.0.0.1:{port}")
    time.sleep(9)
    pg.evaluate("() => { const el = document.querySelector('flt-semantics-placeholder'); if (el) el.click(); }")
    time.sleep(1.5)
    return b, pg


def click_row(pg, label):
    """Click the middle of a playlist row (Flutter draws on a canvas: the rows are found through the
    accessibility tree, which knows each row's box)."""
    box = pg.evaluate("""(label) => {
        const n = Array.from(document.querySelectorAll('flt-semantics'))
            .find(e => (e.getAttribute('aria-label') || '').startsWith(label + '\\n'));
        if (!n) return null;
        const r = n.getBoundingClientRect();
        return [r.x, r.y, r.width, r.height];
    }""", label)
    if not box:
        raise RuntimeError(f"playlist row not found: {label}")
    pg.mouse.click(box[0] + box[2] / 2, box[1] + box[3] / 2)


def shot(pg, name):
    pg.mouse.move(W - 4, H - 4)       # pointer out of the way: no hover colours in the picture
    time.sleep(0.5)
    pg.screenshot(path=str(OUT / f"{name}.png"))
    print("saved", name, flush=True)


def main() -> int:
    from playwright.sync_api import sync_playwright
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    with sync_playwright() as p:
        for state, name in (("connect", "connect"), ("spotify-connected", "spotify"),
                            ("both-connected", "both"), ("results", "done")):
            with running_app(state) as (port, _):
                b, pg = page_for(p, port)
                shot(pg, name)
                b.close()

        # Choose: real clicks on three playlists.
        with running_app("choose") as (port, _):
            b, pg = page_for(p, port)
            shot(pg, "choose0")
            for i, label in enumerate(("Road trip 2024", "Sunday morning", "Gym mix"), 1):
                click_row(pg, label)
                time.sleep(0.8)
                shot(pg, f"choose{i}")
            b.close()

    # Moving: a stand-in migration stepped through 0 to 92 percent. Its progress file has to exist
    # before the app starts, so this one is started on its own.
    port = ca.free_port()
    home = Path(tempfile.mkdtemp(prefix="ferry-hero-"))
    progress = home / "progress.txt"
    progress.write_text("0")
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), BROWSER="/bin/true", FERRY_SHOT_THEME="light",
               FERRY_SHOT_PROGRESS_FILE=str(progress), PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring")
    proc = subprocess.Popen([sys.executable, str(HERE.parent / "capture_app.py"), "--serve", "moving", str(port)],
                            env=env, stdout=open(home / "app.log", "w"), stderr=subprocess.STDOUT)
    try:
        for _ in range(80):
            try:
                socket.create_connection(("127.0.0.1", port), 0.5).close()
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            b, pg = page_for(p, port)
            for i, v in enumerate(MOVE_STEPS):
                progress.write_text(str(v))
                time.sleep(1.3)
                shot(pg, f"move{i:02d}")
            b.close()
    finally:
        proc.terminate()
        shutil.rmtree(home, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
