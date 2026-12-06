import datetime as dt
import uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChannelIdentity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The user in another channel (Teams, Telegram, WhatsApp, email, a webhook): the same
    person, the same memory, and one conversation of the app for that channel."""

    __tablename__ = "tbl_channel_identities"
    __table_args__ = (UniqueConstraint("channel", "address"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    channel: Mapped[str] = mapped_column(String(16))
    address: Mapped[str] = mapped_column(String(200))  # the channel's id for the user
    label: Mapped[str] = mapped_column(String(200), default="")  # @name, +244..., email
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="SET NULL")
    )
    ref: Mapped[dict] = mapped_column(JSONB, default=dict)  # how to answer (Teams: serviceUrl)
    enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    notify: Mapped[bool] = mapped_column(default=True, server_default=true())  # the brief, alerts
    last_notice_at: Mapped[dt.datetime | None] = mapped_column()
    # an action waiting for a written yes: "sim <code>" (agents/policy: never irreversible)
    pending_call: Mapped[str] = mapped_column(String(40), default="", server_default="")
    pending_code: Mapped[str] = mapped_column(String(8), default="", server_default="")
    pending_until: Mapped[dt.datetime | None] = mapped_column()


class ChannelPairing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A code the user asked for in the app and sends from the other channel."""

    __tablename__ = "tbl_channel_pairings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    channel: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(8), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column()
