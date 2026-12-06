#!/usr/bin/env bash
# Print the digest of each image the kit uses, to update the pins (docker-compose.yml,
# backend/Dockerfile, frontend/Dockerfile) after reading what changed in the new versions.
#   deploy/scripts/pin-images.sh
set -euo pipefail
for image in \
  pgvector/pgvector:pg17 \
  vllm/vllm-openai:v0.11.0 \
  ollama/ollama:0.30.10 \
  python:3.12-slim \
  node:22-alpine \
  ghcr.io/astral-sh/uv:0.9.5; do
  digest=$(docker buildx imagetools inspect "$image" | awk '/^Digest:/ {print $2; exit}')
  echo "$image@$digest"
done
