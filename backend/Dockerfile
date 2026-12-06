# The BAIO API (and its worker), for the bank's servers: deploy/docker-compose.yml builds it.
#   docker build -t baio-backend backend            (EXTRAS=voice: Whisper + Piper on the server)
# Base images pinned by digest (deploy/scripts/pin-images.sh refreshes them).
FROM ghcr.io/astral-sh/uv:0.9.5@sha256:f459f6f73a8c4ef5d69f4e6fbbdb8af751d6fa40ec34b39a1ab469acd6e289b7 AS uv

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG EXTRAS=""
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project ${EXTRAS:+--extra $EXTRAS}
COPY alembic.ini ./
COPY alembic ./alembic
COPY src ./src
RUN useradd --uid 1000 --create-home baio && mkdir -p /app/data && chown -R baio /app/data
USER baio
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
# migrates on start (src/main.py lifespan)
CMD ["/app/.venv/bin/fastapi", "run", "src/main.py", "--host", "0.0.0.0", "--port", "8000"]
