"""Numbers for the website's banner: downloads, visitors and the last update.

Run while the site is being built (see .github/workflows/pages.yml); it writes
docs/site/assets/stats.json, which the home page reads. Standard library only.

    python .github/scripts/site_stats.py --out docs/site/assets/stats.json

Downloads
    GitHub counts every download of every release file. Only the program files of
    normal releases are added up (the Windows installer, the portable zip and the
    Linux AppImage): not test builds, not the checksum list, not install.sh.
    `downloads_baseline` in .github/site-stats.json is subtracted: it is the number
    of downloads the maintainer made while testing, so the counter starts honest.

Visitors
    The total comes from GoatCounter (a privacy-friendly counter with no cookies and
    no personal data) when `goatcounter` is set in .github/site-stats.json. With the
    secret GOATCOUNTER_TOKEN it is exact; without it the public counter is used, which
    GoatCounter caches for up to four hours. With no counter at all the file has
    `"visitors": null` and the page hides that tile.

Last update
    The newest normal release: its version and date.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "satwikbasu/ferry")
CONFIG = Path(__file__).resolve().parents[1] / "site-stats.json"
PROGRAM_FILE = re.compile(r"\.(exe|zip|appimage)$", re.IGNORECASE)


def collect(releases: list, baseline: int = 0) -> dict:
    """Downloads and last update from GitHub's release list (pure: no network)."""
    normal = [r for r in releases if not r.get("draft") and not r.get("prerelease")]
    total = sum(
        int(a.get("download_count", 0))
        for r in normal
        for a in r.get("assets", [])
        if PROGRAM_FILE.search(a.get("name", ""))
    )
    last = max(normal, key=lambda r: r.get("published_at") or "", default=None)
    return {
        "downloads": max(0, total - int(baseline)),
        "last_update": ({"version": last["tag_name"].lstrip("v"), "date": last["published_at"]} if last else None),
    }


def parse_count(value) -> int | None:
    """GoatCounter writes counts like '1 234' (with thin spaces): keep the digits."""
    digits = re.sub(r"\D", "", str(value or ""))
    return int(digits) if digits else None


def fetch_json(url: str, token: str = "") -> object:
    req = urllib.request.Request(url, headers={"User-Agent": "ferry-site-stats", "Accept": "application/json"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def all_releases(token: str = "") -> list:
    out, page = [], 1
    while True:
        batch = fetch_json(f"https://api.github.com/repos/{REPO}/releases?per_page=100&page={page}", token)
        out.extend(batch)
        if len(batch) < 100:
            return out
        page += 1


def visitors(code: str, base: str = "https://{code}.goatcounter.com", token: str = "") -> int | None:
    """The site's visitor total from GoatCounter; None when it cannot be read.

    With an API token (GOATCOUNTER_TOKEN, "read statistics") the total is exact as of now. Without
    one it falls back to the public counter, which GoatCounter caches for up to four hours.
    """
    if not code:
        return None
    root = base.format(code=code)
    if token:
        try:
            data = fetch_json(root + "/api/v0/stats/total?start=2020-01-01T00:00:00Z&end="
                              + datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), token)
            total = parse_count(data.get("total") if isinstance(data, dict) else None)
            if total is not None:
                return total
        except (urllib.error.URLError, OSError, ValueError):
            pass
    try:
        data = fetch_json(root + "/counter/TOTAL.json")
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return parse_count(data.get("count") if isinstance(data, dict) else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    config = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    stats = collect(all_releases(os.environ.get("GITHUB_TOKEN", "")), config.get("downloads_baseline", 0))
    stats["visitors"] = visitors(config.get("goatcounter", ""), os.environ.get("GOATCOUNTER_BASE", "https://{code}.goatcounter.com"),
                                os.environ.get("GOATCOUNTER_TOKEN", ""))
    stats["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
