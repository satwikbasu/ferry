"""The website banner's numbers: what counts as a download, and the last update."""

import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("site_stats", REPO / ".github" / "scripts" / "site_stats.py")
site_stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_stats)


def release(tag, date, assets, pre=False, draft=False):
    return {"tag_name": tag, "published_at": date, "prerelease": pre, "draft": draft,
            "assets": [{"name": n, "download_count": c} for n, c in assets.items()]}


FILES = {"Ferry-Setup-x64.exe": 10, "Ferry-x86_64.AppImage": 4, "Ferry-0.9.0-windows-x64.zip": 1,
         "SHA256SUMS": 99, "install.sh": 50}


def test_only_program_files_of_normal_releases_are_counted():
    releases = [release("v0.9.0", "2026-12-06T11:00:00Z", FILES),
                release("v0.9.0-rc2", "2026-12-05T10:00:00Z", {"Ferry-Setup-x64.exe": 500}, pre=True),
                release("v0.8.0", "2026-12-01T10:00:00Z", {"Ferry-Setup-x64.exe": 7}, draft=True)]
    assert site_stats.collect(releases)["downloads"] == 15       # 10 + 4 + 1: no checksums, script, test or draft


def test_the_baseline_is_subtracted_and_never_goes_below_zero():
    releases = [release("v0.9.0", "2026-12-06T11:00:00Z", FILES)]
    assert site_stats.collect(releases, baseline=12)["downloads"] == 3
    assert site_stats.collect(releases, baseline=99)["downloads"] == 0


def test_last_update_is_the_newest_normal_release():
    releases = [release("v0.9.0", "2026-12-06T11:00:00Z", FILES),
                release("v0.9.1-rc1", "2026-12-20T10:00:00Z", {}, pre=True),
                release("v0.9.1", "2026-12-12T09:30:00Z", FILES)]
    assert site_stats.collect(releases)["last_update"] == {"version": "0.9.1", "date": "2026-12-12T09:30:00Z"}


def test_no_releases_at_all():
    assert site_stats.collect([]) == {"downloads": 0, "last_update": None}


def test_goatcounter_counts_are_read_from_text_with_spaces():
    assert site_stats.parse_count("1 234") == 1234           # thin space
    assert site_stats.parse_count("1 234") == 1234
    assert site_stats.parse_count("") is None and site_stats.parse_count(None) is None


def test_visitors_are_none_without_a_counter():
    assert site_stats.visitors("") is None


def test_visitors_prefer_the_exact_api_total_and_fall_back_to_the_cached_counter(monkeypatch):
    calls = []

    def fake(url, token=""):
        calls.append((url.split("?")[0], bool(token)))
        if "/api/v0/stats/total" in url:
            if token == "bad":
                raise OSError("denied")
            return {"total": 4321}
        return {"count": "1 000", "count_unique": "1 000"}

    monkeypatch.setattr(site_stats, "fetch_json", fake)
    assert site_stats.visitors("x", token="good") == 4321                  # the exact total
    assert site_stats.visitors("x", token="bad") == 1000                   # token refused: public counter
    assert site_stats.visitors("x") == 1000                                # no token: public counter
    assert all(not url.endswith("/api/v0/stats/total") for url, _ in calls[-1:])


def test_config_file_is_valid_and_has_the_expected_keys():
    cfg = json.loads((REPO / ".github" / "site-stats.json").read_text(encoding="utf-8"))
    assert isinstance(cfg["downloads_baseline"], int) and cfg["downloads_baseline"] >= 0
    assert isinstance(cfg["goatcounter"], str)


def test_the_counter_code_in_the_site_script_matches_the_config():
    """site.js and .github/site-stats.json must name the same GoatCounter site (or both none)."""
    import re
    js = (REPO / "docs" / "site" / "assets" / "js" / "site.js").read_text(encoding="utf-8")
    code = re.search(r'var GOATCOUNTER = "([^"]*)";', js).group(1)
    cfg = json.loads((REPO / ".github" / "site-stats.json").read_text(encoding="utf-8"))
    assert code == cfg["goatcounter"]


def test_the_banner_hides_without_numbers_and_no_page_loads_a_counter_by_default():
    html = (REPO / "docs" / "site" / "index.html").read_text(encoding="utf-8")
    assert 'id="stats"' in html and "hidden" in html.split('id="stats"')[1].split(">")[0]
    js = (REPO / "docs" / "site" / "assets" / "js" / "site.js").read_text(encoding="utf-8")
    assert "doNotTrack" in js and "globalPrivacyControl" in js
