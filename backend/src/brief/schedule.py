"""What happens on its own (started in main.lifespan, where the worker runs):

the day's brief at the user's hour and days: made, kept, and a notification
reminders that are due: a notification (the web, the desktop and the voice tell it)

tick(settings)   once; loop(settings) calls it every POLL_S
"""

import asyncio
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from src.brief import services
from src.brief.repositories import BriefRepository, ReminderRepository, users_with_brief
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.identity.schemas import SettingsResponse
from src.jobs.models import Notification

log = logging.getLogger(__name__)
POLL_S = 30
AT_ONCE = 4  # briefs made side by side


def due(prefs, server_tz: str, now: dt.datetime) -> dt.date | None:
    """The day whose brief is due now for these settings, or None."""
    local = now.astimezone(ZoneInfo(prefs.timezone or server_tz))
    hour, minute = (int(x) for x in prefs.at.split(":"))
    if local.weekday() in prefs.days and (local.hour, local.minute) >= (hour, minute):
        return local.date()
    return None


async def remind() -> int:
    async with get_sessionmaker()() as db:
        reminders = await ReminderRepository(db).due()
        for r in reminders:
            db.add(
                Notification(
                    user_id=r.user_id, title=f"Lembrete: {r.text}"[:200], chat_id=r.chat_id
                )
            )
            r.done_at = utcnow()
        await db.commit()
    return len(reminders)


async def _make(settings: Settings, user_id, gate: asyncio.Semaphore) -> None:
    async with gate:
        try:
            brief = await services.make_for(settings, user_id)
        except Exception:
            log.exception("resumo do dia agendado")
            return
    count = sum(len(s.items) for s in brief.sections)
    async with get_sessionmaker()() as db:
        db.add(
            Notification(
                user_id=user_id,
                title="O teu resumo do dia está pronto",
                body=f"{count} pontos. Abre «O meu dia», ou pede «briefing».",
            )
        )
        await db.commit()


async def briefs(settings: Settings, now: dt.datetime | None = None) -> int:
    now = now or utcnow()
    claimed = []
    async with get_sessionmaker()() as db:
        for user_id, data in await users_with_brief(db):
            prefs = SettingsResponse.model_validate(data).brief
            day = due(prefs, settings.timezone, now)
            if day and await BriefRepository(db).claim(user_id, day):
                claimed.append(user_id)
        await db.commit()
    gate = asyncio.Semaphore(AT_ONCE)
    await asyncio.gather(*(_make(settings, u, gate) for u in claimed))
    return len(claimed)


async def tick(settings: Settings) -> None:
    await remind()
    await briefs(settings)


async def loop(settings: Settings) -> None:  # pragma: no cover - the loop around tick()
    while True:
        try:
            await tick(settings)
        except Exception:
            log.exception("resumo e lembretes")
        await asyncio.sleep(POLL_S)
