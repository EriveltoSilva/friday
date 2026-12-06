# The BAIO web app, for the bank's servers: deploy/docker-compose.yml builds it from the
# repository root (the app uses ../shared):
#   docker build -f frontend/Dockerfile --build-arg BACKEND_URL=http://backend:8000 -t baio-web .
# Base image pinned by digest (deploy/scripts/pin-images.sh refreshes it).
FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694 AS build
# where Next sends /api/* (read when it builds the rewrites)
ARG BACKEND_URL=http://backend:8000
ENV BACKEND_URL=$BACKEND_URL NEXT_TELEMETRY_DISABLED=1
WORKDIR /repo
COPY shared ./shared
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN cd frontend && npm ci
COPY frontend ./frontend
RUN cd frontend && npm run build && npm prune --omit=dev

FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
WORKDIR /repo/frontend
COPY --from=build --chown=node /repo/shared /repo/shared
COPY --from=build --chown=node /repo/frontend /repo/frontend
USER node
EXPOSE 3000
CMD ["npx", "next", "start", "-H", "0.0.0.0", "-p", "3000"]
