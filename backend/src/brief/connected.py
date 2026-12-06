"""What the connected accounts (src/connectors) bring to the brief: today's agenda, the
inbox (unread, important first), the open tasks; tomorrow's meetings and tasks for the
end of the day. Only from accounts that are on; nothing when none is connected. A public
holiday today or tomorrow (brief/holidays.py) heads the agenda.

    today(ctx)    -> {"agenda": [...], "inbox": [...], "tasks": [...]}   BriefItems
    tomorrow(ctx) -> [...]   tomorrow's meetings and tasks due, first first
"""

import datetime as dt

from src.brief.schemas import BriefAction, BriefItem
from src.brief.sources import BriefContext
from src.connectors import assistant
from src.connectors.models import ConnectorItem
from src.core.database import get_sessionmaker

MAX = {"agenda": 12, "inbox": 8, "tasks": 8}


def _item(ctx: BriefContext, i: ConnectorItem, when: str = "") -> BriefItem:
    meta = i.meta or {}
    if i.kind == "event":
        detail = " · ".join(b for b in (meta.get("location", ""), ", ".join(i.people[:5])) if b)
    else:
        detail = " ".join((i.body or "").split())[:200]
    return BriefItem(
        id=f"data:{i.id}",
        title=i.title,
        when=when or ctx.local(i.at),
        who=i.who if i.kind == "email" else "",
        detail=detail,
        important=i.important,
        action=BriefAction(kind="open_url", label="Abrir", target=i.url) if i.url else None,
    )


async def holidays(ctx: BriefContext, country: str) -> list[BriefItem]:
    """Today or tomorrow a public holiday: said at the top of the agenda."""
    from src.brief import holidays as days

    out = []
    for offset, said in ((0, "hoje"), (1, "amanhã")):
        name = await days.on(ctx.day + dt.timedelta(days=offset), country)
        if name:
            out.append(BriefItem(id=f"holiday:{offset}", title=f"Feriado: {name}", when=said))
    return out


async def today(ctx: BriefContext) -> dict[str, list[BriefItem]]:
    async with get_sessionmaker()() as db:
        events = await assistant.agenda(db, ctx.user_id, ctx.tz, ctx.day)
        mails = await assistant.inbox(db, ctx.user_id, "unread", limit=30)
        todo = await assistant.tasks(db, ctx.user_id)
    mails.sort(key=lambda m: not m.important)  # the important first, each by newest
    end = dt.datetime.combine(ctx.day + dt.timedelta(days=1), dt.time(), ctx.tz)
    due = [t for t in todo if t.at is None or t.at < end]  # due by today (or no date)
    return {
        "agenda": await holidays(ctx, ctx.prefs.country)
        + [_item(ctx, e) for e in events][: MAX["agenda"]],
        "inbox": [_item(ctx, m) for m in mails][: MAX["inbox"]],
        "tasks": [_item(ctx, t, "atrasada" if _late(ctx, t) else "") for t in due][: MAX["tasks"]],
    }


async def feeds(ctx: BriefContext, limit: int = 5) -> list[BriefItem]:
    """The last day's stories from the feeds the user connected (RSS, Hacker News)."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
    async with get_sessionmaker()() as db:
        found = await assistant.latest(db, ctx.user_id, "news", since, limit)
    return [
        BriefItem(
            id=f"data:{i.id}",
            title=i.title,
            who=i.who,
            when=ctx.local(i.at),
            action=BriefAction(kind="open_url", label="Abrir", target=i.url) if i.url else None,
        )
        for i in found
    ]


def _late(ctx: BriefContext, t: ConnectorItem) -> bool:
    return bool(t.at and t.at.astimezone(ctx.tz).date() < ctx.day)


async def tomorrow(ctx: BriefContext) -> list[BriefItem]:
    day = ctx.day + dt.timedelta(days=1)
    async with get_sessionmaker()() as db:
        events = await assistant.agenda(db, ctx.user_id, ctx.tz, day)
        todo = await assistant.tasks(db, ctx.user_id)
    out = [_item(ctx, e, f"amanhã {e.at.astimezone(ctx.tz):%H:%M}") for e in events if e.at]
    out += [_item(ctx, t, "amanhã") for t in todo if t.at and t.at.astimezone(ctx.tz).date() == day]
    return out
