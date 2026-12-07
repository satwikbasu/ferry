"""The Firefox add-on file: what goes into it, and the signing request's shape."""
import json
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packaging" / "firefox"))
import sign_xpi  # noqa: E402


def test_the_add_on_has_the_firefox_manifest_and_every_file_the_popup_needs(tmp_path):
    out = tmp_path / "a.xpi"
    manifest = sign_xpi.build(out, "0.9.9")
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        packed = json.loads(z.read("manifest.json"))
    assert {"manifest.json", "background.js", "popup.html", "popup.js", "popup.css"} <= names
    assert any(n.startswith("icons/") for n in names) and any(n.startswith("fonts/") for n in names)
    assert "manifest.firefox.json" not in names and "key" not in packed        # the Chrome key must not leak in
    assert packed["version"] == manifest["version"] == "0.9.9"
    assert packed["browser_specific_settings"]["gecko"]["id"] == "connector@ferry.satwikbasu"


def test_popup_references_exist_in_the_add_on(tmp_path):
    out = tmp_path / "a.xpi"
    sign_xpi.build(out)
    html = (REPO / "extension" / "popup.html").read_text(encoding="utf-8")
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
    for ref in ("popup.css", "popup.js"):
        assert ref in html and ref in names


def test_firefox_manifest_matches_the_chrome_one_and_declares_no_data_collection():
    chrome = json.loads((REPO / "extension" / "manifest.json").read_text(encoding="utf-8"))
    ff = json.loads((REPO / "extension" / "manifest.firefox.json").read_text(encoding="utf-8"))
    for key in ("name", "version", "permissions", "host_permissions", "icons"):
        assert ff[key] == chrome[key]
    gecko = ff["browser_specific_settings"]["gecko"]
    assert gecko["data_collection_permissions"] == {"required": ["none"]}      # Mozilla requires the declaration


def test_popup_never_assigns_markup():
    assert "innerHTML" not in (REPO / "extension" / "popup.js").read_text(encoding="utf-8")


def test_jwt_is_a_signed_three_part_token():
    token = sign_xpi.jwt("user:1:2", "s" * 64)
    head, body, sig = token.split(".")
    assert head and body and sig
    import base64
    pad = lambda x: x + "=" * (-len(x) % 4)                                   # noqa: E731
    assert json.loads(base64.urlsafe_b64decode(pad(body)))["iss"] == "user:1:2"
