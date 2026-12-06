# Windows pictures for the guide

The Windows pictures (download, installer, Start menu, folder picker, Settings) are taken by
script on a real Windows PC, so they can be redone for each release.

## Before you run it

- Windows 10 or 11, no administrator rights needed.
- **Smart App Control must be off** (Windows Security, App & browser control, Smart App Control
  settings). While it is on, Windows refuses to start the unsigned installer.
- Ferry must **not** be installed and `%USERPROFILE%\.ferry` must not exist; the run installs
  Ferry, takes the pictures and uninstalls it again. It stops with a message if either is there.
- Nobody should use the mouse or keyboard while it runs (about 3 minutes). If somebody does,
  the shot that is running stops.
- Edge and Chrome installed. Both are started with a throwaway profile under `%TEMP%`.

## Run it

```powershell
powershell -ExecutionPolicy Bypass -File docs\guide-capture\windows\run_windows_captures.ps1 -Tag v0.9.0
```

`-Tag` is the release whose page and installer are shown. `-Only win-07-folder-picker` runs one
shot. `-DryRun` only lists the steps.

The run ends by listing anything it changed on the PC and did not undo. It should say
"Nothing left behind."

Then, from Linux or WSL with the project's Python:

```sh
python docs/guide-capture/windows/finish.py --clips
```

`finish.py` crops and blurs, draws the rings, reads every picture with Windows' text
recognition and stops if a user name or e-mail address is still readable, then saves the
finished pictures into `docs/site/assets/guide/`.

## What it takes

| File | What it shows |
|---|---|
| `win-01b-edge-keep.png` | Edge's "could harm your device" box with Keep circled, after clicking the site's download button |
| `win-security-warning.png` | The "Open File - Security Warning" box |
| `win-04-installer-welcome.png`, `win-05-installer-finish.png` | Ferry Setup |
| `win-06-start-menu.png` | Ferry in the Start menu |
| `win-07-folder-picker-paste.png` | Chrome's folder picker on the extension folder |
| `win-09-uninstall.png` | Settings, Installed apps, Uninstall |

Not taken: the blue SmartScreen box (it needs "Check apps and files" on, and it must be turned
on by hand), and the tray icon (Ferry only shows it while a migration is running).
