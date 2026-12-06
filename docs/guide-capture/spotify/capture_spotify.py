"""Pictures and a clip of Spotify's "Create app" page, for the guide.

Runs on the PC that has the browser (Windows Python with `pip install playwright`), and drives a
Chrome that was started with a throwaway profile and `--remote-debugging-port=9222`, where
the person has signed in to Spotify themselves. Nothing here logs in or touches a password.

    python capture_spotify.py --rehearse    # fills the form, never ticks the terms, never saves
    python capture_spotify.py --run         # the real thing: creates the test app, takes the pictures
    python capture_spotify.py --run --keep  # same, and leaves the app in place
    python capture_spotify.py --shot-app    # only the Client ID picture, from the existing app named Ferry

What the real run does on the account: it creates ONE app (named "Ferry"), takes the pictures, and
deletes that same app again (found by its Client ID), unless --keep is given. It never opens or changes
any other app. The cookie banner and the account name in the page header are hidden with style rules
(nothing is clicked or accepted), and the Client ID is blurred.

Pictures go to %TEMP%\\ferry-capture\\raw as PNG plus a small JSON file (rings, crop, blur), and the clip
frames to %TEMP%\\ferry-capture\\clips\\spotify-create-app; docs/guide-capture/windows/finish.py then
finishes them (privacy check included).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

APP_NAME = "Ferry"
APP_DESCRIPTION = "Moves my playlists"
REDIRECT_URI = "http://127.0.0.1:29317/callback"
CREATE_URL = "https://developer.spotify.com/dashboard/create"
DASHBOARD_URL = "https://developer.spotify.com/dashboard"
WIDTH, HEIGHT, DPR = 1280, 1300, 2
FPS = 12

TEMP = Path(os.environ.get("TEMP", "."))
RAW = TEMP / "ferry-capture" / "raw"
CLIP_DIR = TEMP / "ferry-capture" / "clips" / "spotify-create-app"

# Hidden, never clicked: the cookie banner and the signed-in person's name and picture.
HIDE_CSS = """
#onetrust-consent-sdk, #onetrust-banner-sdk, .onetrust-pc-dark-filter { display: none !important; }
button[aria-label="User menu"], [data-testid="user-widget-link"], [data-testid="user-widget-avatar"] { visibility: hidden !important; }
"""

# A pointer and click rings drawn in the page, so a recording shows where the clicks are.
CURSOR_JS = """
(() => {
  if (window.__ferryCursor) return; window.__ferryCursor = true;
  const make = () => {
    const c = document.createElement('div');
    c.id = '__cur';
    c.style.cssText = 'position:fixed;left:0;top:0;width:26px;height:32px;z-index:2147483647;pointer-events:none;' +
      'transform:translate(-100px,-100px);filter:drop-shadow(0 2px 3px rgba(0,0,0,.35));';
    c.innerHTML = '<svg viewBox="0 0 13 20" width="26" height="40"><path d="M.8.8v15.2l3.6-3.4 2.6 6 2.3-1-2.6-5.9H12z" fill="#fff" stroke="#1E1B18" stroke-width="1.1" stroke-linejoin="round"/></svg>';
    document.documentElement.appendChild(c);
    addEventListener('mousemove', e => { c.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; }, true);
    addEventListener('mousedown', e => {
      const r = document.createElement('div');
      r.style.cssText = `position:fixed;left:${e.clientX - 12}px;top:${e.clientY - 12}px;width:24px;height:24px;border-radius:50%;` +
        'border:3px solid #FF6B4A;z-index:2147483646;pointer-events:none;opacity:.9;transition:transform .5s ease-out,opacity .5s ease-out;';
      document.documentElement.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = 'scale(3.2)'; r.style.opacity = '0'; });
      setTimeout(() => r.remove(), 600);
    }, true);
  };
  if (document.documentElement) make(); else addEventListener('DOMContentLoaded', make);
})();
"""


class Recorder:
    """Page screencast over the debugging protocol, resampled to a steady frame rate afterwards."""

    def __init__(self, ctx, page):
        self.cdp = ctx.new_cdp_session(page)
        self.frames = []
        self.cdp.on("Page.screencastFrame", self._on_frame)

    def _on_frame(self, params):
        self.frames.append((params["metadata"]["timestamp"], base64.b64decode(params["data"])))
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:  # noqa: BLE001
            pass

    def start(self):
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "maxWidth": 1280,
                                               "maxHeight": 1300, "everyNthFrame": 1})

    def stop(self, out_dir: Path):
        try:
            self.cdp.send("Page.stopScreencast")
        except Exception:  # noqa: BLE001
            pass
        if not self.frames:
            raise RuntimeError("no frames were recorded")
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("f*.jpg"):
            old.unlink()
        t0, t1 = self.frames[0][0], self.frames[-1][0] + 1.2      # hold the last picture a moment
        n, i = int((t1 - t0) * FPS), 0
        for k in range(n):
            t = t0 + k / FPS
            while i + 1 < len(self.frames) and self.frames[i + 1][0] <= t:
                i += 1
            (out_dir / f"f{k + 1:05d}.jpg").write_bytes(self.frames[i][1])
        (out_dir / "frames.txt").write_text(str(FPS))
        print(f"clip: {n} frames, {n / FPS:.1f} s", flush=True)


def move_to(page, x, y, steps=28):
    """Glide the pointer: Playwright only jumps, so it is moved in small eased steps."""
    cur = page.evaluate("() => { const t=(document.getElementById('__cur')||{}).style; "
                        "const m=t&&t.transform&&t.transform.match(/translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/); "
                        "return m?[parseFloat(m[1]),parseFloat(m[2])]:[640,300]; }")
    x0, y0 = cur
    for i in range(1, steps + 1):
        u = i / steps
        u = u * u * (3 - 2 * u)
        page.mouse.move(x0 + (x - x0) * u, y0 + (y - y0) * u)
        page.wait_for_timeout(14)


def click(page, locator, pause=0.25):
    locator.scroll_into_view_if_needed()
    b = locator.bounding_box()
    move_to(page, b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    page.wait_for_timeout(int(pause * 1000))
    page.mouse.down(); page.wait_for_timeout(70); page.mouse.up()
    page.wait_for_timeout(250)


def click_tick(page, label_locator):
    """Tick a box by clicking its left edge: the middle of the terms sentence is a link."""
    label_locator.scroll_into_view_if_needed()
    b = label_locator.bounding_box()
    move_to(page, b["x"] + 10, b["y"] + b["height"] / 2)
    page.wait_for_timeout(250)
    page.mouse.down(); page.wait_for_timeout(70); page.mouse.up()
    page.wait_for_timeout(250)


def type_into(page, locator, text, delay=55):
    click(page, locator, 0.15)
    page.keyboard.type(text, delay=delay)
    page.wait_for_timeout(300)


def box(locator):
    b = locator.bounding_box()
    return [b["x"] * DPR, b["y"] * DPR, b["width"] * DPR, b["height"] * DPR]


def save_meta(name, meta):
    RAW.mkdir(parents=True, exist_ok=True)
    meta["file"] = name
    meta["scale"] = DPR
    (RAW / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")


def shot(page, name, meta=None, clip=None):
    RAW.mkdir(parents=True, exist_ok=True)
    page.mouse.move(WIDTH - 5, 5)           # pointer out of the picture's way
    page.wait_for_timeout(500)
    page.screenshot(path=str(RAW / f"{name}.png"))
    save_meta(name, meta or {})
    print("saved", name, flush=True)


def prepare(page):
    page.add_style_tag(content=HIDE_CSS)


def client_id_picture(page, client_id):
    """The Client ID row of an app's Basic Information page: the value blurred, a ring on the row and its copy button."""
    prepare(page)
    page.wait_for_timeout(1200)
    blurred = page.evaluate("""(id) => {
        let n = 0;
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const t = walker.currentNode;
            if (t.nodeValue.includes(id) && t.parentElement) { t.parentElement.style.filter = 'blur(9px)'; n++; }
        }
        return n;
    }""", client_id)
    label = page.get_by_text(re.compile(r"^Client ID$")).first
    value = page.get_by_text(client_id).first
    copy = page.get_by_role("button", name="Copy to clipboard").first
    lb, vb, cb = label.bounding_box(), value.bounding_box(), copy.bounding_box()
    x0 = min(lb["x"], vb["x"]) - 40
    right = max(vb["x"] + vb["width"], cb["x"] + cb["width"]) + 40
    top = min(lb["y"], vb["y"], cb["y"]) - 60
    bottom = max(lb["y"] + lb["height"], vb["y"] + vb["height"], cb["y"] + cb["height"]) + 60
    shot(page, "spotify-04-client-id",
         {"crop": [x0 * DPR, top * DPR, (right - x0) * DPR, (bottom - top) * DPR],
          "rings": [[(lb["x"] - 8) * DPR, (min(lb["y"], vb["y"]) - 10) * DPR,
                     (cb["x"] + cb["width"] + 8 - lb["x"] + 8) * DPR,
                     (max(lb["height"], vb["height"], cb["height"]) + 20) * DPR, 0]]})
    print(f"client id blurred in {blurred} place(s)", flush=True)


def open_ferry_app(page):
    """Open the one app named exactly 'Ferry' on the dashboard (refuses if there is not exactly one)."""
    page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    found = {}
    for link in page.query_selector_all("a[href*='/dashboard/']"):
        href = link.get_attribute("href") or ""
        if re.search(r"/dashboard/[0-9a-f]{32}$", href) and (link.inner_text() or "").strip().split("\n")[0].strip() == APP_NAME:
            found[href] = True
    if len(found) != 1:
        raise RuntimeError(f"expected exactly one app named {APP_NAME!r}, found {len(found)}")
    href = next(iter(found))
    page.goto(href if href.startswith("http") else "https://developer.spotify.com" + href, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    return re.search(r"([0-9a-f]{32})", page.url).group(1)


def main() -> int:
    global DPR
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rehearse", action="store_true")
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--shot-app", action="store_true", help="only the Client ID picture, from the existing Ferry app")
    ap.add_argument("--keep", action="store_true", help="leave the new app in place")
    ap.add_argument("--no-terms", action="store_true", help="do not tick the terms box (the person does)")
    a = ap.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        page = ctx.new_page()
        ctx.add_init_script(CURSOR_JS)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": DPR, "mobile": False})
        # The picture's real scale (the screen's), not the one asked for: rings and crops are measured with it.
        # (the page may report the scale it was asked to emulate: take it from a real screenshot)
        import io
        from PIL import Image
        probe = page.screenshot(clip={"x": 0, "y": 0, "width": 100, "height": 100})
        DPR = Image.open(io.BytesIO(probe)).size[0] / 100
        created_id = None
        if a.shot_app:
            try:
                client_id_picture(page, open_ferry_app(page))
            finally:
                page.close()
            return 0
        try:
            page.goto(CREATE_URL, wait_until="domcontentloaded")
            page.wait_for_selector("#name", timeout=30000)
            prepare(page)
            page.evaluate(CURSOR_JS)
            page.wait_for_timeout(1500)
            page.mouse.move(900, 700)

            rec = Recorder(ctx, page) if a.run else None
            if rec:
                rec.start()
            page.wait_for_timeout(900)

            type_into(page, page.locator("#name"), APP_NAME)
            type_into(page, page.locator("#description"), APP_DESCRIPTION)
            uri_field = page.locator("#newRedirectUri")
            type_into(page, uri_field, REDIRECT_URI, delay=40)

            # spotify-02: the address typed in, before Add is clicked
            add_btn = page.get_by_role("button", name="Add redirect URI")
            ub, ab = uri_field.bounding_box(), add_btn.bounding_box()
            x0, y0 = min(ub["x"], ab["x"]) - 50, ub["y"] - 70
            w0, h0 = max(ub["x"] + ub["width"], ab["x"] + ab["width"]) - x0 + 50, ab["height"] + 160
            shot(page, "spotify-02-redirect-add",
                 {"crop": [x0 * DPR, y0 * DPR, w0 * DPR, h0 * DPR],
                  "rings": [[ab["x"] * DPR, ab["y"] * DPR, ab["width"] * DPR, ab["height"] * DPR, 0]]})
            click(page, add_btn)
            page.wait_for_timeout(500)
            click_tick(page, page.locator("label[for='apis-used-1']"))          # Web API
            terms_ticked = False
            if a.run and not a.no_terms:
                click_tick(page, page.locator("label[for='termsAccepted']"))
                terms_ticked = True
            page.wait_for_timeout(600)

            # spotify-01: the filled form
            redirect_item = page.get_by_text(REDIRECT_URI, exact=False).last
            rings = [[*box(page.locator("#name")), 1], [*box(redirect_item), 2],
                     [*box(page.locator("label[for='apis-used-1']")), 3],
                     [*box(page.get_by_role("button", name="Save")), 4]]
            shot(page, "spotify-01-create-form", {"rings": rings})

            if a.rehearse:
                print("rehearsal done: nothing was saved, nothing ticked", flush=True)
                return 0
            if not terms_ticked:
                print("PAUSED: tick the terms box yourself in the browser, then press Enter here", flush=True)
                input()

            click(page, page.get_by_role("button", name="Save"))
            page.wait_for_url(re.compile(r"developer\.spotify\.com/dashboard/[0-9a-f]{32}"), timeout=45000)
            created_id = re.search(r"/dashboard/([0-9a-f]{32})", page.url).group(1)
            prepare(page)
            page.wait_for_timeout(1800)
            rec.stop(CLIP_DIR)

            # spotify-04: the new app's page (Basic Information) with the Client ID row, value blurred
            client_id_picture(page, created_id)
            return 0
        finally:
            # Remove the test app again (this one only, found by its own id) unless asked to keep it.
            if a.run and created_id and not a.keep:
                try:
                    page.goto(f"{DASHBOARD_URL}/{created_id}/settings", wait_until="domcontentloaded")
                    page.wait_for_timeout(2500)
                    page.get_by_role("button", name=re.compile(r"^Delete", re.I)).first.click()
                    page.wait_for_timeout(1000)
                    confirm = page.get_by_role("dialog").get_by_role("button", name=re.compile(r"Delete", re.I))
                    confirm.first.click()
                    page.wait_for_timeout(3000)
                    page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
                    page.wait_for_timeout(3000)
                    gone = created_id not in page.content()
                    print("test app deleted:", gone, flush=True)
                except Exception as e:  # noqa: BLE001
                    print("COULD NOT DELETE the test app; delete it by hand on the dashboard. Reason:", e, flush=True)
            page.close()


if __name__ == "__main__":
    sys.exit(main())
