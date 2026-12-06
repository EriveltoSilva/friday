"""Is this BAIO ready to work? `/health` only says the process is alive; this says why it
would fail a request.

    GET /health/ready     200 when every check passes, 503 otherwise (same body)
    uv run task doctor    the same checks from the console: JSON, exit code 1 on a failure

    database      SELECT 1
    migrations    the database is at the code's alembic head
    models        at least one provider key (which ones, never their values)
    worker        no queued job overdue; in the server, also tick() ran lately
    relay         in the server: LISTEN for the PCs on other processes is on

The console runs in another process: it cannot see the server's worker heartbeat or its
relay, so those parts say so instead of failing.
"""

import asyncio
import datetime as dt
import json
import sys

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text

from src.core.config import Settings, get_settings
from src.core.database import alembic_config, get_sessionmaker, utcnow
from src.jobs.enums import JobStatus
from src.jobs.models import Job

OVERDUE = dt.timedelta(minutes=5)  # a queued job waiting longer: nobody is taking jobs
CHECKS = ("database", "migrations", "models", "worker", "relay")


def _heads() -> set[str]:
    return set(ScriptDirectory.from_config(alembic_config()).get_heads())


async def _database(db) -> dict:
    await db.execute(text("SELECT 1"))
    return {"ok": True}


async def _migrations(db) -> dict:
    conn = await db.connection()
    current = set(await conn.run_sync(lambda c: MigrationContext.configure(c).get_current_heads()))
    head = await asyncio.to_thread(_heads)
    if current == head:
        return {"ok": True, "revision": ", ".join(sorted(head))}
    return {
        "ok": False,
        "detail": "migrações por aplicar: uv run task migrate",
        "current": sorted(current),
        "head": sorted(head),
    }


def _models(settings: Settings) -> dict:
    keys = [
        name
        for name, value in (
            ("gemini", settings.gemini_api_key),
            ("deepseek", settings.deepseek_api_key),
        )
        if value and value.get_secret_value()
    ]
    if keys:
        return {"ok": True, "providers": keys}
    return {
        "ok": False,
        "detail": "sem chave de nenhum fornecedor (GEMINI_API_KEY ou DEEPSEEK_API_KEY)",
    }


async def _worker(db, settings: Settings, here: bool) -> dict:
    late = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.status == JobStatus.QUEUED, Job.run_after < utcnow() - OVERDUE)
    )
    out: dict = {"ok": not late, "overdue": late}
    if late:
        out["detail"] = f"{late} trabalho(s) à espera há mais de {OVERDUE.seconds // 60} min"
    if not here:
        out["heartbeat"] = "noutro processo: só o servidor o vê"
    elif settings.worker_enabled:
        from src.jobs import queue

        seen = queue.last_tick
        limit = dt.timedelta(seconds=max(60, settings.worker_poll_s * 5))
        if seen is None or utcnow() - seen > limit:
            out["ok"] = False
            out["detail"] = "o worker deste processo não bate há algum tempo"
        out["heartbeat"] = seen.isoformat() if seen else None
    else:
        out["heartbeat"] = "desligado neste processo (BAIO_WORKER_ENABLED)"
    return out


def _relay(here: bool) -> dict:
    if not here:
        return {"ok": True, "detail": "noutro processo: só o servidor o vê"}
    from src.devices import relay

    if relay.listening:
        return {"ok": True}
    return {"ok": False, "detail": "não está a ouvir os PCs ligados a outros processos"}


async def ready(settings: Settings, here: bool = True) -> dict:
    """Every check, each {ok, ...}; `here`: in the server's process (False: the console)."""
    checks: dict[str, dict] = {"models": _models(settings), "relay": _relay(here)}
    try:
        async with get_sessionmaker()() as db:
            checks["database"] = await _database(db)
            checks["migrations"] = await _migrations(db)
            checks["worker"] = await _worker(db, settings, here)
    except Exception as e:  # no database: what needs it fails with the reason
        reason = f"sem ligação à base de dados ({type(e).__name__})"
        for name in ("database", "migrations", "worker"):
            checks.setdefault(name, {"ok": False, "detail": reason})
    ordered = {name: checks[name] for name in CHECKS}
    return {"ok": all(c["ok"] for c in ordered.values()), "checks": ordered}


def main() -> int:  # pragma: no cover - the console around ready()
    report = asyncio.run(ready(get_settings(), here=False))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
