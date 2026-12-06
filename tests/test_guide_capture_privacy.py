"""Tests for the guide capture privacy helpers (pure logic; no Windows needed)."""

import importlib.util
from pathlib import Path

from PIL import Image, ImageDraw

_spec = importlib.util.spec_from_file_location(
    "guide_privacy", Path(__file__).resolve().parents[1] / "docs" / "guide-capture" / "windows" / "privacy.py")
privacy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(privacy)


def _word(text):
    return {"Text": text, "X": 0, "Y": 0, "W": 10, "H": 10, "Line": text}


def test_flags_user_name_display_name_and_email():
    terms = ["jsmith", "Jane Smith", "PC-01"]
    hits = privacy.flagged([_word("jsmith"), _word("Jane"), _word("Smith"), _word("a@b.com"), _word("Ferry")], terms)
    assert [h["Text"] for h in hits] == ["jsmith", "Jane", "Smith", "a@b.com"]


def test_generic_names_are_allowed():
    assert privacy.flagged([_word("Alex")], ["Alex"]) == []


def test_path_segment_is_found_inside_a_word():
    assert privacy.flagged([_word(r"C:\Users\jsmith\Downloads")], ["jsmith"])


def test_blur_destroys_detail_and_keeps_size():
    img = Image.new("RGB", (200, 100), "white")
    d = ImageDraw.Draw(img)
    for i in range(0, 200, 4):
        d.line((i, 0, i, 99), fill="black")
    out = privacy.blur(img.copy(), [(20, 20, 100, 40)])
    assert out.size == img.size
    inside = out.crop((50, 30, 90, 50)).getextrema()
    assert max(hi - lo for lo, hi in inside) < 120          # stripes smeared to grey
    assert out.getpixel((190, 90)) == img.getpixel((190, 90))   # outside untouched


def test_crop():
    assert privacy.crop(Image.new("RGB", (50, 50)), 5, 5, 20, 10).size == (20, 10)
