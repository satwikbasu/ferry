"""Render the home page video: the scene in hero.html is stepped frame by frame, so every frame
is exact, then encoded to small WebM and MP4 files plus a poster picture.

    python docs/guide-capture/hero/capture_frames.py     # once: pictures of the real app
    python docs/guide-capture/hero/render.py             # makes docs/site/assets/guide/hero.*
    python docs/guide-capture/hero/render.py --preview   # a quick low-rate render to look at
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUIDE = HERE.parents[1] / "site" / "assets" / "guide"
DURATION = 24.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--preview", action="store_true", help="10 fps, no encoding to the site")
    ap.add_argument("--name", default="hero")
    a = ap.parse_args()
    fps = 10 if a.preview else a.fps

    import imageio_ffmpeg
    from playwright.sync_api import sync_playwright
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = Path(tempfile.mkdtemp(prefix="ferry-hero-render-"))
    total = int(DURATION * fps)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1100, "height": 760}, device_scale_factor=1)
            pg.goto((HERE / "hero.html").as_uri())
            pg.evaluate("() => window.ready")
            for i in range(total):
                pg.evaluate("t => window.render(t)", i / fps)
                pg.screenshot(path=str(tmp / f"f{i:04d}.jpg"), type="jpeg", quality=92)
                if i % 60 == 0:
                    print(f"  frame {i}/{total}", flush=True)
            b.close()
        if a.preview:
            out = Path(tempfile.gettempdir()) / f"{a.name}-preview.mp4"
            subprocess.check_call([ff, "-loglevel", "error", "-y", "-framerate", str(fps), "-i", str(tmp / "f%04d.jpg"),
                                   "-c:v", "libx264", "-crf", "24", "-pix_fmt", "yuv420p", str(out)])
            print("preview:", out)
            shutil.copy(tmp / f"f{int(8.6 * fps):04d}.jpg", Path(tempfile.gettempdir()) / f"{a.name}-sample.jpg")
            return 0
        GUIDE.mkdir(parents=True, exist_ok=True)
        src = ["-framerate", str(fps), "-i", str(tmp / "f%04d.jpg")]
        base = [ff, "-loglevel", "error", "-y"] + src + ["-an", "-r", str(fps)]
        subprocess.check_call(base + ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "41", "-row-mt", "1",
                                      "-deadline", "good", "-cpu-used", "2", "-pix_fmt", "yuv420p",
                                      str(GUIDE / f"{a.name}.webm")])
        subprocess.check_call(base + ["-c:v", "libx264", "-preset", "veryslow", "-crf", "27", "-pix_fmt", "yuv420p",
                                      "-movflags", "+faststart", str(GUIDE / f"{a.name}.mp4")])
        shutil.copy(tmp / "f0000.jpg", GUIDE / f"{a.name}.poster.jpg")
        for ext in ("webm", "mp4", "poster.jpg"):
            f = GUIDE / f"{a.name}.{ext}"
            print(f"ok   {f.name}  {f.stat().st_size / 1024:.0f} KB")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
