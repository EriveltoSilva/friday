"""The database: one PostgreSQL, used through SQLAlchemy's async API.

    Base, UUIDPrimaryKeyMixin, TimestampMixin   what every model inherits
    get_db / DbSession                          one session per request (FastAPI dependency)
    get_sessionmaker()                          a session outside a request (background work)
    migrate()                                   bring the schema up to date (Alembic, at start-up)

After changing a model: `uv run alembic revision --autogenerate -m "what changed"`.
"""

import datetime as dt
import re
import uuid
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from alembic import command
from alembic.config import Config
from fastapi import Depends
from sqlalchemy import DateTime, func
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.core.config import get_settings

ALEMBIC_DIR = Path(__file__).resolve().parents[3] / "alembic"


class Base(DeclarativeBase):
    type_annotation_map = {dt.datetime: DateTime(timezone=True)}  # noqa: RUF012


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow, server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(
        default=utcnow, server_default=func.now(), onupdate=utcnow
    )


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with get_sessionmaker()() as db:
        yield db


DbSession = Annotated[AsyncSession, Depends(get_db)]


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    return cfg


def migrate() -> None:
    """Bring the database schema up to date (sync: run it in a thread from async code)."""
    command.upgrade(alembic_config(), "head")


def any_word_query(text: str) -> str | None:
    """A Postgres tsquery matching any of the words of `text` ("orçamento | 2027"), or None.

    Only word characters go in, so it never has tsquery syntax errors.
    """
    words = list(dict.fromkeys(w.lower() for w in re.findall(r"\w{2,}", text)))[:12]
    return " | ".join(words) or None
