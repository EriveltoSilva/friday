import datetime as dt
import uuid

from sqlalchemy import ForeignKey, Index, String, Text, false, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.agents.enums import Channel, RunStatus
from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class Persona(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Who the agent is and the organisation's rules. Versioned: editing makes a new
    version; exactly one is active (the equivalent of OpenClaw/Hermes' SOUL.md)."""

    __tablename__ = "tbl_personas"

    version: Mapped[int] = mapped_column(unique=True)
    content: Mapped[str] = mapped_column(Text)
    rules: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="SET NULL")
    )


class AgentRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One answer of the agent in a conversation: at most one running per conversation."""

    __tablename__ = "tbl_agent_runs"
    __table_args__ = (
        # one run at a time per conversation, enforced by the database itself
        Index(
            "uq_tbl_agent_runs_running_chat",
            "chat_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default=RunStatus.RUNNING)
    model: Mapped[str] = mapped_column(String(64))
    steps: Mapped[int] = mapped_column(default=0)
    tokens: Mapped[int] = mapped_column(default=0)
    cancel_requested: Mapped[bool] = mapped_column(default=False, server_default=false())
    error: Mapped[str | None] = mapped_column(Text)
    # while WAITING: what is needed to carry on (text so far, the tool steps, the pending call)
    state: Mapped[dict] = mapped_column(JSONB, default=dict)
    started_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[dt.datetime | None] = mapped_column()
    # it may teach a procedure (agents/learning.py): {"status", "input", "used", "message_id"}
    learn: Mapped[dict | None] = mapped_column(JSONB)


class ToolCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Every tool the agent ran or asked to run: who, what, when, the result and whether
    the user confirmed it. Text and voice alike."""

    __tablename__ = "tbl_tool_calls"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_agent_runs.id", ondelete="SET NULL"), index=True
    )
    channel: Mapped[str] = mapped_column(String(8), default=Channel.TEXT)
    tool_name: Mapped[str] = mapped_column(String(64))
    risk: Mapped[str] = mapped_column(String(16))
    arguments: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16))
    needs_confirmation: Mapped[bool] = mapped_column(default=False, server_default=false())
    confirmed_at: Mapped[dt.datetime | None] = mapped_column()
    duration_ms: Mapped[int | None] = mapped_column()

    # how often a user ran a tool lately (agents/rates.py)
    __table_args__ = (Index("ix_tbl_tool_calls_rate", "user_id", "tool_name", "created_at"),)


class ToolLimit(TimestampMixin, Base):
    """A user's own limit for a tool, per minute and per hour (0: no limit), set by the
    administrator; "*" is their limit for the tools without one. Only what was changed is
    here: the rest comes from the settings (agents/rates.py)."""

    __tablename__ = "tbl_tool_limits"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), primary_key=True
    )
    tool_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    per_minute: Mapped[int] = mapped_column()
    per_hour: Mapped[int] = mapped_column()


class ProviderLimit(TimestampMixin, Base):
    """A provider ("gemini") or one model ("gemini:gemini-3.8-flash") that can't be used
    until a moment: out of quota or credit, overloaded, its key refused, gone, or down.
    In the database so every worker skips it (agents/limits.py)."""

    __tablename__ = "tbl_provider_limits"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    until: Mapped[dt.datetime] = mapped_column()
