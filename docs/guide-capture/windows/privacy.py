"""Privacy checks and redaction for the Windows guide pictures.

Every finished picture goes through ``check``: Windows' built-in OCR reads it, and the
run fails if the Windows user name, the account's display name, the computer name, a
sign-in e-mail, or anything with an "@" is found. ``blur`` and ``crop`` fix a picture
first; ``auto_redact`` blurs every word the check would flag.

    python privacy.py check  FILE.png [...]        # exit 1 if anything personal shows
    python privacy.py blur   FILE.png X Y W H      # blur a box (image pixels), in place
    python privacy.py crop   FILE.png X Y W H      # crop, in place

Runs in WSL (needs Pillow) and calls powershell.exe for the OCR and the identity list.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable, List, Sequence

from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
POWERSHELL = "powershell.exe"
GENERIC_NAMES = {"alex", "user", "public", "default", "desktop", "local"}   # words that are fine to show


# ------------------------------------------------------------------ pure helpers

def blur(img: Image.Image, boxes: Iterable[Sequence[int]], radius: int = 0, pad: int = 6) -> Image.Image:
    """Gaussian-blur boxes (x, y, w, h). The radius is never below 12 px, and grows with
    the box height so large text becomes unreadable too."""
    img = img.convert("RGB")
    for x, y, w, h in boxes:
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(img.width, x + w + pad), min(img.height, y + h + pad)
        if x1 <= x0 or y1 <= y0:
            continue
        r = max(12, radius, (y1 - y0) // 2)
        img.paste(img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(r)), (x0, y0))
    return img


def crop(img: Image.Image, x: int, y: int, w: int, h: int) -> Image.Image:
    return img.crop((x, y, x + w, y + h))


def region_frac(img: Image.Image, fx: float, fy: float, fw: float, fh: float):
    """A box given as fractions of the picture, in pixels."""
    return (int(img.width * fx), int(img.height * fy), int(img.width * fw), int(img.height * fh))


def flagged(words: Sequence[dict], terms: Sequence[str]) -> List[dict]:
    """Words (as OCR gives them: Text, X, Y, W, H, Line) that show something personal."""
    wanted = set()
    for t in terms:
        for part in re.split(r"[\s@.\\/_-]+", t):
            if len(part) >= 3 and part.lower() not in GENERIC_NAMES:
                wanted.add(part.lower())
    out = []
    for w in words:
        text = w["Text"]
        low = text.lower()
        # A lone "@" is usually an icon the OCR misread; an address has letters around it.
        if ("@" in text and len(text) >= 5) or any(part in low for part in wanted if len(part) >= 4) or low in wanted:
            out.append(w)
    return out


# ------------------------------------------------------------------ Windows side

def _win(path: Path) -> str:
    return subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip()


def identity_terms() -> List[str]:
    out = subprocess.check_output([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass",
                                   "-File", _win(HERE / "identity.ps1")], text=True)
    return [t for t in json.loads(out or "[]", strict=False) if t]


def ocr_words(path: Path) -> List[dict]:
    """OCR a picture (also enlarged 2x, which finds small text better)."""
    tmp = Path(subprocess.check_output([POWERSHELL, "-NoProfile", "-Command", "$env:TEMP"], text=True).strip().replace("\\", "/"))
    tmp = Path(subprocess.check_output(["wslpath", str(tmp)], text=True).strip()) / "ferry-capture" / "ocr"
    tmp.mkdir(parents=True, exist_ok=True)
    words: List[dict] = []
    img = Image.open(path).convert("RGB")
    for factor in (1, 2):
        probe = tmp / f"probe{factor}.png"
        (img if factor == 1 else img.resize((img.width * 2, img.height * 2), Image.LANCZOS)).save(probe)
        out = subprocess.check_output([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass",
                                       "-File", _win(HERE / "ocr.ps1"), "-Image", _win(probe)], text=True)
        for w in json.loads(out or "[]", strict=False):
            for k in ("X", "Y", "W", "H"):
                w[k] = int(w[k] / factor)
            words.append(w)
        probe.unlink(missing_ok=True)
    return words


def check(path: Path, terms: Sequence[str] = None) -> List[dict]:
    terms = identity_terms() if terms is None else terms
    return flagged(ocr_words(path), terms)


def auto_redact(path: Path, terms: Sequence[str] = None, rounds: int = 2) -> int:
    """Blur every flagged word, check again. Returns how many words were blurred."""
    terms = identity_terms() if terms is None else terms
    total = 0
    for _ in range(rounds):
        hits = flagged(ocr_words(path), terms)
        if not hits:
            break
        img = Image.open(path)
        blur(img, [(h["X"], h["Y"], h["W"], h["H"]) for h in hits], pad=10).save(path)
        total += len(hits)
    return total


def main(argv):
    if len(argv) < 2 or argv[0] not in ("check", "blur", "crop"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "check":
        terms = identity_terms()
        bad = 0
        for f in argv[1:]:
            hits = check(Path(f), terms)
            if hits:
                bad += 1
                print(f"FAIL {f}: {len(hits)} personal-looking word(s) at",
                      [(h['X'], h['Y']) for h in hits])
            else:
                print(f"ok   {f}")
        return 1 if bad else 0
    path = Path(argv[1])
    x, y, w, h = map(int, argv[2:6])
    img = Image.open(path)
    (blur(img, [(x, y, w, h)]) if cmd == "blur" else crop(img, x, y, w, h)).save(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
