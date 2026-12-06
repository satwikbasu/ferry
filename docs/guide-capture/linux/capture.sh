#!/bin/bash
# Starts a virtual screen and runs inner.sh inside a desktop session.
# Output (in /out): linux-01-terminal source picture end.png, start.png, raw.mp4, timing.txt
set -e
export OUT=/out DISPLAY=:99 XDG_RUNTIME_DIR=/tmp/xdg
mkdir -p "$OUT" "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
Xvfb :99 -screen 0 1280x800x24 -nolisten tcp >/dev/null 2>&1 &
sleep 1
# the curl stand-in goes first on the PATH for the typed command
mkdir -p "$HOME/bin" && ln -sf /usr/local/bin/curl-stage "$HOME/bin/curl"
export PATH="$HOME/bin:$PATH" FERRY_STAGE_TAG="${FERRY_STAGE_TAG:-v0.9.0-rc2}"
exec dbus-run-session -- bash /usr/local/bin/inner.sh
