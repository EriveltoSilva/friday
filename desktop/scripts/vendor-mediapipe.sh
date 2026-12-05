#!/usr/bin/env bash
# The hand tracker (MediaPipe) is served from public/mediapipe/, so the app
# works offline. Runs on npm install: the wasm comes from the npm package
# (same version as the JS, always); the hand model is downloaded once from
# Google's model storage and then kept.
set -euo pipefail
cd "$(dirname "$0")/.."

out=public/mediapipe
mkdir -p "$out/wasm"
cp node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_internal.{js,wasm} "$out/wasm/"
cp node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_nosimd_internal.{js,wasm} "$out/wasm/"
if [ ! -f "$out/hand_landmarker.task" ]; then
  curl -fsSL -o "$out/hand_landmarker.task" \
    https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
fi
