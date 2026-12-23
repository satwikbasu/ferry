"""Build the Firefox add-on file and have Mozilla sign it (self-distribution, "unlisted").

Regular Firefox only installs add-ons Mozilla has signed. Signing is free and automatic for add-ons you
distribute yourself, and uses only Python's standard library, so no extra tools are downloaded.

    AMO_JWT_ISSUER=user:...  AMO_JWT_SECRET=...  python packaging/firefox/sign_xpi.py --out dist/ferry-connector.xpi
    python packaging/firefox/sign_xpi.py --build-only --out dist/unsigned.xpi     # no Mozilla account needed

The add-on id comes from extension/manifest.firefox.json. Mozilla refuses a version number it has already signed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension"
API = "https://addons.mozilla.org/api/v4"
SHIPPED = ("background.js", "popup.html", "popup.js", "popup.css")
SHIPPED_DIRS = ("icons", "fonts")


def build(out: Path, version: str | None = None) -> dict:
    """Zip the extension with the Firefox manifest as manifest.json; returns that manifest."""
    manifest = json.loads((EXT / "manifest.firefox.json").read_text(encoding="utf-8"))
    if version:
        manifest["version"] = version
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        for name in SHIPPED:
            z.write(EXT / name, name)
        for d in SHIPPED_DIRS:
            for f in sorted((EXT / d).rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(EXT).as_posix())
    return manifest


def _b64(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def jwt(issuer: str, secret: str) -> str:
    now = int(time.time())
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"iss": issuer, "jti": str(uuid.uuid4()), "iat": now, "exp": now + 240}).encode())
    sig = _b64(hmac.new(secret.encode(), head + b"." + body, hashlib.sha256).digest())
    return (head + b"." + body + b"." + sig).decode()


def _request(method: str, url: str, issuer: str, secret: str, data: bytes | None = None, ctype: str | None = None):
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "JWT " + jwt(issuer, secret)})
    if ctype:
        req.add_header("Content-Type", ctype)
    return urllib.request.urlopen(req, timeout=120)


def _multipart(fields: dict, file_field: str, filename: str, content: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
                  "Content-Type: application/zip\r\n\r\n").encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def sign(xpi: Path, guid: str, version: str, issuer: str, secret: str, out: Path, wait: int = 600) -> Path:
    url = f"{API}/addons/{urllib.parse.quote(guid)}/versions/{urllib.parse.quote(version)}/"
    # Ask before submitting: Mozilla blocks some shared build-machine addresses from uploading, and an
    # unchanged add-on needs no upload at all.
    try:
        _request("GET", url, issuer, secret).read()
        print(f"Version {version} is already on Mozilla; downloading its signed file.", flush=True)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise SystemExit(f"Mozilla refused the version check (HTTP {e.code}): {e.read()[:600].decode(errors='replace')}")
        body, ctype = _multipart({"channel": "unlisted"}, "upload", xpi.name, xpi.read_bytes())
        try:
            _request("PUT", url, issuer, secret, body, ctype).read()
        except urllib.error.HTTPError as put_error:
            detail = put_error.read()[:600].decode(errors="replace")
            if put_error.code != 409 or "already exists" not in detail:
                raise SystemExit(f"Mozilla refused the upload (HTTP {put_error.code}): {detail}")
    deadline = time.time() + wait
    while time.time() < deadline:
        time.sleep(5)
        try:
            with _request("GET", url, issuer, secret) as r:
                info = json.load(r)
        except (urllib.error.URLError, OSError) as e:      # a network blip must not lose a long wait
            print("network problem, trying again:", e, flush=True)
            continue
        files = info.get("files") or []
        if files and files[0].get("signed") and files[0].get("download_url"):
            with _request("GET", files[0]["download_url"], issuer, secret) as r:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(r.read())
            return out
        if info.get("processed") and not info.get("valid"):
            msgs = (info.get("validation_results") or {}).get("messages", [])
            raise SystemExit("Mozilla's checks failed: " + "; ".join(
                f"{m.get('type')}: {m.get('message')}" for m in msgs if m.get("type") == "error"))
        print("waiting for Mozilla ...", "checked" if info.get("processed") else "queued", flush=True)
    raise SystemExit("Mozilla did not finish signing in time; run again to pick it up (the version is already uploaded).")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--version", help="override the version (for test builds such as 0.9.1pre1)")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--wait", type=int, default=1500, help="seconds to wait for Mozilla to approve and sign (default 25 minutes)")
    a = ap.parse_args()
    unsigned = a.out.with_suffix(".unsigned.xpi")
    manifest = build(unsigned, a.version)
    if a.build_only:
        unsigned.replace(a.out)
        print(f"built {a.out} ({manifest['version']})")
        return 0
    issuer, secret = os.environ.get("AMO_JWT_ISSUER", ""), os.environ.get("AMO_JWT_SECRET", "")
    if not issuer or not secret:
        raise SystemExit("set AMO_JWT_ISSUER and AMO_JWT_SECRET")
    guid = manifest["browser_specific_settings"]["gecko"]["id"]
    sign(unsigned, guid, manifest["version"], issuer, secret, a.out, wait=a.wait)
    unsigned.unlink(missing_ok=True)
    print(f"signed {a.out} ({manifest['version']}, {a.out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
