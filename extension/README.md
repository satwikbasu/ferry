# Ferry Connector (browser extension)

MV3 extension that hands the user's signed-in YouTube Music session to the desktop
Ferry app over Native Messaging (host `io.github.satwikbasu.ferry`). No typed token, no
localhost server. Message shapes live in `src/capture/protocol.py`.

- `manifest.json` Chromium family (Chrome/Edge/Brave). Carries the public `key`
  (`UNPACKED_EXTENSION_KEY` in `src/capture/constants.py`) so Load unpacked gets the
  stable id `UNPACKED_EXTENSION_ID`. Supported: Chrome, Edge, Brave.
- `manifest.firefox.json` Firefox (deferred, not offered in the app): `background.scripts` plus
  `browser_specific_settings.gecko.id` (`FIREFOX_GECKO_ID`).

Permissions are minimal: `cookies`, `nativeMessaging`, `alarms`, and the single host
`https://*.youtube.com/*` (Google scopes the session cookies to `.youtube.com`, so a music.youtube.com-only grant cannot see them). Icons are the Ferry app icon (`icons/`, copied from `assets/icons/app-icon-*.png`;
the folder is self-contained).
The silent `cookies.onChanged` push is deferred (see TODO in `background.js`).
