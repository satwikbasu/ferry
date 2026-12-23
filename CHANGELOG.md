# Changelog

All notable changes to Ferry are listed here. Versions follow
[Semantic Versioning](https://semver.org/); 0.x releases are public betas.

## [0.9.3] - 2026-12-23

### Added

- Update Ferry from inside the app on Windows and Linux (#12). Ferry checks GitHub Releases at most once a day and when you open Settings (can be turned off in Settings > About), verifies downloads against `SHA256SUMS`, waits for any running playlist migration to finish or pause before restarting, and lets you know when the unpacked browser helper changed. Thanks @Joydeep2005Banik.

## [0.9.2] - 2026-12-14

### Added

- Firefox support. Ferry's connect step has an **Add to Firefox** button. It opens a file signed by Mozilla, and Firefox asks once whether to add Ferry Connector. There is no Developer mode and no folder to pick.

### Changed

- The extension's popup builds its icon with DOM calls instead of markup strings, and the Firefox manifest declares that no data is collected.

## [0.9.1] - 2026-12-09

### Fixed

- Switching the Appearance theme in Settings now updates in place without flashing the top of the page (#11, thanks @Joydeep2005Banik).

## [0.9.0] - 2026-12-06

First public beta.

### What Ferry does

- Moves your Spotify playlists, including private ones and your Liked Songs, to
  YouTube Music. Everything runs on your own computer; nothing is sent to a
  Ferry server.
- Connect Spotify with a short guided setup (you create your own free Spotify
  app, so you are never stuck behind someone else's limits).
- Connect YouTube Music with one click through a small browser extension for
  Chrome, Edge or Brave. It only reads your YouTube Music sign-in and hands it to the
  app on this computer.
- Pick everything at once, or choose playlists one by one.
- Finds each song on YouTube Music and skips covers, tribute acts and fan
  uploads when the real song is there. Songs that only exist as a music video
  are still found.
- Handles very large libraries (tens of thousands of songs). Very large
  playlists are split into parts of up to 5,000 songs, as YouTube Music
  requires.
- Paces itself to stay within the services' limits, waits out internet drops,
  and keeps going in the background when you close the window (find it in the
  system tray).
- Pause, stop and resume at any time. If your computer restarts, Ferry picks up
  where it left off the next time you open it.
- Top up a playlist you moved earlier with only the songs that are new or were
  missing.
- At the end you see what was moved and which songs could not be found, and can
  save a report.

### Downloads

- Windows 10 and 11: `Ferry-Setup-0.9.0-x64.exe` (installs for your user only,
  no administrator rights needed), or the portable `Ferry-0.9.0-windows-x64.zip`.
- Linux (x86_64): `Ferry-0.9.0-x86_64.AppImage`, or install it with
  `curl -fsSL https://satwikbasu.github.io/ferry/install.sh | sh`.

### Known limitations

- The browser extension is not in the Chrome Web Store yet; Ferry walks you
  through adding it with "Load unpacked".
- Firefox, Safari and Snap/Flatpak browsers are not supported yet.
- macOS builds are not available yet.
- Windows and Linux downloads are not code-signed yet. Windows may ask you to
  confirm ("More info" > "Run anyway"), and on a Windows 11 PC with Smart App
  Control switched on it blocks the installer completely. The install guide
  (https://satwikbasu.github.io/ferry/install-windows.html#blocked) shows what
  each message looks like and how to go on.
