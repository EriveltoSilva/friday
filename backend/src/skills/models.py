"""Procedures (skills): how to do something, step by step, that the agent follows when a
request fits. A skill keeps its versions (never changed once written); a proposal is
what waits for someone's yes: a procedure the agent learned, or one proposed to the
organisation."""

import datetime as dt
import uuid

from sqlalchemy import ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin
from src.skills.enums import ProposalStatus, SkillOrigin, SkillScope, SkillStatus


class Skill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_skills"
    __table_args__ = (
        Index(
            "uq_tbl_skills_personal_slug",
            "owner_user_id",
            "slug",
            unique=True,
            postgresql_where=text("scope = 'personal'"),
        ),
        Index(
            "uq_tbl_skills_org_slug", "slug", unique=True, postgresql_where=text("scope = 'org'")
        ),
    )

    scope: Mapped[str] = mapped_column(String(16), default=SkillScope.PERSONAL)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    slug: Mapped[str] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default=SkillStatus.ACTIVE)
    origin: Mapped[str] = mapped_column(String(16), default=SkillOrigin.MANUAL)
    current_version: Mapped[int] = mapped_column(default=1)
    promoted_from_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_skills.id", ondelete="SET NULL")
    )
    uses: Mapped[int] = mapped_column(default=0)
    last_used_at: Mapped[dt.datetime | None] = mapped_column()


class SkillVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One version of a skill, as written then. Organisation versions carry a signature."""

    __tablename__ = "tbl_skill_versions"
    __table_args__ = (Index("uq_tbl_skill_versions_number", "skill_id", "number", unique=True),)

    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_skills.id", ondelete="CASCADE"), index=True
    )
    number: Mapped[int] = mapped_column()
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    files: Mapped[dict] = mapped_column(JSONB, default=dict)  # path -> text (installed ones)
    required_tools: Mapped[list] = mapped_column(JSONB, default=list)
    max_risk: Mapped[str] = mapped_column(String(16), default="read")
    sha256: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str | None] = mapped_column(String(400))  # where an installed one came from
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="SET NULL")
    )
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_agent_runs.id", ondelete="SET NULL")
    )


class SkillProposal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_skill_proposals"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL"), index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_agent_runs.id", ondelete="SET NULL")
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_messages.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(16))
    target_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_skills.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    # a procedure found across runs (O9): the tool sequence it came from, never proposed twice
    signature: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default=ProposalStatus.PENDING)
    expires_at: Mapped[dt.datetime] = mapped_column()
    decided_at: Mapped[dt.datetime | None] = mapped_column()
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="SET NULL")
    )


class SkillUsage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A skill read by the agent in a run (use_skill), and how that run ended."""

    __tablename__ = "tbl_skill_usage"

    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_skills.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_users.id", ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_agent_runs.id", ondelete="SET NULL")
    )
    outcome: Mapped[str | None] = mapped_column(String(16))  # ok | error | corrected
