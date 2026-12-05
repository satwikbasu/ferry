# Security policy

## Reporting a problem

Please do **not** open a public issue for security problems. Email
**satwikbasu001@gmail.com** instead, with:

- what you found and how to reproduce it,
- the Ferry version (Settings > About) and your operating system,
- whether you think it is already being exploited.

You should get a reply within a week. Once a fix is released, you will be
credited in the changelog unless you prefer not to be.

Only the latest release is supported with security fixes.

## What Ferry stores on your computer

Ferry has no server. Everything it keeps lives in a `.ferry` folder in your
home folder (`%USERPROFILE%\.ferry` on Windows, `~/.ferry` on Linux):

| What | Where | Protection |
|---|---|---|
| Spotify login token | `tokens/` | Encrypted (Fernet) |
| YouTube Music sign-in (browser cookies handed over by Ferry Connector) | `credentials/youtube_session.enc` | Encrypted (Fernet) |
| Encryption master key | Your operating system's keystore (Windows Credential Manager, Secret Service on Linux). If no keystore is available, `master.key` in the `.ferry` folder | Keystore, or a file readable only by your user |
| Your Spotify Client ID | `user_config.json` | Plain text. A Client ID is a public identifier, not a secret; Ferry uses PKCE and never needs a client secret |
| Playlists, tracks, matches and migration progress | `cache.db` (SQLite) | Plain, readable only by your user |
| Log file | `app.log` | Plain. Cookie values, tokens and authorization headers are redacted before logging |
| Connector handshake key | `run/capture.key` | Random per app start, readable only by your user, never contains cookies |

The browser extension only reads cookies for `youtube.com` and passes them to
the Ferry app on the same computer through the browser's Native Messaging
channel. It makes no network requests of its own.

Settings > Storage > "Delete everything and start over" removes your saved
logins, history and settings from the `.ferry` folder. The log files and the
browser helper registration are kept; neither holds a login. Your playlists on
Spotify and YouTube Music are not touched.
