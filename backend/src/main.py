"""The BAIO API: the gateway the web app, the desktop app and voice talk to.

Run (from backend/): `docker compose up -d`, then `uv run task dev`.
Docs: http://127.0.0.1:8000/api/v1/docs
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src import health as readiness
from src.agents.routes import admin_router as persona_admin_router
from src.agents.routes import files_router as my_files_router
from src.agents.routes import limits_admin_router, quality_admin_router, usage_admin_router
from src.auth.routes import router as auth_router
from src.brief.routes import router as brief_router
from src.chats.channels.routes import router as channels_router
from src.chats.routes import router as chats_router
from src.connections.routes import router as connections_router
from src.connectors.routes import router as connectors_router
from src.core.config import SettingsDep, get_settings
from src.core.database import migrate, utcnow
from src.core.database.seeds import ensure_admin
from src.core.exceptions.handlers import register_exception_handlers
from src.devices.routes import router as devices_router
from src.identity.routes import admin_router as users_admin_router
from src.identity.routes import settings_router
from src.jobs.routes import router as jobs_router
from src.memories.routes import router as memories_router
from src.projects.routes import router as projects_router
from src.skills.routes import admin_router as skills_admin_router
from src.skills.routes import router as skills_router
from src.stage.routes import desktop_router, files_router
from src.stage.routes import router as stage_router
from src.voice.routes import router as voice_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(migrate)
    await ensure_admin(settings)
    from src.skills.catalog import ensure_catalog  # ready-made procedures (signed)

    try:
        await ensure_catalog(settings)
    except Exception:  # pragma: no cover - never stops the server from starting
        log.exception("procedimentos prontos")
    from src.devices import relay  # PCs connected to other instances (devices/relay.py)

    tasks = [
        asyncio.create_task(_learn_quietly(settings)),
        asyncio.create_task(relay.listen(settings)),
        asyncio.create_task(relay.heartbeat()),
    ]
    if settings.worker_enabled:  # background agents and scheduled jobs (src/jobs/queue.py)
        from src.brief import schedule as brief_schedule
        from src.jobs import queue

        tasks.append(asyncio.create_task(queue.worker(settings)))
        # the day's brief at the user's hour, and reminders (src/brief/schedule.py)
        tasks.append(asyncio.create_task(brief_schedule.loop(settings)))
        tasks.append(asyncio.create_task(_channels(settings)))
    yield
    for task in tasks:
        task.cancel()


async def _channels(settings) -> None:
    """The BAIO's mailbox, and the notices sent to the channels (src/chats/channels)."""
    from src.chats.channels import services as channels

    while True:
        await asyncio.sleep(settings.channel_tick_s)
        try:
            await channels.tick(settings)
        except Exception:  # pragma: no cover - logged, and tried again on the next tick
            logging.getLogger(__name__).exception("canais")


async def _learn_quietly(settings) -> None:
    """Procedures from requests nobody answered for a while (agents/learning.py), the
    memory of conversations gone quiet (agents/memory.py), and once a night the procedures
    repeated across runs (agents/discovery.py)."""
    from zoneinfo import ZoneInfo

    from src.agents import discovery, learning, memory

    last = None
    while True:
        await asyncio.sleep(60)
        now = utcnow()
        if discovery.due(settings, now, last):
            last = now.astimezone(ZoneInfo(settings.timezone)).date()
            try:
                await discovery.discover(settings)
            except Exception:  # pragma: no cover - logged, and tried again tomorrow
                logging.getLogger(__name__).exception("descobrir procedimentos")
        try:
            await learning.sweep(settings)
        except Exception:  # pragma: no cover - logged, and tried again in a minute
            logging.getLogger(__name__).exception("aprender procedimentos")
        try:
            await memory.idle_sweep(settings)
        except Exception:  # pragma: no cover - logged, and tried again in a minute
            logging.getLogger(__name__).exception("memória das conversas paradas")


settings = get_settings()
app = FastAPI(
    title=settings.name,
    description="Assistente virtual interno do Banco BAI (Docs/PRD.md).",
    version="0.1.0",
    openapi_url=f"{settings.api_prefix}/openapi.json",
    docs_url=f"{settings.api_prefix}/docs",
    lifespan=lifespan,
)
register_exception_handlers(app)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

for router in [
    auth_router,
    chats_router,
    channels_router,
    projects_router,
    memories_router,
    settings_router,
    brief_router,
    skills_router,
    skills_admin_router,
    users_admin_router,
    usage_admin_router,
    quality_admin_router,
    persona_admin_router,
    limits_admin_router,
    my_files_router,
    voice_router,
    devices_router,
    connections_router,
    connectors_router,
    jobs_router,
    stage_router,
    files_router,
    desktop_router,
]:
    app.include_router(router, prefix=settings.api_prefix)


@app.get("/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
async def ready(settings: SettingsDep) -> JSONResponse:
    """Database, migrations, provider keys, worker and relay (src/health.py)."""
    report = await readiness.ready(settings)
    return JSONResponse(report, status_code=200 if report["ok"] else 503)
