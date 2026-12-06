"""What happens on its own (started in main.lifespan, where the worker runs):

the day's brief at the user's hour and days: made, kept, and a notification
the end of the day (evening brief), the same, at its own hour
alerts during the day (alerts.py): a meeting soon, an important email
reminders that are due: a notification (the web, the desktop and the voice tell it)

tick(settings)   once; loop(settings) calls it every POLL_S
"""

import asyncio
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from src.brief import alerts, services
from src.brief.repositories import BriefRepository, ReminderRepository, users_with_brief
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.identity.schemas import SettingsResponse
from src.jobs.models import Notification

log = logging.getLogger(__name__)
POLL_S = 30
AT_ONCE = 4  # briefs made side by side


def due(prefs, server_tz: str, now: dt.datetime, kind: str = "day") -> dt.date | None:
    """The day whose brief (or end of the day) is due now for these settings, or None."""
    on, at = (prefs.enabled, prefs.at) if kind == "day" else (prefs.evening, prefs.evening_at)
    local = now.astimezone(ZoneInfo(prefs.timezone or server_tz))
    hour, minute = (int(x) for x in at.split(":"))
    if on and local.weekday() in prefs.days and (local.hour, local.minute) >= (hour, minute):
        return local.date()
    return None


async def remind() -> int:
    async with get_sessionmaker()() as db:
        reminders = await ReminderRepository(db).due()
        for r in reminders:
            db.add(
                Notification(
                    user_id=r.user_id,
                    title=f"Lembrete: {r.text}"[:200],
                    chat_id=r.chat_id,
                    kind="reminder",
                    ref=str(r.id),
                )
            )
            r.done_at = utcnow()
        await db.commit()
    return len(reminders)


async def _make(settings: Settings, user_id, kind: str, gate: asyncio.Semaphore) -> None:
    async with gate:
        try:
            brief = await services.make_for(settings, user_id, kind)
        except Exception:
            log.exception("resumo do dia agendado")
            return
    count = sum(len(s.items) for s in brief.sections)
    title, body = (
        (
            "O teu resumo do dia está pronto",
            f"{count} pontos. Abre «O meu dia», ou pede «briefing».",
        )
        if kind == "day"
        else ("O fecho do teu dia está pronto", "O que ficou feito e o que fica para amanhã.")
    )
    async with get_sessionmaker()() as db:
        db.add(Notification(user_id=user_id, title=title, body=body, kind="brief", ref=kind))
        await db.commit()


async def briefs(settings: Settings, now: dt.datetime | None = None) -> int:
    now = now or utcnow()
    claimed = []
    async with get_sessionmaker()() as db:
        for user_id, data in await users_with_brief(db):
            prefs = SettingsResponse.model_validate(data).brief
            for kind in ("day", "evening"):
                day = due(prefs, settings.timezone, now, kind)
                if day and await BriefRepository(db).claim(user_id, day, kind):
                    claimed.append((user_id, kind))
        await db.commit()
    gate = asyncio.Semaphore(AT_ONCE)
    await asyncio.gather(*(_make(settings, u, k, gate) for u, k in claimed))
    return len(claimed)


async def tick(settings: Settings) -> None:
    await remind()
    await alerts.tick()
    await briefs(settings)


async def loop(settings: Settings) -> None:  # pragma: no cover - the loop around tick()
    while True:
        try:
            await tick(settings)
        except Exception:
            log.exception("resumo e lembretes")
        await asyncio.sleep(POLL_S)
