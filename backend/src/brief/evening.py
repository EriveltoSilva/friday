"""The end of the day (the evening brief): what got done today, what moves to tomorrow,
and the first thing tomorrow. The same facts as the morning's, read from the other side.

    collect(ctx) -> list[BriefSection]   done, tomorrow, first (only those with something)

The agenda and the tasks join from the work connectors (src/connectors) through
`extra`: tomorrow's first meeting is the first thing tomorrow, when there is one.
"""

import datetime as dt

from sqlalchemy import select

from src.brief.activity import activity
from src.brief.models import Reminder
from src.brief.schemas import BriefItem, BriefSection
from src.brief.sources import BriefContext, _open, _timed
from src.core.database import get_sessionmaker

TITLES = {
    "done": "Feito hoje",
    "tomorrow": "Fica para amanhã",
    "first": "A primeira coisa de amanhã",
}


async def _facts(ctx: BriefContext):
    start = dt.datetime.combine(ctx.day, dt.time(), ctx.tz)
    async with get_sessionmaker()() as db:
        act = await activity(db, ctx.user_id)
        told = (
            await db.scalars(
                select(Reminder).where(
                    Reminder.user_id == ctx.user_id,
                    Reminder.done_at >= start,
                    Reminder.cancelled.is_(False),
                )
            )
        ).all()
    return act, list(told)


def _tomorrow(ctx: BriefContext, at: dt.datetime | None) -> bool:
    return at is not None and at.astimezone(ctx.tz).date() == ctx.day + dt.timedelta(days=1)


def _when(ctx: BriefContext, at: dt.datetime | None) -> str:
    return f"amanhã {at.astimezone(ctx.tz):%H:%M}" if at else ""


async def collect(ctx: BriefContext, extra: list[BriefItem] | None = None) -> list[BriefSection]:
    """`extra`: tomorrow's items from the connectors (meetings, tasks due), first first."""
    found, error = await _timed(_facts(ctx), "a atividade do dia")
    if found is None:
        return [BriefSection(key="done", title=TITLES["done"], error=error)]
    act, told = found
    done = [
        BriefItem(
            id=a.id,
            title=f"«{a.title}» terminou" if a.kind == "agent" else a.title,
            when=ctx.local(a.at),
            detail=a.detail,
            action=_open(a),
        )
        for a in act.recent
        if ctx.today(a.at)
    ]
    done += [
        BriefItem(id=f"reminder:{r.id}", title=f"Lembrete: {r.text}", when=ctx.local(r.due_at))
        for r in told
    ]
    later = [
        BriefItem(
            id=a.id,
            title=a.title if a.kind != "agent" else f"O agente «{a.title}» espera pelo teu sim",
            detail=a.detail if a.kind == "agent" else "",
            important=True,
            action=_open(a),
        )
        for a in act.waiting
    ]
    later += [
        BriefItem(id=a.id, title=f"O agente «{a.title}» falhou", detail=a.detail, action=_open(a))
        for a in act.errors
        if ctx.today(a.at)
    ]
    tomorrow = [
        BriefItem(id=u.id, title=u.title, when=_when(ctx, u.at), action=_open(u))
        for u in act.upcoming
        if _tomorrow(ctx, u.at)
    ]
    tomorrow = sorted([*(extra or []), *tomorrow], key=lambda i: i.when or "amanhã 99")
    later += tomorrow[1:]
    sections = []
    for key, items in (("done", done), ("tomorrow", later), ("first", tomorrow[:1])):
        if items:
            sections.append(BriefSection(key=key, title=TITLES[key], items=items))
    return sections
