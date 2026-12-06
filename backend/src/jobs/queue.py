"""The worker: runs in the server's lifespan, never in a request.

On every tick (settings.worker_poll_s): forget jobs that died with their process, post
waiting news (jobs/news.py), turn due scheduled jobs into agents (jobs/schedule.py), queue
the connected accounts' sources that are due (src/connectors/sync.py), and
claim queued jobs up to settings.worker_concurrency (FOR UPDATE SKIP LOCKED: several
processes can run workers without taking the same job).
"""

import asyncio
import datetime as dt
import logging
import uuid

from src.connectors import sync as connector_sync
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.jobs import news, runner, schedule
from src.jobs.enums import ACTIVE, AgentStatus, JobKind, JobStatus
from src.jobs.models import BackgroundAgent, Job
from src.jobs.repositories import JobRepository

log = logging.getLogger(__name__)
_tasks: set[asyncio.Task] = set()
last_tick: dt.datetime | None = None  # when tick() last ran in this process


async def _run(settings: Settings, job_id: uuid.UUID, kind: str, ref_id, payload: dict) -> None:
    error = None
    try:
        if kind == JobKind.AGENT:
            await runner.run(settings, ref_id)
        elif kind == JobKind.RESUME:
            await runner.run(settings, ref_id, approve=bool(payload.get("approve")))
        elif kind == JobKind.CONNECTOR:
            await connector_sync.run(settings, ref_id)
        else:
            error = f"tipo de trabalho desconhecido: {kind}"
    except Exception as e:
        log.exception("trabalho %s", job_id)
        error = str(e)[:500] or type(e).__name__
    async with get_sessionmaker()() as db:
        job = await db.get(Job, job_id)
        if job:
            job.status = JobStatus.FAILED if error else JobStatus.DONE
            job.error, job.ended_at = error, utcnow()
            await db.commit()


async def recover(settings: Settings) -> int:
    """Jobs running far past any limit: their process died. Their agents failed."""
    before = utcnow() - dt.timedelta(seconds=settings.background_max_seconds + 300)
    async with get_sessionmaker()() as db:
        stale = await JobRepository(db).stale(before)
        for job in stale:
            job.status, job.error, job.ended_at = JobStatus.FAILED, "interrompido", utcnow()
            agent = await db.get(BackgroundAgent, job.ref_id)
            if agent and agent.status in ACTIVE:
                agent.status, agent.ended_at = AgentStatus.FAILED, utcnow()
                agent.error = "o servidor parou a meio"
                await news.failed(
                    db, agent, f"O agente «{agent.title}» parou a meio (o servidor reiniciou)."
                )
        await db.commit()
    return len(stale)


async def tick(settings: Settings, wait: bool = False) -> None:
    global last_tick
    last_tick = utcnow()  # the worker's heartbeat (src/health.py)
    await recover(settings)
    await news.deliver()
    await schedule.enqueue_due(settings)
    await connector_sync.enqueue_due(settings)
    free = settings.worker_concurrency - len(_tasks)
    if free > 0:
        async with get_sessionmaker()() as db:
            jobs = await JobRepository(db).claim(free)
            claimed = [(j.id, j.kind, j.ref_id, dict(j.payload or {})) for j in jobs]
            for job in jobs:
                job.status, job.started_at = JobStatus.RUNNING, utcnow()
            await db.commit()
        for job_id, kind, ref_id, payload in claimed:
            task = asyncio.create_task(_run(settings, job_id, kind, ref_id, payload))
            _tasks.add(task)
            task.add_done_callback(_tasks.discard)
    if wait:
        await asyncio.gather(*list(_tasks))
        await news.deliver()


async def worker(settings: Settings) -> None:  # pragma: no cover - the loop around tick()
    while True:
        try:
            await tick(settings)
        except Exception:
            log.exception("worker")
        await asyncio.sleep(settings.worker_poll_s)
