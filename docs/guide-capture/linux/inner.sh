#!/bin/bash
# Runs inside the desktop session: opens GNOME Terminal, types the real install command, waits for
# it to finish, and records the screen.
P=/org/gnome/terminal/legacy/profiles:
ID=b1dcc9dd-5262-4d8d-a863-c897e6d979b9
openbox >/dev/null 2>&1 &
xsetroot -solid '#2C001E' 2>/dev/null || true
sleep 1
# Ubuntu-style terminal: aubergine background, Ubuntu Mono
dconf write $P/default "'$ID'"
dconf write $P/list "['$ID']"
dconf write $P/:$ID/visible-name "'Default'"
dconf write $P/:$ID/use-theme-colors false
dconf write $P/:$ID/background-color "'rgb(48,10,36)'"
dconf write $P/:$ID/foreground-color "'rgb(255,255,255)'"
dconf write $P/:$ID/use-system-font false
dconf write $P/:$ID/font "'Ubuntu Mono 14'"
dconf write $P/:$ID/audible-bell false
gnome-terminal --geometry=100x28+90+60 --hide-menubar >/dev/null 2>&1 &
for i in $(seq 1 30); do xdotool search --class gnome-terminal >/dev/null 2>&1 && break; sleep 0.5; done
sleep 3
WID=$(xdotool search --class gnome-terminal | tail -1)
xdotool windowfocus "$WID"; sleep 0.5
xdotool type --delay 20 'PS1="\u@ubuntu:\w\$ "; clear'; xdotool key Return; sleep 1
eval "$(xdotool getwindowgeometry --shell "$WID")"
echo "WINDOW $X $Y $WIDTH $HEIGHT" > "$OUT/timing.txt"
import -window root "$OUT/start.png"
ffmpeg -loglevel error -y -f x11grab -framerate 15 -video_size 1280x800 -i :99 \
       -c:v libx264 -preset ultrafast -crf 20 -pix_fmt yuv420p "$OUT/raw.mp4" &
FF=$!
sleep 1.5
T0=$(date +%s.%N)
xdotool type --delay 45 "curl -fsSL https://satwikbasu.github.io/ferry/install.sh | sh"
sleep 0.8
xdotool key Return
T1=$(date +%s.%N)
for i in $(seq 1 120); do [ -L "$HOME/.local/bin/ferry" ] && break; sleep 1; done
sleep 3.5
T2=$(date +%s.%N)
import -window root "$OUT/end.png"
sleep 1.5
kill -INT $FF; wait $FF 2>/dev/null
{ echo "T0 $T0"; echo "T1 $T1"; echo "T2 $T2"; ls -la "$HOME/.local/bin/" "$HOME/.local/share/ferry" 2>/dev/null | head -8; } >> "$OUT/timing.txt"
