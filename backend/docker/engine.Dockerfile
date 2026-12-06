# The agents for complex tasks on the server (agents/engines.py, BAIO_ENGINE_IMAGE):
# Claude Code and Codex, run by the worker in a throwaway container that sees only the
# agent's folder (/work), as user 1000, with a read-only root.
#
#   docker build -f docker/engine.Dockerfile -t baio-engine .
#   BAIO_ENGINE_IMAGE=baio-engine   and the keys: ANTHROPIC_API_KEY, OPENAI_API_KEY
FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @anthropic-ai/claude-code @openai/codex \
    && npm cache clean --force
USER 1000:1000
WORKDIR /work
