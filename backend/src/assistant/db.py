"""The database: users, their conversations and the messages in them.

PostgreSQL (docker compose up -d). The schema is managed by Alembic
(src/assistant/migrations/): `run()` in main.py brings it up to date at
start-up. After changing a model here, write the next migration:

    uv run alembic revision --autogenerate -m "what changed"
"""

import datetime as dt
import uuid
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)

from assistant.config import get_settings


class Base(DeclarativeBase):
    type_annotation_map = {dt.datetime: DateTime(timezone=True)}  # noqa: RUF012


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # the work email: what SSO will match accounts on
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="user")  # user | admin
    # off = can't log in, and tokens already given stop working
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[dt.datetime] = mapped_column(default=_now, server_default=func.now())


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="Nova conversa")
    # Context management: the oldest `summarized` messages are folded into
    # `summary`, which the model gets instead of them (see chat.py).
    summary: Mapped[str] = mapped_column(Text, default="")
    summarized: Mapped[int] = mapped_column(default=0)
    pinned: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[dt.datetime] = mapped_column(default=_now, server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(
        default=_now, server_default=func.now(), index=True
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="chat",
        order_by="Message.seq",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("chat_id", "seq"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column()  # 0, 1, 2... within the chat: the order
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    # web pages the answer was grounded on: [{"title", "url"}]
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    # said in a voice conversation (its transcription), not typed
    voice: Mapped[bool] = mapped_column(default=False, server_default=false())
    # answers only: which model wrote it, tokens it cost, how long it took
    model: Mapped[str | None] = mapped_column(String(64))
    tokens: Mapped[int | None] = mapped_column()
    ms: Mapped[int | None] = mapped_column()
    created_at: Mapped[dt.datetime] = mapped_column(default=_now, server_default=func.now())

    chat: Mapped[Chat] = relationship(back_populates="messages")


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with get_sessionmaker()() as db:
        yield db


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    return cfg


def migrate() -> None:
    """Bring the database schema up to date (at start-up)."""
    command.upgrade(alembic_config(), "head")
