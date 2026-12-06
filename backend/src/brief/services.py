"""The day's brief: made from the sections (sources.py), put in words (compose.py), kept
one per user and day (tbl_daily_briefs). And the reminders.

    BriefService.today(user, refresh)      the stored one, or made now
    BriefService.partial(user, sections)   only some sections, not stored ("e o tempo?")
    BriefService.item(user, id)            one point in full, from its origin (brief_item)
    BriefService.remind(...)               remind_me
    make_for(settings, user_id)            what the schedule and the service both call
"""

import datetime as dt
import re
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.models import AgentRun
from src.brief import compose, connected, evening, sources
from src.brief import weather as weather_api
from src.brief.activity import activity
from src.brief.models import DailyBrief, Reminder
from src.brief.repositories import BriefRepository, ReminderRepository
from src.brief.schemas import (
    ActivityResponse,
    BriefResponse,
    BriefSection,
    BriefSummary,
    ReminderResponse,
)
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession, get_sessionmaker, utcnow
from src.core.exceptions import BadRequestException, NotFoundException
from src.identity.models import User
from src.identity.repositories import SettingsRepository, UserRepository
from src.identity.schemas import BriefSettings, SettingsResponse
from src.jobs.models import BackgroundAgent, ScheduledJob
from src.skills.models import SkillProposal

MAX_REMINDERS = 50
ITEM_ID = re.compile(r"^(agent|confirm|skill|job|reminder|weather|news|data):([\w-]{1,40})$")


async def prefs_of(db: AsyncSession, user_id: uuid.UUID) -> BriefSettings:
    data = await SettingsRepository(db).data(user_id)
    return SettingsResponse.model_validate(data).brief


def context(settings: Settings, user: User, prefs: BriefSettings) -> sources.BriefContext:
    tz = ZoneInfo(prefs.timezone or settings.timezone)
    name = prefs.call_me or (user.full_name.split() or [user.username])[0]
    return sources.BriefContext(settings, user.id, name, prefs, tz, dt.datetime.now(tz).date())


async def _sections(ctx: sources.BriefContext, kind: str) -> list[BriefSection]:
    if kind == "evening":
        return await evening.collect(ctx, await connected.tomorrow(ctx))
    return await sources.collect(ctx)


async def make_for(settings: Settings, user_id: uuid.UUID, kind: str = "day") -> BriefResponse:
    """Collect, write and store today's brief, or the end of the day (kind="evening")."""
    async with get_sessionmaker()() as db:
        user = await UserRepository(db).get(user_id)
        if user is None:
            raise NotFoundException("utilizador não encontrado")
        ctx = context(settings, user, await prefs_of(db, user_id))
    sections = await _sections(ctx, kind)
    now = dt.datetime.now(ctx.tz)
    text, spoken, model = await compose.write(settings, sections, ctx.name, now, kind)
    async with get_sessionmaker()() as db:
        row = await BriefRepository(db).save(
            user_id,
            ctx.day,
            kind,
            status="ready",
            sections=[s.model_dump() for s in sections],
            text=text,
            spoken=spoken if ctx.prefs.spoken else "",
            model=model,
        )
        await db.commit()
        await db.refresh(row)
        return BriefResponse.model_validate(row)


def _summary(row: DailyBrief) -> BriefSummary:
    items = sum(len(s.get("items") or []) for s in row.sections or [])
    return BriefSummary(day=row.day, status=row.status, items=items, updated_at=row.updated_at)


class BriefService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.briefs = BriefRepository(db)
        self.reminders = ReminderRepository(db)

    async def _ctx(self, user: User) -> sources.BriefContext:
        return context(self.settings, user, await prefs_of(self.db, user.id))

    async def today(self, user: User, refresh: bool = False, kind: str = "day") -> BriefResponse:
        ctx = await self._ctx(user)
        row = await self.briefs.of_day(user.id, ctx.day, kind)
        if row and row.status == "ready" and not refresh:
            return BriefResponse.model_validate(row)
        await self.db.commit()  # the request's session holds nothing while it is made
        return await make_for(self.settings, user.id, kind)

    async def partial(self, user: User, only: list[str]) -> list[BriefSection]:
        """Some sections, now, not stored: "e o tempo?", "o que está à minha espera?"."""
        ctx = await self._ctx(user)
        return await sources.collect(ctx, only)

    async def history(self, user: User) -> list[BriefSummary]:
        return [_summary(r) for r in await self.briefs.history(user.id)]

    async def of_day(self, user: User, day: dt.date) -> BriefResponse:
        row = await self.briefs.of_day(user.id, day)
        if row is None:
            raise NotFoundException("não há resumo desse dia")
        return BriefResponse.model_validate(row)

    async def activity(self, user: User) -> ActivityResponse:
        return await activity(self.db, user.id)

    async def item(self, user: User, item_id: str) -> dict:
        """One point of the brief in full, read again from where it came from."""
        m = ITEM_ID.match(item_id.strip())
        if not m:
            raise BadRequestException(
                "id de ponto desconhecido (ex.: agent:…, job:…, weather:today)"
            )
        kind, ref = m.groups()
        if kind == "weather":
            prefs = await prefs_of(self.db, user.id)
            try:
                return {"kind": kind, **(await weather_api.forecast(prefs.city, 3))}
            except weather_api.WeatherError as e:
                raise BadRequestException(str(e)) from e
        if kind == "news":
            ctx = await self._ctx(user)
            row = await self.briefs.of_day(user.id, ctx.day)
            news = [s for s in (row.sections if row else []) if s.get("key") == "news"]
            if not news:
                raise NotFoundException("as notícias de hoje ainda não foram lidas")
            return {"kind": kind, "items": news[0]["items"]}
        if kind == "data":  # an email, a meeting, a task, from a connected account
            from src.connectors import assistant, http

            try:
                found = await assistant.item(self.db, user.id, ref)
            except http.ConnectorError as e:
                raise NotFoundException(str(e)) from e
            ctx = await self._ctx(user)
            return {
                "kind": found.kind,
                **assistant.short(found, ctx.tz, 8000),
                "_nota": assistant.NOTE,
            }
        try:
            ref_id = uuid.UUID(ref)
        except ValueError as e:
            raise BadRequestException("id de ponto inválido") from e
        model = {
            "agent": BackgroundAgent,
            "confirm": AgentRun,
            "skill": SkillProposal,
            "job": ScheduledJob,
            "reminder": Reminder,
        }[kind]
        row = await self.db.get(model, ref_id)
        if row is None or row.user_id != user.id:
            raise NotFoundException("esse ponto já não existe")
        return {"kind": kind, **await self._detail(kind, row)}

    async def _detail(self, kind: str, row) -> dict:
        if kind == "agent":
            return {
                "title": row.title, "status": row.status, "progress": row.progress,
                "report": row.report[:6000], "error": row.error or "", "files": row.files,
                "waiting_for": (row.pending or {}).get("label", ""),
                "chat_id": str(row.work_chat_id), "agent_id": str(row.id),
            }  # fmt: skip
        if kind == "confirm":
            pending = (row.state or {}).get("pending") or {}
            return {
                "waiting_for": pending.get("label", ""), "status": row.status,
                "chat_id": str(row.chat_id),
                "how": "o utilizador aprova ou recusa na conversa, no cartão de confirmação",
            }  # fmt: skip
        if kind == "skill":
            return {"name": row.name, "description": row.description, "steps": row.body[:4000],
                    "status": row.status}  # fmt: skip
        if kind == "job":
            last = (
                await self.db.get(BackgroundAgent, row.last_agent_id) if row.last_agent_id else None
            )
            return {
                "title": row.title, "prompt": row.prompt[:2000], "repeat": row.repeat,
                "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
                "paused": row.paused,
                "last_run": {"status": last.status, "error": last.error or ""} if last else None,
            }  # fmt: skip
        return {
            "text": row.text, "due_at": row.due_at.isoformat(),
            "done": row.done_at is not None, "cancelled": row.cancelled,
        }  # fmt: skip

    # --- reminders ---------------------------------------------------------------------

    async def remind(
        self, user_id: uuid.UUID, chat_id: uuid.UUID | None, text: str, due_at: dt.datetime
    ) -> ReminderResponse:
        text = " ".join(text.split())[:300]
        if not text:
            raise BadRequestException("diz de que te hei de lembrar")
        if due_at <= utcnow() - dt.timedelta(minutes=1):
            raise BadRequestException("essa hora já passou")
        if await self.reminders.open_count(user_id) >= MAX_REMINDERS:
            raise BadRequestException(f"já tens {MAX_REMINDERS} lembretes por avisar")
        reminder = Reminder(user_id=user_id, chat_id=chat_id, text=text, due_at=due_at)
        self.reminders.add(reminder)
        await self.db.commit()
        await self.db.refresh(reminder)
        return ReminderResponse.model_validate(reminder)

    async def cancel_reminder(self, user_id: uuid.UUID, reminder_id: uuid.UUID) -> ReminderResponse:
        reminder = await self.reminders.get_owned(reminder_id, user_id)
        if reminder is None:
            raise NotFoundException("lembrete não encontrado")
        if reminder.done_at is None:
            reminder.cancelled, reminder.done_at = True, utcnow()
            await self.db.commit()
            await self.db.refresh(reminder)
        return ReminderResponse.model_validate(reminder)


def get_brief_service(db: DbSession, settings: SettingsDep) -> BriefService:
    return BriefService(db, settings)
