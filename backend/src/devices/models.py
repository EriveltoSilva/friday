"""The user's PCs that the BAIO may act on: paired once with a 6-digit code, then
connected (WS /devices/connect) whenever the desktop app runs."""

import datetime as dt
import uuid

from sqlalchemy import ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class Device(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_devices"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(20))
    # sha256 of the device's secret: the secret itself is only ever on the PC
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    last_seen_at: Mapped[dt.datetime | None]
    revoked_at: Mapped[dt.datetime | None]
    # the server process its connection is on (devices/relay.py), while connected
    instance: Mapped[str | None] = mapped_column(String(32), index=True)
    # the agents for complex tasks installed on it (Claude Code, Codex), told on connecting
    engines: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")


class DevicePairing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A code the user asked for, waiting for a PC to say it (10 minutes, a few tries)."""

    __tablename__ = "tbl_device_pairings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[dt.datetime]
    attempts: Mapped[int] = mapped_column(default=0)  # wrong codes said for this user
    used_at: Mapped[dt.datetime | None]
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_devices.id", ondelete="SET NULL")
    )


class DeviceMessage(Base):
    """A message for one server process (devices/relay.py): a command for a PC connected
    there, its progress or its result. Read once and deleted; NOTIFY only wakes it."""

    __tablename__ = "tbl_device_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    instance: Mapped[str] = mapped_column(String(32), index=True)
    body: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow, server_default=func.now())
