"""Scheduled jobs: work at set times, done by a background agent on the server's worker
(the PC needn't be on). The result arrives like any agent's: a notification and a message
in the conversation the job was made in.

    repeat = {"every": once | hour | day | weekday | week | month,
              "at": "HH:MM" (settings.timezone), "day": 0-6 (week, Monday 0) or 1-31 (month),
              "date": "YYYY-MM-DD" (once)}
    next_run(repeat, after, tz)       the next time, or None (a "once" that passed)
    enqueue_due(settings)             on every tick: the due ones become agents
"""

import calendar
import datetime as dt
import re
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.jobs import crew
from src.jobs.models import BackgroundAgent, ScheduledJob
from src.jobs.repositories import ScheduleRepository
from src.jobs.services import JobError, create

EVERY = ("once", "hour", "day", "weekday", "week", "month")
SAY = {
    "once": "uma vez", "hour": "de hora a hora", "day": "todos os dias",
    "weekday": "nos dias úteis", "week": "todas as semanas", "month": "todos os meses",
}  # fmt: skip
WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MAX_JOBS = 20


def parse(args: dict) -> dict:
    """The repeat spec from a tool's arguments (JobError when it doesn't make sense)."""
    every = str(args.get("every", "")).strip()
    if every not in EVERY:
        raise JobError(f"every é um destes: {', '.join(EVERY)}")
    at = str(args.get("at", "") or "08:00").strip()
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
        raise JobError("at é a hora, HH:MM (ex. 08:00)")
    repeat: dict = {"every": every, "at": at.zfill(5)}
    if every in ("week", "month"):
        try:
            day = int(args.get("day", 0 if every == "week" else 1))
        except (TypeError, ValueError) as e:
            raise JobError("day é um número") from e
        if (every == "week" and not 0 <= day <= 6) or (every == "month" and not 1 <= day <= 31):
            raise JobError("day: 0 (segunda) a 6 (domingo) por semana, ou 1 a 31 por mês")
        repeat["day"] = day
    if every == "once" and args.get("date"):
        try:
            repeat["date"] = dt.date.fromisoformat(str(args["date"])).isoformat()
        except ValueError as e:
            raise JobError("date é AAAA-MM-DD") from e
    return repeat


def next_run(repeat: dict, after: dt.datetime, tz: ZoneInfo) -> dt.datetime | None:
    local = after.astimezone(tz)
    hh, mm = (int(x) for x in repeat.get("at", "08:00").split(":"))
    every = repeat["every"]
    if every == "hour":
        t = local.replace(minute=mm, second=0, microsecond=0)
        return (t if t > local else t + dt.timedelta(hours=1)).astimezone(dt.UTC)
    if every == "once":
        day = dt.date.fromisoformat(repeat["date"]) if repeat.get("date") else local.date()
        t = dt.datetime.combine(day, dt.time(hh, mm), tz)
        if t <= local and not repeat.get("date"):
            t += dt.timedelta(days=1)
        return t.astimezone(dt.UTC) if t > local else None
    if every == "month":
        year, month = local.year, local.month
        for _ in range(3):
            last = calendar.monthrange(year, month)[1]
            t = dt.datetime(year, month, min(repeat.get("day", 1), last), hh, mm, tzinfo=tz)
            if t > local:
                return t.astimezone(dt.UTC)
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    for n in range(8):  # day, weekday, week: within the next 8 days
        day = local.date() + dt.timedelta(days=n)
        t = dt.datetime.combine(day, dt.time(hh, mm), tz)
        if t <= local:
            continue
        if every == "day" or (every == "weekday" and day.weekday() < 5):
            return t.astimezone(dt.UTC)
        if every == "week" and day.weekday() == repeat.get("day", 0):
            return t.astimezone(dt.UTC)
    return None  # pragma: no cover - every spec has a time within 8 days or 3 months


def say(repeat: dict) -> str:
    every = repeat["every"]
    when = SAY[every]
    if every == "week":
        when = f"às {WEEKDAYS[repeat.get('day', 0)]}s"
    elif every == "month":
        when = f"no dia {repeat.get('day', 1)} de cada mês"
    elif every == "once" and repeat.get("date"):
        when = f"a {repeat['date']}"
    return when if every == "hour" else f"{when} às {repeat['at']}"


async def summary(db: AsyncSession, settings: Settings, job: ScheduledJob) -> dict:
    tz = ZoneInfo(settings.timezone)
    out = {
        "job": str(job.id)[:8], "title": job.title, "when": say(job.repeat),
        "paused": job.paused, "type": job.kind,
        "next_run": job.next_run_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")
        if job.next_run_at and not job.paused else None,
    }  # fmt: skip
    last = await db.get(BackgroundAgent, job.last_agent_id) if job.last_agent_id else None
    if last:
        out["last_run"] = {"status": last.status, "error": last.error, "agent": str(last.id)[:8]}
    return out


async def add(
    db: AsyncSession, settings: Settings, user_id: uuid.UUID, chat_id: uuid.UUID | None, args: dict
) -> dict:
    title = str(args.get("title", "")).strip()
    prompt = str(args.get("prompt", "")).strip()
    kind = str(args.get("type", "") or "scout")
    if not title or not prompt:
        raise JobError("diz o título e o que fazer (prompt)")
    if not crew.member(kind) or kind == "reviewer":
        raise JobError("o tipo é um dos agentes de send_agent")
    repeat = parse(args)
    repo = ScheduleRepository(db)
    if len(await repo.mine(user_id)) >= MAX_JOBS:
        raise JobError(f"já tens {MAX_JOBS} tarefas agendadas: apaga uma")
    nxt = next_run(repeat, utcnow(), ZoneInfo(settings.timezone))
    if nxt is None:
        raise JobError("essa data já passou")
    job = ScheduledJob(
        user_id=user_id, chat_id=chat_id, title=title[:120], prompt=prompt[:4000], kind=kind,
        repeat=repeat, next_run_at=nxt,
    )  # fmt: skip
    db.add(job)
    await db.commit()
    return await summary(db, settings, job)


async def find(db: AsyncSession, user_id: uuid.UUID, ref: str) -> ScheduledJob:
    ref = (ref or "").strip().lower()
    jobs = await ScheduleRepository(db).mine(user_id)
    found = [j for j in jobs if str(j.id).startswith(ref)] if ref else []
    found = found or [j for j in jobs if ref and ref in j.title.lower()]
    if len(found) != 1:
        raise JobError(
            "não encontrei essa tarefa (vê list_jobs)"
            if not found
            else "há mais do que uma: " + ", ".join(f"{str(j.id)[:8]} {j.title}" for j in found[:5])
        )
    return found[0]


async def mine(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> dict:
    jobs = await ScheduleRepository(db).mine(user_id)
    return {"jobs": [await summary(db, settings, j) for j in jobs]}


async def update(db: AsyncSession, settings: Settings, user_id: uuid.UUID, args: dict) -> dict:
    job = await find(db, user_id, str(args.get("job", "")))
    if args.get("delete"):
        await db.delete(job)
        await db.commit()
        return {"deleted": job.title}
    if args.get("title"):
        job.title = str(args["title"])[:120]
    if args.get("prompt"):
        job.prompt = str(args["prompt"])[:4000]
    if args.get("every"):
        job.repeat = parse(args)
    if "paused" in args:
        job.paused = bool(args["paused"])
    if not job.paused:
        job.next_run_at = next_run(job.repeat, utcnow(), ZoneInfo(settings.timezone))
    if args.get("run_now"):
        job.next_run_at, job.paused = utcnow(), False
    await db.commit()
    return await summary(db, settings, job)


async def enqueue_due(settings: Settings) -> int:
    """The due jobs become background agents; each gets its next time (a "once": none)."""
    started = 0
    async with get_sessionmaker()() as db:
        for job in await ScheduleRepository(db).due():
            brief = (
                f"Tarefa agendada «{job.title}» ({say(job.repeat)}). O utilizador pediu:\n"
                f"«{job.prompt}»"
            )
            agent = await create(db, settings, job.user_id, job.chat_id, job.kind, job.title, brief)
            job.last_run_at, job.last_agent_id = utcnow(), agent.id
            if job.repeat["every"] == "once":  # done: it rests (run_now can run it again)
                job.next_run_at, job.paused = None, True
            else:
                job.next_run_at = next_run(job.repeat, utcnow(), ZoneInfo(settings.timezone))
            started += 1
        await db.commit()
    return started
