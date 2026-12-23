# Contributing to Ferry

Thanks for helping. Ferry is a small desktop app, so most changes are easy to
try locally. This page covers the setup, the tests and the few rules that keep
the app safe for people's accounts.

## Set up a development copy

You need Python 3.12 and git.

```sh
git clone https://github.com/satwikbasu/ferry.git
cd ferry
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows (PowerShell):
#   .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

`flet` must stay pinned to the 0.28 line (`flet>=0.28,<0.29` in
`requirements.txt`). Later releases reorganised the API and the app will not
start against them.

To try the YouTube Music side you also need the browser extension. Load the
`extension/` folder with "Load unpacked" in Chrome, Edge or Brave (developer
mode on); the app finds it on its own. The
[guide](https://satwikbasu.github.io/ferry/connect-browser.html) shows each
step.

Building the Windows installer or the Linux AppImage is described in
[docs/BUILDING.md](docs/BUILDING.md).

## Run the tests

```sh
python -m pytest tests/ -q
```

Run one file with `python -m pytest tests/test_track_matcher.py -q`. Tests are
run from the repository root so that `src` and `config` import as top-level
packages. CI runs the same command on Linux and Windows for every pull request.

## Ground rules

- **Every network call goes through `RateLimiter`** (`src/utils/rate_limiter.py`).
  That includes searches, playlist writes and identity checks. Calls that
  bypass it are how accounts get rate limited or flagged.
- **Tests never touch the real home folder, keyring or network.** Point
  `app_config.APP_DATA_DIR` (and any other path you use) at `tmp_path`, mock
  `keyring`, and mock the Spotify and YouTube Music clients. A test that needs
  a real account does not belong in `tests/`.
- **No em-dashes in text the app shows.** `tests/test_no_em_dashes.py` checks
  every user-visible string. Use a comma, colon or a new sentence instead.
  Comments and docstrings are fine.
- **Keep it local.** Everything runs on this computer. Your music data only
  talks to Spotify and YouTube Music; optional update checks only ask GitHub
  for the latest version. Do not add telemetry or third-party services.
- **Never log secrets.** Cookie values, tokens and the `authorization` header
  must not reach `app.log`. Use the redaction helpers in
  `src/capture/protocol.py`.
- **Plain language in the UI.** People using Ferry are not developers; every
  error should say what happened and offer a button that fixes it.
- Add tests in `tests/` for every behaviour change or bug fix.

## Proposing a change

1. For anything bigger than a small fix, open an issue first so we can agree
   on the approach before you spend time on it.
2. Fork the repository and create a branch from `main`.
3. Make the change with tests, and run `python -m pytest tests/ -q`.
4. Add a line to `CHANGELOG.md` under an "Unreleased" heading if users will
   notice the change.
5. Open a pull request and fill in the template. Screenshots help for UI
   changes, both in light and dark mode.

By contributing you agree that your contribution is licensed under the
[MIT License](LICENSE). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
