import datetime as dt
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.chats.enums import MessageRole
from src.chats.models import Message
from src.core.database import utcnow
from src.jobs.enums import ACTIVE, JobStatus
from src.jobs.models import BackgroundAgent, Job, Notification, ScheduledJob


class AgentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_owned(self, agent_id: uuid.UUID, user_id: uuid.UUID) -> BackgroundAgent | None:
        agent = await self.db.get(BackgroundAgent, agent_id)
        return agent if agent and agent.user_id == user_id else None

    async def mine(
        self, user_id: uuid.UUID, chat_id: uuid.UUID | None = None, limit: int = 30
    ) -> list[BackgroundAgent]:
        query = select(BackgroundAgent).where(BackgroundAgent.user_id == user_id)
        if chat_id:
            query = query.where(BackgroundAgent.chat_id == chat_id)
        query = query.order_by(BackgroundAgent.created_at.desc()).limit(limit)
        return list((await self.db.scalars(query)).all())

    async def active_count(self, user_id: uuid.UUID) -> int:
        return await self.db.scalar(
            select(func.count()).where(
                BackgroundAgent.user_id == user_id,
                BackgroundAgent.status.in_(ACTIVE),
                BackgroundAgent.parent_id.is_(None),
            )
        )  # type: ignore[return-value]

    async def with_news(self) -> list[BackgroundAgent]:
        query = select(BackgroundAgent).where(BackgroundAgent.news != "").limit(50)
        return list((await self.db.scalars(query)).all())


class JobRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    def add(self, job: Job) -> None:
        self.db.add(job)

    async def claim(self, limit: int) -> list[Job]:
        """Queued jobs that are due, locked so no other worker takes them."""
        query = (
            select(Job)
            .where(Job.status == JobStatus.QUEUED, Job.run_after <= utcnow())
            .order_by(Job.run_after)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list((await self.db.scalars(query)).all())

    async def stale(self, before: dt.datetime) -> list[Job]:
        query = select(Job).where(Job.status == JobStatus.RUNNING, Job.started_at < before)
        return list((await self.db.scalars(query.with_for_update(skip_locked=True))).all())


class NotificationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def mine(self, user_id: uuid.UUID, limit: int = 30) -> list[Notification]:
        query = (
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        return list((await self.db.scalars(query)).all())

    async def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID | None) -> None:
        query = update(Notification).where(
            Notification.user_id == user_id, Notification.read_at.is_(None)
        )
        if notification_id:
            query = query.where(Notification.id == notification_id)
        await self.db.execute(query.values(read_at=utcnow()))


class ScheduleRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_owned(self, job_id: uuid.UUID, user_id: uuid.UUID) -> ScheduledJob | None:
        job = await self.db.get(ScheduledJob, job_id)
        return job if job and job.user_id == user_id else None

    async def mine(self, user_id: uuid.UUID) -> list[ScheduledJob]:
        query = select(ScheduledJob).where(ScheduledJob.user_id == user_id)
        return list((await self.db.scalars(query.order_by(ScheduledJob.created_at))).all())

    async def due(self) -> list[ScheduledJob]:
        query = (
            select(ScheduledJob)
            .where(
                ScheduledJob.paused.is_(False),
                ScheduledJob.next_run_at.is_not(None),
                ScheduledJob.next_run_at <= utcnow(),
            )
            .limit(20)
            .with_for_update(skip_locked=True)
        )
        return list((await self.db.scalars(query)).all())


async def last_user_words(db: AsyncSession, chat_id: uuid.UUID | None) -> str:
    if not chat_id:
        return ""
    query = (
        select(Message.content)
        .where(Message.chat_id == chat_id, Message.role == MessageRole.USER)
        .order_by(Message.seq.desc())
        .limit(1)
    )
    return (await db.scalar(query)) or ""


async def morning(
    db: AsyncSession, user_id: uuid.UUID, start: dt.datetime, end: dt.datetime
) -> tuple[list[str], list[str]]:
    """For the morning brief: unread notifications, and scheduled jobs that run today."""
    unread = [
        n.title for n in await NotificationRepository(db).mine(user_id, 10) if n.read_at is None
    ]
    today = [
        j.title
        for j in await ScheduleRepository(db).mine(user_id)
        if not j.paused and j.next_run_at and start <= j.next_run_at < end
    ]
    return unread[:5], today[:5]
