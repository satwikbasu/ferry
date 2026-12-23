"""The Firefox add-on file: what goes into it, and the signing request's shape."""
import io
import json
import sys
import urllib.error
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


def test_an_already_signed_version_is_downloaded_without_uploading(tmp_path, monkeypatch):
    """Mozilla blocks some build-machine addresses from submitting, so never submit what it already has."""
    calls = []

    def fake_request(method, url, *args, **kwargs):
        calls.append(method)
        if url.endswith("/signed.xpi"):
            return io.BytesIO(b"signed-bytes")
        return io.BytesIO(json.dumps({"files": [{"signed": True, "download_url": "https://example/signed.xpi"}]}).encode())

    monkeypatch.setattr(sign_xpi, "_request", fake_request)
    monkeypatch.setattr(sign_xpi.time, "sleep", lambda s: None)
    unsigned = tmp_path / "a.unsigned.xpi"
    unsigned.write_bytes(b"zip")
    out = sign_xpi.sign(unsigned, "connector@ferry.satwikbasu", "0.9.2", "i", "s", tmp_path / "a.xpi")
    assert out.read_bytes() == b"signed-bytes"
    assert "PUT" not in calls


def test_a_new_version_is_uploaded(tmp_path, monkeypatch):
    calls = []

    def fake_request(method, url, *args, **kwargs):
        calls.append(method)
        if url.endswith("/signed.xpi"):
            return io.BytesIO(b"signed-bytes")
        if "PUT" not in calls:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))
        return io.BytesIO(json.dumps({"files": [{"signed": True, "download_url": "https://example/signed.xpi"}]}).encode())

    monkeypatch.setattr(sign_xpi, "_request", fake_request)
    monkeypatch.setattr(sign_xpi.time, "sleep", lambda s: None)
    unsigned = tmp_path / "b.unsigned.xpi"
    unsigned.write_bytes(b"zip")
    sign_xpi.sign(unsigned, "connector@ferry.satwikbasu", "9.9.9", "i", "s", tmp_path / "b.xpi")
    assert calls.count("PUT") == 1
