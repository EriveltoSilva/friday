#!/usr/bin/env bash
# Open the stage in its own Chrome (or Edge) window on Windows, from WSL.
#
# Why not a normal tab: in desktop mode the stage sits BEHIND the apps your
# hand is driving, and Chrome pauses pages it thinks nobody can see (no
# frames, timers at 1/s) -- the hand tracking would freeze. These flags
# keep it running. They only apply to a fresh browser process, hence the
# separate profile (camera permission is asked once, the first time).
# The autoplay flag lets the "thinking" sound play without a click first.
#
#   scripts/stage-window.sh [url]      default http://localhost:3000
set -euo pipefail

url="${1:-http://localhost:3000}"
localappdata="$(powershell.exe -NoProfile -Command '$env:LOCALAPPDATA' | tr -d '\r')"

browser=""
for exe in \
  "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe" \
  "/mnt/c/Program Files (x86)/Google/Chrome/Application/chrome.exe" \
  "$(wslpath "$localappdata")/Google/Chrome/Application/chrome.exe" \
  "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  "/mnt/c/Program Files/Microsoft/Edge/Application/msedge.exe"; do
  if [ -f "$exe" ]; then browser="$exe"; break; fi
done
if [ -z "$browser" ]; then
  echo "Chrome / Edge não encontrado no Windows." >&2
  exit 1
fi

echo "a abrir $url em $(basename "$browser")"
"$browser" \
  --user-data-dir="$localappdata\\baio-stage" \
  --app="$url" \
  --start-maximized \
  --autoplay-policy=no-user-gesture-required \
  --disable-backgrounding-occluded-windows \
  --disable-renderer-backgrounding \
  --disable-background-timer-throttling \
  --disable-features=CalculateNativeWinOcclusion \
  >/dev/null 2>&1 &
