"""Turn the raw Linux capture (from capture.sh) into the guide's picture and clip.

    docker run --rm --hostname ubuntu --shm-size=512m -v "$OUT:/out" ferry-linux-capture
    python docs/guide-capture/linux/finish.py "$OUT"

Writes docs/site/assets/guide/linux-01-terminal.png and linux-install.webm / .mp4 / .poster.jpg.
The clip keeps the typing at normal speed and speeds the download up to a few seconds.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from annotate import Mark, Style, annotate  # noqa: E402

GUIDE = HERE.parents[1] / "site" / "assets" / "guide"
CROP = (86, 56, 1024, 656)             # x, y, width, height: the terminal window and a little around it
COMMAND_BOX = (152, 28, 620, 24)       # the typed command, in the cropped picture
DOWNLOAD_SECONDS = 5.0                # however long the download took, it plays for about this long


def main(out: Path) -> None:
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    x, y, w, h = CROP

    img = Image.open(out / "end.png").convert("RGB").crop((x, y, x + w, y + h))
    img = annotate(img, [Mark(box=COMMAND_BOX, pad=6)], Style(scale=1.25))
    img.save(GUIDE / "linux-01-terminal.png", optimize=True)
    print("ok   linux-01-terminal.png", img.size)

    t = {}
    for line in (out / "timing.txt").read_text().splitlines():
        if line[:2] in ("T0", "T1", "T2"):
            k, v = line.split()
            t[k] = float(v)
    lead = 1.5                                    # the recording began this long before the typing
    a_end = lead + (t["T1"] - t["T0"]) + 1.5      # typing and the first lines, at normal speed
    b_end = lead + (t["T2"] - t["T0"])            # the download, faster
    speed = max(1.0, (b_end - a_end) / DOWNLOAD_SECONDS)
    vf = (f"crop={w}:{h}:{x}:{y},split=3[a][b][c];"
          f"[a]trim=0:{a_end:.2f},setpts=PTS-STARTPTS[a1];"
          f"[b]trim={a_end:.2f}:{b_end:.2f},setpts=(PTS-STARTPTS)/{speed:.3f}[b1];"
          f"[c]trim={b_end:.2f},setpts=PTS-STARTPTS[c1];"
          f"[a1][b1][c1]concat=n=3:v=1:a=0,tpad=stop_mode=clone:stop_duration=1.5,format=yuv420p[v]")
    base = [ff, "-loglevel", "error", "-y", "-i", str(out / "raw.mp4"), "-filter_complex", vf, "-map", "[v]", "-an", "-r", "30"]
    dst = GUIDE / "linux-install"
    subprocess.check_call(base + ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "40", "-row-mt", "1",
                                  "-deadline", "good", "-cpu-used", "2", f"{dst}.webm"])
    subprocess.check_call(base + ["-c:v", "libx264", "-preset", "veryslow", "-crf", "28", "-movflags", "+faststart",
                                  f"{dst}.mp4"])
    subprocess.check_call([ff, "-loglevel", "error", "-y", "-sseof", "-0.6", "-i", f"{dst}.mp4", "-frames:v", "1",
                           "-update", "1", "-q:v", "4", f"{dst}.poster.jpg"])
    for ext in ("webm", "mp4", "poster.jpg"):
        p = Path(f"{dst}.{ext}")
        print(f"ok   {p.name}  {p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
