import datetime as dt
import uuid

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.brief.models import DailyBrief, Reminder
from src.core.database import utcnow
from src.identity.models import UserSettings


class BriefRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def of_day(
        self, user_id: uuid.UUID, day: dt.date, kind: str = "day"
    ) -> DailyBrief | None:
        return await self.db.scalar(
            select(DailyBrief).where(
                DailyBrief.user_id == user_id, DailyBrief.day == day, DailyBrief.kind == kind
            )
        )

    async def history(self, user_id: uuid.UUID, limit: int = 30) -> list[DailyBrief]:
        q = (
            select(DailyBrief)
            .where(DailyBrief.user_id == user_id, DailyBrief.kind == "day")
            .order_by(DailyBrief.day.desc())
            .limit(limit)
        )
        return list((await self.db.scalars(q)).all())

    async def claim(self, user_id: uuid.UUID, day: dt.date, kind: str = "day") -> bool:
        """The day's row, made now as "making"; False when there is one already (another
        process, or the user asked first): only one makes it."""
        row = await self.db.execute(
            insert(DailyBrief)
            .values(id=uuid.uuid4(), user_id=user_id, day=day, kind=kind, status="making")
            .on_conflict_do_nothing(constraint="uq_tbl_daily_briefs_user_day_kind")
            .returning(DailyBrief.id)
        )
        return row.scalar() is not None

    async def save(
        self, user_id: uuid.UUID, day: dt.date, kind: str = "day", **values
    ) -> DailyBrief:
        row = await self.of_day(user_id, day, kind)
        if row is None:
            row = DailyBrief(user_id=user_id, day=day, kind=kind)
            self.db.add(row)
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_at = utcnow()
        await self.db.flush()
        return row


class ReminderRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    def add(self, reminder: Reminder) -> None:
        self.db.add(reminder)

    async def get_owned(self, reminder_id: uuid.UUID, user_id: uuid.UUID) -> Reminder | None:
        r = await self.db.get(Reminder, reminder_id)
        return r if r and r.user_id == user_id else None

    async def open_count(self, user_id: uuid.UUID) -> int:
        q = select(Reminder.id).where(
            Reminder.user_id == user_id, Reminder.done_at.is_(None), Reminder.cancelled.is_(False)
        )
        return len((await self.db.scalars(q)).all())

    async def due(self, limit: int = 50) -> list[Reminder]:
        q = (
            select(Reminder)
            .where(
                Reminder.due_at <= utcnow(),
                Reminder.done_at.is_(None),
                Reminder.cancelled.is_(False),
            )
            .order_by(Reminder.due_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list((await self.db.scalars(q)).all())


async def users_with_brief(db: AsyncSession) -> list[tuple[uuid.UUID, dict]]:
    """Who asked for the brief, or the end of the day, at a set time."""
    brief = UserSettings.data["brief"]
    q = select(UserSettings.user_id, UserSettings.data).where(
        or_(brief["enabled"].as_boolean().is_(True), brief["evening"].as_boolean().is_(True))
    )
    return [(row.user_id, dict(row.data)) for row in await db.execute(q)]
