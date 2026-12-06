"""Make the README's animated demo from the home page video.

GitHub strips video tags out of a README, so the README shows a GIF instead (it plays everywhere
and links to the website for the full-quality video).

    python docs/readme/make_demo_gif.py        # needs: pip install imageio-ffmpeg
"""

import subprocess
from pathlib import Path

import imageio_ffmpeg

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "docs" / "site" / "assets" / "guide" / "hero.mp4"
OUT = REPO / "docs" / "readme" / "ferry-demo.gif"
FILTER = ("fps=10,scale=640:-1:flags=lanczos,split[a][b];"
          "[a]palettegen=max_colors=96:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")

subprocess.check_call([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(SRC),
                       "-vf", FILTER, "-loop", "0", str(OUT)])
print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.1f} MB")
