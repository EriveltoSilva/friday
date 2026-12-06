"""The work queue (tbl_jobs), the background agents, and the notifications."""

import datetime as dt
import uuid

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow
from src.jobs.enums import AgentStatus, JobStatus


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One piece of work for the worker; claimed with FOR UPDATE SKIP LOCKED (jobs/queue.py)."""

    __tablename__ = "tbl_jobs"
    __table_args__ = (Index("ix_tbl_jobs_status_run_after", "status", "run_after"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # JobKind
    ref_id: Mapped[uuid.UUID] = mapped_column()  # the agent or the scheduled job
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default=JobStatus.QUEUED)
    run_after: Mapped[dt.datetime] = mapped_column(default=utcnow)
    started_at: Mapped[dt.datetime | None] = mapped_column()
    ended_at: Mapped[dt.datetime | None] = mapped_column()
    error: Mapped[str | None] = mapped_column(Text)


class BackgroundAgent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Work the BAIO does in the background: its own hidden conversation (the runs and the
    audit), its own folder (workspace agents/<id>), a report at the end."""

    __tablename__ = "tbl_background_agents"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    # where it was asked from: its news goes there
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL"), index=True
    )
    work_chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_chats.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # jobs/crew.py
    title: Mapped[str] = mapped_column(String(120))
    brief: Mapped[str] = mapped_column(Text)  # all it knows: the user's words and the brief
    model: Mapped[str | None] = mapped_column(String(64))
    effort: Mapped[str] = mapped_column(String(8), default="medium")
    area: Mapped[str] = mapped_column(String(80))  # its folder; a reviewer works in the other's
    review: Mapped[bool] = mapped_column(default=False)  # a reviewer checks it before delivery
    parent_id: Mapped[uuid.UUID | None] = mapped_column(  # the agent a reviewer checks
        ForeignKey("tbl_background_agents.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(16), default=AgentStatus.QUEUED)
    progress: Mapped[str] = mapped_column(String(200), default="")
    report: Mapped[str] = mapped_column(Text, default="")
    files: Mapped[list] = mapped_column(JSONB, default=list)
    pending: Mapped[dict | None] = mapped_column(JSONB)  # {tool_call_id, label} while waiting
    notes: Mapped[list] = mapped_column(JSONB, default=list)  # tell_agent, not yet read
    news: Mapped[str] = mapped_column(Text, default="")  # to post in the chat, at a calm moment
    steps: Mapped[int] = mapped_column(default=0)
    tokens: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[dt.datetime | None] = mapped_column()


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Something the BAIO did while the user was away: an agent, a scheduled job."""

    __tablename__ = "tbl_notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL")
    )
    read_at: Mapped[dt.datetime | None] = mapped_column()
    # agent | job | reminder | brief | meeting | email | ...: what it is about
    kind: Mapped[str] = mapped_column(String(16), default="", server_default="")
    ref: Mapped[str] = mapped_column(String(80), default="", server_default="")  # its origin


class ScheduledJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Work at set times (jobs/schedule.py): each run is a background agent with `prompt`."""

    __tablename__ = "tbl_scheduled_jobs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(120))
    prompt: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))  # the agent that does it (jobs/crew.py)
    # {"every": once|hour|day|weekday|week|month, "at": "HH:MM", "day": weekday 0-6 or 1-31}
    repeat: Mapped[dict] = mapped_column(JSONB)
    next_run_at: Mapped[dt.datetime | None] = mapped_column(index=True)
    paused: Mapped[bool] = mapped_column(default=False)
    last_run_at: Mapped[dt.datetime | None] = mapped_column()
    last_agent_id: Mapped[uuid.UUID | None] = mapped_column()  # its status and error: the last run
