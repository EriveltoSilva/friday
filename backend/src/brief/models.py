"""The day's brief, kept one per user and day, and the reminders."""

import datetime as dt
import uuid

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DailyBrief(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """What mattered in one user's day, by sections (each item with its origin), as written
    and as said. Asking again the same day gives this one; "atualiza" makes it again.
    `kind`: the morning's (day) or the end of the day's (evening: done, for tomorrow)."""

    __tablename__ = "tbl_daily_briefs"
    __table_args__ = (
        UniqueConstraint("user_id", "day", "kind", name="uq_tbl_daily_briefs_user_day_kind"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_users.id", ondelete="CASCADE"))
    day: Mapped[dt.date] = mapped_column(Date)  # in the user's timezone
    kind: Mapped[str] = mapped_column(String(16), default="day", server_default="day")
    status: Mapped[str] = mapped_column(String(16), default="ready")  # making | ready
    sections: Mapped[list] = mapped_column(JSONB, default=list)  # [{key, title, items, error}]
    text: Mapped[str] = mapped_column(Text, default="")  # written (markdown)
    spoken: Mapped[str] = mapped_column(Text, default="")  # said: no lists, no links
    model: Mapped[str] = mapped_column(String(64), default="")  # "" = written without a model


class Reminder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """remind_me: a note at a time, lighter than a scheduled job (no agent runs)."""

    __tablename__ = "tbl_reminders"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL")
    )
    text: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[dt.datetime] = mapped_column(index=True)
    done_at: Mapped[dt.datetime | None] = mapped_column()  # told the user (or cancelled)
    cancelled: Mapped[bool] = mapped_column(default=False)
