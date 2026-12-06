"""Turn the raw Windows captures into the guide's finished pictures and clips.

The shot scripts leave, in the raw folder (default %TEMP%\\ferry-capture\\raw), a PNG and
a small JSON file per shot saying where to draw rings and what to hide:

    rings       [[x, y, w, h, number or 0], ...]   boxes in picture pixels
    blur        [[x, y, w, h], ...]                boxes to blur
    scale       device scale of the picture, for the rings (default: this PC's)
    cover       [[x, y, w, h], ...]                boxes filled with the background colour
    allow       ["word", ...]                      public text the OCR check may leave readable
    footer_px   N                                  cut N pixels off the bottom
    crop        [x, y, w, h]                       keep only this box (applied first)

For every shot this script crops, blurs, redacts anything the Windows OCR reads as the
user's name or an e-mail address, draws the rings and saves into docs/site/assets/guide/.
It stops with an error if anything personal is still readable afterwards.

    python finish.py                      # every shot in the raw folder
    python finish.py win-04-installer-welcome
    python finish.py --clips              # also encode clip frame folders
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import privacy  # noqa: E402
from annotate import Mark, Style, annotate  # noqa: E402

GUIDE = HERE.parents[1] / "site" / "assets" / "guide"


def _wsl(path_win: str) -> Path:
    return Path(subprocess.check_output(["wslpath", path_win], text=True).strip())


def default_raw() -> Path:
    temp = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", "$env:TEMP"], text=True).strip()
    return _wsl(temp) / "ferry-capture" / "raw"


def display_scale() -> float:
    out = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command",
         "Add-Type -AssemblyName System.Drawing; $g=[System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero); $g.DpiX/96"],
        text=True).strip().replace(",", ".")
    try:
        return float(out)
    except ValueError:
        return 1.25


def finish_one(png: Path, scale: float, terms) -> Path:
    """Terms listed in the shot's ``allow`` are public text that may stay (the licence's author line)."""
    meta_path = png.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig")) if meta_path.exists() else {}
    allow = {t.lower() for t in meta.get("allow", [])}
    terms = [t for t in terms if t.lower() not in allow]
    img = Image.open(png).convert("RGB")
    dx = dy = 0
    if meta.get("crop"):
        x, y, w, h = (int(round(v)) for v in meta["crop"])
        img = privacy.crop(img, x, y, w, h)
        dx, dy = x, y
    if meta.get("footer_px"):
        img = img.crop((0, 0, img.width, img.height - int(meta["footer_px"])))
    for x, y, w, h in meta.get("cover", []):
        # A plain box in the colour of the empty background next to it (for lists that show other people's names).
        x, y = x - dx, y - dy
        fill = img.getpixel((min(img.width - 1, x + 10), min(img.height - 1, y + h - 10)))
        img.paste(fill, (max(0, x), max(0, y), min(img.width, x + w), min(img.height, y + h)))
    blurs = [(int(x - dx), int(y - dy), int(w), int(h)) for x, y, w, h in meta.get("blur", [])]
    if blurs:
        img = privacy.blur(img, blurs)
    out = GUIDE / png.name
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)

    # Words that show a name or an e-mail address are blurred, then everything is read again.
    n = privacy.auto_redact(out, terms)
    left = privacy.check(out, terms)
    if left:
        raise SystemExit(f"{out.name}: personal-looking text still readable at "
                         f"{[(h['X'], h['Y'], h['Text']) for h in left]}; add a blur box to its JSON")
    img = Image.open(out).convert("RGB")
    rings = meta.get("rings") or []
    marks = [Mark(box=(r[0] - dx, r[1] - dy, r[2], r[3]), number=(r[4] or None) if len(r) > 4 else None) for r in rings]
    if marks:
        img = annotate(img, marks, Style(scale=meta.get("scale", scale)))
    img.save(out, optimize=True)
    print(f"ok   {out.name}  {img.width}x{img.height}  redacted_words={n}  rings={len(marks)}")
    return out


def encode_clip(frames: Path, name: str, speed: float = 1.0, width: int = 1280) -> None:
    """Frames (f00001.jpg ...) to NAME.webm, NAME.mp4 and NAME.poster.jpg."""
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    fps = float((frames / "frames.txt").read_text().strip() or 12)
    src = ["-framerate", str(fps), "-i", str(frames / "f%05d.jpg")]
    vf = f"setpts=PTS/{speed},tpad=stop_mode=clone:stop_duration=1.2,scale={width}:-2:flags=lanczos,format=yuv420p"
    out = GUIDE / name
    base = [ff, "-loglevel", "error", "-y"] + src + ["-an", "-vf", vf, "-r", "30"]
    subprocess.check_call(base + ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "42", "-row-mt", "1",
                                  "-deadline", "good", "-cpu-used", "2", f"{out}.webm"])
    subprocess.check_call(base + ["-c:v", "libx264", "-preset", "veryslow", "-crf", "30", "-tune", "stillimage",
                                  "-movflags", "+faststart", f"{out}.mp4"])
    subprocess.check_call([ff, "-loglevel", "error", "-y", "-sseof", "-0.6", "-i", f"{out}.mp4",
                           "-frames:v", "1", "-update", "1", "-q:v", "4", f"{out}.poster.jpg"])
    for ext in ("webm", "mp4", "poster.jpg"):
        p = Path(f"{out}.{ext}")
        print(f"ok   {p.name}  {p.stat().st_size / 1024:.0f} KB")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--raw", type=Path)
    ap.add_argument("--clips", action="store_true")
    a = ap.parse_args()
    raw = a.raw or default_raw()
    scale = display_scale()
    terms = privacy.identity_terms()
    shots = sorted(raw.glob("*.png"))
    if a.names:
        shots = [s for s in shots if s.stem in a.names]
    for png in shots:
        finish_one(png, scale, terms)
    if a.clips:
        clips = raw.parent / "clips"
        for d in sorted(p for p in clips.glob("*") if (p / "frames.txt").exists()):
            if not a.names or d.name in a.names:
                encode_clip(d, d.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
