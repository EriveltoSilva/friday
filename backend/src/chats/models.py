import datetime as dt
import uuid

from sqlalchemy import (
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class Chat(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_chats"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tbl_projects.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="Nova conversa")
    # Context management: the oldest `summarized` messages are folded into
    # `summary`, which the model gets instead of them (agents/context.py).
    summary: Mapped[str] = mapped_column(Text, default="")
    summarized: Mapped[int] = mapped_column(default=0)
    pinned: Mapped[bool] = mapped_column(default=False, server_default=false())
    # the model chosen for this conversation (None: the default, agents.providers.model_name)
    model: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default="chat", server_default="chat")  # | intro
    # messages (by seq) already seen by the memory pass made when the conversation went quiet
    memory_seq: Mapped[int] = mapped_column(default=0, server_default="0")
    # Moves only when messages arrive (the list is "most recent first"), not on a
    # rename or a pin; so, unlike the mixin's, it has no onupdate.
    updated_at: Mapped[dt.datetime] = mapped_column(
        default=utcnow, server_default=func.now(), index=True
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="chat",
        order_by="Message.seq",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Message(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "tbl_messages"
    __table_args__ = (
        UniqueConstraint("chat_id", "seq"),
        # full-text search over what was said (search_history)
        Index(
            "ix_tbl_messages_content_fts",
            text("to_tsvector('portuguese', content)"),
            postgresql_using="gin",
        ),
    )

    chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_chats.id", ondelete="CASCADE"), index=True
    )
    # 0, 1, 2... within the chat: the order. Unique, so two answers can't race.
    seq: Mapped[int] = mapped_column()
    role: Mapped[str] = mapped_column(String(16))  # MessageRole
    content: Mapped[str] = mapped_column(Text)
    # web pages the answer was grounded on: [{"title", "url"}]
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    # said in a voice conversation (its transcription), not typed
    voice: Mapped[bool] = mapped_column(default=False, server_default=false())
    # answers only: which model wrote it, tokens it cost, how long it took
    model: Mapped[str | None] = mapped_column(String(64))
    tokens: Mapped[int | None] = mapped_column()
    ms: Mapped[int | None] = mapped_column()
    # the tools used to write it: [{"name", "status", "label"}] (the full record: tbl_tool_calls)
    tool_calls: Mapped[list] = mapped_column(JSONB, default=list)
    rating: Mapped[int | None] = mapped_column(SmallInteger)  # 👍 1, 👎 -1 (an answer)

    chat: Mapped[Chat] = relationship(back_populates="messages")
