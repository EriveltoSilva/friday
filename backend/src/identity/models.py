from sqlalchemy import String, true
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
    # off = can't log in, and tokens already given stop working
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
