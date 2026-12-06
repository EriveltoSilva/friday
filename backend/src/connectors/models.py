"""The user's accounts in other services (Microsoft 365, Google, and the personal ones),
what was read from them, and the personal index over it. Everything per user, never
shared; the credentials sealed (core/security.py); "apagar tudo" removes the account and
everything read from it (cascade)."""

import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin

EMBEDDING_DIM = 768  # the same as the memory's (gemini-embedding-001 at 768)


class ConnectorAccount(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One connected account: its credentials (OAuth tokens or a key), sealed."""

    __tablename__ = "tbl_connector_accounts"
    __table_args__ = (UniqueConstraint("user_id", "connector"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    connector: Mapped[str] = mapped_column(String(32))  # microsoft, google, imap, notion...
    label: Mapped[str] = mapped_column(String(200), default="")  # the account's email or name
    secret: Mapped[str] = mapped_column(Text)  # sealed JSON: tokens, or the key
    scopes: Mapped[list] = mapped_column(JSONB, default=list)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)  # host, feeds, what to read...
    enabled: Mapped[bool] = mapped_column(default=True)
    last_error: Mapped[str | None] = mapped_column(Text)  # "liga de novo", said to the user


class ConnectorSync(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The progress of reading one source of an account (mail, calendar...): where it
    stopped (cursor: a delta link, a page, a history id), so a batch resumes there."""

    __tablename__ = "tbl_connector_sync"
    __table_args__ = (UniqueConstraint("account_id", "source"),)

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_connector_accounts.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(24))  # mail | calendar | tasks | files | ...
    cursor: Mapped[str | None] = mapped_column(Text)
    paging: Mapped[bool] = mapped_column(default=False)  # the cursor is mid-way (more to read)
    last_sync: Mapped[dt.datetime | None] = mapped_column()  # the last complete read
    last_error: Mapped[str | None] = mapped_column(Text)
    items: Mapped[int] = mapped_column(default=0)


class ConnectorItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One thing read: an email, a meeting, a task, a file, a contact, a message. Kept
    once (account, source, ref); read again only when its content changed (sha256)."""

    __tablename__ = "tbl_connector_items"
    __table_args__ = (
        UniqueConstraint("account_id", "source", "ref"),
        Index("ix_tbl_connector_items_user_kind_at", "user_id", "kind", "at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tbl_users.id", ondelete="CASCADE"))
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_connector_accounts.id", ondelete="CASCADE")
    )
    source: Mapped[str] = mapped_column(String(24))
    ref: Mapped[str] = mapped_column(String(400))  # its id in the service
    kind: Mapped[str] = mapped_column(String(16))  # email | event | task | file | contact | ...
    title: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    who: Mapped[str] = mapped_column(String(200), default="")  # from, organiser, author
    people: Mapped[list] = mapped_column(JSONB, default=list)  # to, attendees
    at: Mapped[dt.datetime | None] = mapped_column()  # received, starts, due, modified
    ends_at: Mapped[dt.datetime | None] = mapped_column()
    url: Mapped[str] = mapped_column(String(1000), default="")
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    important: Mapped[bool] = mapped_column(default=False)
    done: Mapped[bool] = mapped_column(default=False)  # read, completed, answered
    sha256: Mapped[str] = mapped_column(String(64), default="")


class ConnectorChunk(UUIDPrimaryKeyMixin, Base):
    """A piece of an item for the search: its text (tsvector) and its embedding."""

    __tablename__ = "tbl_connector_chunks"
    __table_args__ = (
        Index(
            "ix_tbl_connector_chunks_text",
            text("to_tsvector('portuguese', content)"),
            postgresql_using="gin",
        ),
        Index(
            "ix_tbl_connector_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_connector_items.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tbl_users.id", ondelete="CASCADE"), index=True
    )
    idx: Mapped[int] = mapped_column(default=0)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
