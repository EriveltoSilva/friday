import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, String, Text, false, text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin
from src.memories.enums import MemoryCategory, MemoryTrust

EMBEDDING_DIM = 768  # gemini-embedding-001 with output_dimensionality=768


class UserMemory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A short fact about a user, that the agent gets in the next conversations."""

    __tablename__ = "tbl_user_memories"
    __table_args__ = (
        Index(
            "ix_tbl_user_memories_content_fts",
            text("to_tsvector('portuguese', content)"),
            postgresql_using="gin",
        ),
        Index(
            "ix_tbl_user_memories_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    category: Mapped[str] = mapped_column(String(16), default=MemoryCategory.OTHER)
    content: Mapped[str] = mapped_column(Text)
    # None when it was saved without GEMINI_API_KEY: found by text search instead
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    # the message it was learned from (None: written by the user)
    source_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_messages.id", ondelete="SET NULL")
    )
    confidence: Mapped[float] = mapped_column(default=1.0)
    # MemoryTrust: only trusted and auto facts reach a prompt
    trust: Mapped[str] = mapped_column(
        String(12), default=MemoryTrust.AUTO, server_default=MemoryTrust.AUTO.value
    )
    pinned: Mapped[bool] = mapped_column(default=False, server_default=false())  # always sent
    last_used_at: Mapped[dt.datetime | None] = mapped_column()
    deleted_at: Mapped[dt.datetime | None] = mapped_column()  # forgotten
