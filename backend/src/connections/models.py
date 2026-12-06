"""The apps and services a user connected through their MCP servers (Linear, Notion,
GitHub...): remote servers only (https), each with its key sealed (core/security.py)."""

import uuid

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class McpConnection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_mcp_connections"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(40))  # "linear", "notion"...
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str | None] = mapped_column(Text)  # the Authorization header, sealed
    enabled: Mapped[bool] = mapped_column(default=True)
    # the tools seen last time (name, description, read_only), triaged
    tools: Mapped[list] = mapped_column(JSONB, default=list)
    last_error: Mapped[str | None] = mapped_column(Text)
