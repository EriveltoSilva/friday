import uuid

from sqlalchemy import ForeignKey, String, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin
from src.identity.enums import UserRole


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_users"

    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # the work email: what SSO will match accounts on
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default=UserRole.USER)
    # where they work (the admin's Uso tab and budgets group by it); "" when not set
    department: Mapped[str] = mapped_column(String(128), default="", server_default="")
    # off = can't log in, and tokens already given stop working
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class UserSettings(TimestampMixin, Base):
    """A user's preferences (voice mode, wake word, learning skills...), one row per user.

    `data` holds only what the user changed; identity/schemas.py `Settings` fills in the
    defaults, so a new preference needs no migration.
    """

    __tablename__ = "tbl_user_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
