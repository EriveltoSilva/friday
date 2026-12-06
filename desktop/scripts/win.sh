#!/usr/bin/env bash
# Run the desktop app on Windows, from WSL.
#
# The code lives here in WSL, but the app must run on Windows: that's where
# the camera, the microphone and the mouse are. So this keeps a Windows
# build of Electron in %LOCALAPPDATA%\jarvis-desktop (downloaded once, same
# version as package.json), copies the app's files next to it and starts it.
#
#   scripts/win.sh dev [url]   the Vite dev server (npm run dev does this)
#   scripts/win.sh prod        the built app in dist/ (npm start does this)
set -euo pipefail
cd "$(dirname "$0")/.."

mode="${1:-prod}"
url="${2:-http://localhost:5173}"
version="$(node -p 'require("./node_modules/electron/package.json").version')"

localappdata="$(powershell.exe -NoProfile -Command '$env:LOCALAPPDATA' | tr -d '\r')"
win_root="$localappdata\\jarvis-desktop"
root="$(wslpath "$win_root")"
electron_dir="$root/electron-$version"

if [ ! -f "$electron_dir/electron.exe" ]; then
  echo "a descarregar o Electron $version para Windows (uma vez)..."
  mkdir -p "$root"
  zip="$root/electron-$version.zip"
  curl -fsSL -o "$zip" \
    "https://github.com/electron/electron/releases/download/v$version/electron-v$version-win32-x64.zip"
  python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$zip" "$electron_dir"
  rm -f "$zip"
fi

# the app as Electron sees it: package.json + the main process (+ the built page)
app="$root/app"
rm -rf "$app"
mkdir -p "$app/electron"
printf '{ "name": "jarvis-desktop", "main": "electron/main.mjs" }\n' >"$app/package.json"
# the whole main process: its folders too (device/, voice/, assets/), not its tests
cp -r electron/. "$app/electron/"
find "$app/electron" -name '*.test.mjs' -delete
args=("$win_root\\app")
if [ "$mode" = dev ]; then
  args+=("--dev-url=$url")
else
  [ -f dist/index.html ] || { echo "falta o build: npm run build" >&2; exit 1; }
  cp -r dist "$app/dist"
fi
[ -n "${BACKEND_URL:-}" ] && args+=("--backend=$BACKEND_URL")
args+=("${@:3}") # anything else goes to Electron (e.g. --remote-debugging-port=9222)

echo "a abrir o Jarvis ($mode)"
cd "$root" # a Windows folder as the working directory (not a \\wsl$ path)
exec "$electron_dir/electron.exe" "${args[@]}"
