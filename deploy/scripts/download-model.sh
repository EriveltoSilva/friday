#!/usr/bin/env bash
# Download the bank's model once, into the volume the model server reads (nothing is
# fetched when it starts: vLLM runs with HF_HUB_OFFLINE=1).
#
#   deploy/scripts/download-model.sh vllm Qwen/Qwen3-8B [folder]   from Hugging Face
#   deploy/scripts/download-model.sh ollama qwen3:8b               from the Ollama library
#
# For a gated model on Hugging Face: HF_TOKEN=... in the environment (never written down).
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -f docker-compose.yml)
engine="${1:-}" model="${2:-}"
usage() { echo "uso: $0 vllm <org/modelo> [pasta] | ollama <modelo[:tag]>" >&2; exit 2; }
[[ -n "$engine" && -n "$model" ]] || usage

case "$engine" in
  vllm)
    [[ "$model" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || { echo "nome inválido: $model" >&2; exit 2; }
    folder="${3:-${model##*/}}"
    [[ "$folder" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "pasta inválida: $folder" >&2; exit 2; }
    "${compose[@]}" --profile vllm run --rm --no-deps -e HF_HUB_OFFLINE=0 -e HF_TOKEN \
      --entrypoint huggingface-cli vllm download "$model" --local-dir "/models/$folder"
    echo "Pronto. Em deploy/.env: BAIO_VLLM_MODEL=$folder e BAIO_LOCAL_LLM_URL=http://vllm:8000/v1"
    ;;
  ollama)
    [[ "$model" =~ ^[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+)?$ ]] || { echo "nome inválido: $model" >&2; exit 2; }
    "${compose[@]}" --profile ollama up -d ollama
    "${compose[@]}" --profile ollama exec ollama ollama pull "$model"
    echo "Pronto. Em deploy/.env: BAIO_LOCAL_LLM_URL=http://ollama:11434/v1"
    ;;
  *) usage ;;
esac
