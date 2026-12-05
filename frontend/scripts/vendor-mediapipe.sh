#!/usr/bin/env bash
# Keep the hand tracker inside the repo (public/mediapipe/), so the stage
# works offline and no ad-blocker or CDN outage can break it.
#
# Run again after upgrading @mediapipe/tasks-vision: the wasm files must
# match the npm package's version exactly.
set -euo pipefail
cd "$(dirname "$0")/.."

out=public/mediapipe
mkdir -p "$out/wasm"
cp node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_internal.{js,wasm} "$out/wasm/"
cp node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_nosimd_internal.{js,wasm} "$out/wasm/"
curl -fsSL -o "$out/hand_landmarker.task" \
  https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
echo "mediapipe $(node -p 'require("./node_modules/@mediapipe/tasks-vision/package.json").version') em $out"
du -sh "$out"
