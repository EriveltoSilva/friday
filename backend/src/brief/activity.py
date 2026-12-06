"""Everything running, or that ran, on a user's behalf, in one place: the "O BAIO
trabalhou" and "À tua espera" sections of the brief, the `my_activity` tool and the
Atividade page all read this.

    activity(db, user_id)   ActivityResponse
"""

import datetime as dt
import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.enums import RunStatus
from src.agents.models import AgentRun
from src.brief.models import Reminder
from src.brief.schemas import ActivityItem, ActivityResponse
from src.core.database import utcnow
from src.jobs.enums import AgentStatus
from src.jobs.models import BackgroundAgent, ScheduledJob
from src.skills.repositories import ProposalRepository

RECENT = dt.timedelta(hours=24)
LIMIT = 20  # of each kind


async def activity(db: AsyncSession, user_id: uuid.UUID) -> ActivityResponse:
    since = utcnow() - RECENT
    agents = (
        await db.scalars(
            select(BackgroundAgent)
            .where(
                BackgroundAgent.user_id == user_id,
                or_(
                    BackgroundAgent.status.in_(
                        [AgentStatus.QUEUED, AgentStatus.RUNNING, AgentStatus.WAITING]
                    ),
                    BackgroundAgent.ended_at >= since,
                ),
            )
            .order_by(BackgroundAgent.created_at.desc())
            .limit(LIMIT * 3)
        )
    ).all()

    def agent(a: BackgroundAgent, detail: str) -> ActivityItem:
        return ActivityItem(
            id=f"agent:{a.id}",
            kind="agent",
            title=a.title,
            status=a.status,
            detail=detail[:300],
            at=a.ended_at or a.created_at,
            chat_id=a.work_chat_id,
        )

    running = [
        agent(a, a.progress)
        for a in agents
        if a.status in (AgentStatus.QUEUED, AgentStatus.RUNNING)
    ]
    waiting = [
        agent(a, (a.pending or {}).get("label", "espera pelo teu sim"))
        for a in agents
        if a.status == AgentStatus.WAITING
    ]
    recent = [agent(a, a.report[:300]) for a in agents if a.status == AgentStatus.DONE]
    errors = [agent(a, a.error or "falhou") for a in agents if a.status == AgentStatus.FAILED]

    runs = (
        await db.scalars(
            select(AgentRun)
            .where(AgentRun.user_id == user_id, AgentRun.status == RunStatus.WAITING)
            .order_by(AgentRun.created_at.desc())
            .limit(LIMIT)
        )
    ).all()
    for run in runs:
        pending = (run.state or {}).get("pending")
        if pending:
            waiting.append(
                ActivityItem(
                    id=f"confirm:{run.id}",
                    kind="confirm",
                    title=pending.get("label", "uma ação espera pelo teu sim"),
                    status="waiting",
                    at=run.created_at,
                    chat_id=run.chat_id,
                )
            )
    for p in (await ProposalRepository(db).pending(user_id))[:LIMIT]:
        waiting.append(
            ActivityItem(
                id=f"skill:{p.id}",
                kind="skill",
                title=f"Procedimento por validar: {p.name}",
                status="pending",
                detail=p.description,
                at=p.created_at,
                chat_id=p.chat_id,
            )
        )

    jobs = (
        await db.scalars(
            select(ScheduledJob)
            .where(
                ScheduledJob.user_id == user_id,
                ScheduledJob.paused.is_(False),
                ScheduledJob.next_run_at.is_not(None),
            )
            .order_by(ScheduledJob.next_run_at)
            .limit(LIMIT)
        )
    ).all()
    reminders = (
        await db.scalars(
            select(Reminder)
            .where(
                Reminder.user_id == user_id,
                Reminder.done_at.is_(None),
                Reminder.cancelled.is_(False),
            )
            .order_by(Reminder.due_at)
            .limit(LIMIT)
        )
    ).all()
    upcoming = [
        ActivityItem(
            id=f"job:{j.id}",
            kind="job",
            title=j.title,
            status="scheduled",
            at=j.next_run_at,
            chat_id=j.chat_id,
        )
        for j in jobs
    ] + [
        ActivityItem(
            id=f"reminder:{r.id}",
            kind="reminder",
            title=r.text,
            status="scheduled",
            at=r.due_at,
            chat_id=r.chat_id,
        )
        for r in reminders
    ]
    upcoming.sort(key=lambda i: i.at or utcnow())
    return ActivityResponse(
        running=running[:LIMIT],
        waiting=waiting,
        upcoming=upcoming[:LIMIT],
        recent=recent[:LIMIT],
        errors=errors[:LIMIT],
    )
