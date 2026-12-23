<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/mark-on-dark.svg">
    <img src="assets/brand/mark-on-light.svg" alt="Ferry" width="88" height="88">
  </picture>
</p>

<h1 align="center">Ferry</h1>

<p align="center">
  <b>Move your Spotify playlists to YouTube Music.</b><br>
  Free, open source, and it runs on your own computer.
</p>

<p align="center">
  <a href="https://github.com/satwikbasu/ferry/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/satwikbasu/ferry?color=D9462A&labelColor=1E1B18"></a>
  <a href="https://github.com/satwikbasu/ferry/actions/workflows/ci.yml"><img alt="Tests" src="https://github.com/satwikbasu/ferry/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/satwikbasu/ferry?color=D9462A&labelColor=1E1B18"></a>
  <img alt="Windows and Linux" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-D9462A?labelColor=1E1B18">
</p>

<p align="center">
  <a href="https://github.com/satwikbasu/ferry/releases/latest/download/Ferry-Setup-x64.exe"><b>Download for Windows</b></a>
  &nbsp;&middot;&nbsp;
  <a href="#linux">Install on Linux</a>
  &nbsp;&middot;&nbsp;
  <a href="https://satwikbasu.github.io/ferry/">Guide</a>
  &nbsp;&middot;&nbsp;
  <a href="https://satwikbasu.github.io/ferry/faq.html">FAQ</a>
  &nbsp;&middot;&nbsp;
  <a href="https://satwikbasu.github.io/ferry/privacy.html">Privacy</a>
</p>

<p align="center">
  <a href="https://satwikbasu.github.io/ferry/">
    <img src="docs/readme/ferry-demo.gif" alt="Ferry connecting Spotify and YouTube Music, choosing three playlists, and moving them" width="640">
  </a>
  <br>
  <sub>Made-up playlists and songs. <a href="https://satwikbasu.github.io/ferry/">Watch it full size on the website.</a></sub>
</p>

## What it does

- **Moves everything.** Playlists, private ones included, and your Liked Songs.
- **Stays on your computer.** There is no Ferry server and no account. Ferry talks only to Spotify and YouTube Music.
- **Picks the right song.** It skips covers, tribute acts and fan uploads when the real song is there, and still finds songs that only exist as a music video.
- **Handles big libraries.** Tens of thousands of songs. Playlists over 5,000 songs are split into parts, because YouTube Music allows no more.
- **Works in the background.** Close the window and it keeps going (find it in the system tray). Pause, stop and resume at any time. If your computer restarts, it picks up where it left off.
- **Tops up.** Moved a playlist before? Add only the songs that are new or were missing.
- **Tells you what it could not find,** and saves a report.
- **Paces itself** to stay within the services' limits and waits out internet drops.

## Download

| | |
|---|---|
| **Windows 10 or 11** (64-bit) | [**Ferry-Setup-x64.exe**](https://github.com/satwikbasu/ferry/releases/latest/download/Ferry-Setup-x64.exe) (55 MB). Installs for your user only, no admin password. [Install guide](https://satwikbasu.github.io/ferry/install-windows.html) |
| **Linux** (x86_64) | The one-line installer below, or the [AppImage](https://github.com/satwikbasu/ferry/releases/latest/download/Ferry-x86_64.AppImage). [Install guide](https://satwikbasu.github.io/ferry/install-linux.html) |
| **macOS** | Planned |

<a id="linux"></a>

```sh
curl -fsSL https://satwikbasu.github.io/ferry/install.sh | sh
```

Every release lists the SHA-256 of each file in `SHA256SUMS`, and the Linux installer checks it for you.

<details>
<summary><b>Windows says it blocked Ferry</b></summary>

<br>

Ferry is not signed with a paid certificate yet, so Windows may not recognise it.

- **"Windows protected your PC"** (blue box): click **More info**, then **Run anyway**.
- **"Smart App Control blocked an app that may be unsafe"** (no Run anyway button): turn Smart App Control off in Windows Security, then run the installer again.

The [install guide](https://satwikbasu.github.io/ferry/install-windows.html#blocked) has every step.

</details>

## Screenshots

<table>
  <tr>
    <td width="33%"><img src="docs/site/assets/guide/app-08-choose.png" alt="Choosing which playlists to move"></td>
    <td width="33%"><img src="docs/site/assets/guide/app-09-moving.png" alt="Moving playlists, with progress and time left"></td>
    <td width="33%"><img src="docs/site/assets/guide/app-10-results.png" alt="The results: what was moved and what could not be found"></td>
  </tr>
  <tr>
    <td align="center"><sub>Choose</sub></td>
    <td align="center"><sub>Move</sub></td>
    <td align="center"><sub>Done</sub></td>
  </tr>
</table>

## How it works

1. **Connect Spotify.** You make your own free Spotify app (about two minutes, and Ferry shows you how), so you are never stuck behind someone else's limits.
2. **Connect YouTube Music.** A small browser helper, Ferry Connector, hands Ferry your YouTube Music sign-in. It works in Chrome, Edge, Brave and Firefox.
3. **Pick playlists and go.** Ferry finds each song on YouTube Music and adds it to a matching playlist.

The [step-by-step guide](https://satwikbasu.github.io/ferry/) has a picture for every step.

## What you need

| | |
|---|---|
| Computer | Windows 10 or 11 (64-bit), or Linux (x86_64, with GTK 3) |
| Browser | Chrome, Edge, Brave or Firefox, for the YouTube Music helper |
| Spotify | A Premium account (Free accounts are not supported yet) |
| YouTube Music | A Google account signed in to music.youtube.com in that browser |

## Privacy

Ferry runs on your computer. It sends nothing to the developer, and your saved logins are encrypted on your disk. It asks GitHub once a day whether a newer version exists (you can turn that off in Settings). This website counts visits with a small counter that sets no cookies. [Read the privacy policy.](https://satwikbasu.github.io/ferry/privacy.html)

## Roadmap

- A macOS version
- Spotify Free accounts

Ideas and bug reports are welcome in the [issues](https://github.com/satwikbasu/ferry/issues).

## Disclaimer

Ferry is not affiliated with, or endorsed by, Spotify or YouTube. It uses YouTube Music's unofficial web interface through [ytmusicapi](https://github.com/sigma67/ytmusicapi), which may change or stop working at any time. Use it at your own risk.

## Build it yourself

Ferry is a Python app built with [Flet](https://flet.dev). See [docs/BUILDING.md](docs/BUILDING.md) to run it from source or build the installers.

## Contributing

Bug reports, ideas and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md). Please report security problems privately, as described in [SECURITY.md](SECURITY.md). Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE) &copy; Satwik Basu

## Contact

Open an [issue](https://github.com/satwikbasu/ferry/issues) or write to satwikbasu001@gmail.com.
