"""Finish the 'create the Spotify app' clip: blur the Client ID on the frames that show the new
app's page, check by text recognition that no ID is left, and encode the small clip.

    python docs/guide-capture/spotify/finish_clip.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
WIN = HERE.parent / "windows"
sys.path.insert(0, str(WIN))
import finish  # noqa: E402
import privacy  # noqa: E402

BOX = (40, 388, 400, 52)          # where the Client ID sits on the app page (frame pixels at 1280 wide)
PAGE_TINT = (236, 231, 254)        # the app page's input rows are lavender; the create form's are white


def on_app_page(img: Image.Image) -> bool:
    r, g, b = img.convert("RGB").getpixel((60, 396))
    return all(abs(a - e) < 12 for a, e in zip((r, g, b), PAGE_TINT))


def main() -> int:
    raw = finish.default_raw().parent / "clips" / "spotify-create-app"
    frames = sorted(raw.glob("f*.jpg"))
    first = next((i for i, f in enumerate(frames) if on_app_page(Image.open(f))), None)
    if first is None:
        raise SystemExit("no frame shows the app page: nothing to blur, check the recording")
    x, y, w, h = BOX
    for f in frames[first:]:
        img = Image.open(f).convert("RGB")
        img.paste(img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(10)), (x, y))
        img.save(f, quality=90)
    print(f"blurred the Client ID on {len(frames) - first} frame(s), from frame {first + 1}")

    # a text-recognition check on the last frame and one a second in
    for f in (frames[-1], frames[min(len(frames) - 1, first + 12)]):
        words = privacy.ocr_words(f)
        hits = [w["Text"] for w in words if re.fullmatch(r"[0-9a-fA-F]{16,}", w["Text"])]
        if hits:
            raise SystemExit(f"a Client ID is still readable in {f.name}: {hits}")
    print("no Client ID readable in the checked frames")
    finish.encode_clip(raw, "spotify-create-app", speed=1.5, width=900)
    return 0


if __name__ == "__main__":
    sys.exit(main())
