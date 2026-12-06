# Shots that must be taken by hand

Some guide pictures can only be taken on a real Windows PC or on a signed-in
Spotify developer account. This is the exact list. Everything else is made by
the scripts in this folder (see README.md).

Save every file into `docs/site/assets/guide/` with the exact name given; the
site already points at these names (until then it shows a placeholder card).
After saving, run `python docs/guide-capture/annotate_manual.py` to add the
rings and numbers listed below (or add them by hand in the same style:
`#D9462A` ring, 3 px at 1x, rounded corners, white-edged numbered circle).

## Before you start

- **Windows 11**, display language **English (United States)**, **Light** mode
  (Settings > Personalization > Colors > Choose your mode: Light), default
  accent colour, no desktop clutter in frame.
- Display scale **150%** or **200%** (Settings > System > Display > Scale) so
  pictures are sharp on phones. Note the scale in the commit message.
- Use a **fresh Windows user account** named `Alex` (or anything generic), so
  no real name, email or picture appears anywhere: Start menu, title bars,
  taskbar, Explorer paths (`C:\Users\Alex\...`).
- Browsers: fresh profile, signed out of the browser itself, no bookmarks bar,
  no other extensions. Window size **1280 x 800** (any window-sizing tool, or
  `Win + Left` then drag; exact pixels matter less than consistency).
- Take window pictures with **Snipping Tool > Window mode** (`Win + Shift + S`,
  choose Window), so there is no wallpaper around them. Save as PNG.
- Clips: **Snipping Tool > Record** (`Win + Shift + R`), select just the area
  listed, 5 to 15 seconds, no sound. Save the MP4 into
  `docs/guide-capture/raw/` and run `docs/guide-capture/encode_clip.sh raw.mp4
  NAME` to make the small `.webm`, `.mp4` and `.poster.jpg` for the site.
- **Never** show a real Client ID, Client Secret, email address, account name,
  profile picture, or playlist name that is personal. Blur these with a strong
  Gaussian blur (radius 12 px or more) or cover with a solid block. Blurring is
  done before the file is committed. Check every picture at 100% zoom before
  committing.

## Windows: scripted

The download, installer, Start menu, folder picker and uninstall pictures are taken by
`docs/guide-capture/windows/run_windows_captures.ps1` (see the README next to it). The two Windows
boxes below can only be taken by hand, because they need system settings changed first:

| File | What to show | Window / area | Mark | Blur |
|---|---|---|---|---|
| `win-02-smartscreen.png` | The blue **Windows protected your PC** box after opening the installer, with **Check apps and files** turned on in Windows Security. | The dialog only (Window mode) | Ring 1 on **More info** | Nothing |
| `win-03-run-anyway.png` | Same box after clicking More info: App, Publisher: Unknown publisher, and the **Run anyway** button. | The dialog only | Ring on **Run anyway** | Nothing |

Also check (no picture needed): when Chrome starts the next time, does it show
any message about developer mode extensions? Write down the exact wording and
buttons in the pull request, so the FAQ can quote it.

## Spotify developer dashboard: scripted

`docs/guide-capture/spotify/capture_spotify.py` takes the four Spotify pictures and the clip in a
Chrome where the person has signed in to Spotify themselves. See its header for how to start that
Chrome (a throwaway profile with a debugging port) and for what the run changes on the account:
it creates one app named Ferry, takes the pictures, and deletes that app again unless `--keep` is
given. The cookie banner and the account name are hidden by style rules, never clicked, and the
Client ID is blurred. `finish_clip.py` blurs it on the clip's last frames and encodes the clip.

Spotify's dashboard changes now and then. If a run stops because a button or field is missing,
open the page by hand, see what changed, and adjust the selectors and the guide's wording together.

## Linux: scripted

`docs/guide-capture/linux/` builds an Ubuntu 24.04 container with GNOME Terminal, types the real
install command, and `finish.py` makes the picture and the clip. Until the first normal release
exists, the container points "latest release" at the newest test build (see `curl-stage`); run it
again after the release (with `FERRY_STAGE_TAG=none`) so the files come from the real release.

## Checklist before committing

- [ ] Every file is in `docs/site/assets/guide/` with the exact name above.
- [ ] Viewed at 100%: no real names, emails, avatars, Client IDs or secrets.
- [ ] Light mode, English, no notifications or unrelated windows in frame.
- [ ] Each clip is under about 1 MB (`ls -lh docs/site/assets/guide/*.webm`).
