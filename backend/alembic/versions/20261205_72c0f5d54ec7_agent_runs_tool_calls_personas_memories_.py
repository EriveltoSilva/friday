"""agent runs, tool calls, personas, memories, model per chat

pgvector for the memories; full-text indexes (Portuguese) for search_history and for
memories saved without an embedding.

Revision ID: 72c0f5d54ec7
Revises: 491010b8f378
Create Date: 2026-12-05 17:51:27.346377
"""

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "72c0f5d54ec7"
down_revision = "491010b8f378"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "tbl_personas",
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("rules", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["tbl_users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version"),
    )
    op.create_table(
        "tbl_agent_runs",
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("steps", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column(
            "cancel_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["chat_id"], ["tbl_chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["tbl_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tbl_agent_runs_chat_id"), "tbl_agent_runs", ["chat_id"], unique=False)
    op.create_index(
        "uq_tbl_agent_runs_running_chat",
        "tbl_agent_runs",
        ["chat_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_table(
        "tbl_tool_calls",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.String(length=8), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("risk", sa.String(length=16), nullable=False),
        sa.Column("arguments", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "needs_confirmation", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["chat_id"], ["tbl_chats.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["tbl_agent_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["tbl_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tbl_tool_calls_chat_id"), "tbl_tool_calls", ["chat_id"], unique=False)
    op.create_index(op.f("ix_tbl_tool_calls_run_id"), "tbl_tool_calls", ["run_id"], unique=False)
    op.create_index(op.f("ix_tbl_tool_calls_user_id"), "tbl_tool_calls", ["user_id"], unique=False)
    op.create_table(
        "tbl_user_memories",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=768), nullable=True),
        sa.Column("source_message_id", sa.Uuid(), nullable=True),
        sa.Column("confidence", sa.Double(), nullable=False),
        sa.Column("pinned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["source_message_id"], ["tbl_messages.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["tbl_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_tbl_user_memories_user_id"), "tbl_user_memories", ["user_id"], unique=False
    )
    op.add_column("tbl_chats", sa.Column("model", sa.String(length=64), nullable=True))
    op.add_column(
        "tbl_messages",
        sa.Column(
            "tool_calls",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.alter_column("tbl_messages", "tool_calls", server_default=None)
    op.execute(
        "CREATE INDEX ix_tbl_messages_content_fts ON tbl_messages "
        "USING gin (to_tsvector('portuguese', content))"
    )
    op.execute(
        "CREATE INDEX ix_tbl_user_memories_content_fts ON tbl_user_memories "
        "USING gin (to_tsvector('portuguese', content))"
    )
    op.execute(
        "CREATE INDEX ix_tbl_user_memories_embedding ON tbl_user_memories "
        "USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_tbl_messages_content_fts")
    op.drop_column("tbl_messages", "tool_calls")
    op.drop_column("tbl_chats", "model")
    op.drop_index(op.f("ix_tbl_user_memories_user_id"), table_name="tbl_user_memories")
    op.drop_table("tbl_user_memories")
    op.drop_index(op.f("ix_tbl_tool_calls_user_id"), table_name="tbl_tool_calls")
    op.drop_index(op.f("ix_tbl_tool_calls_run_id"), table_name="tbl_tool_calls")
    op.drop_index(op.f("ix_tbl_tool_calls_chat_id"), table_name="tbl_tool_calls")
    op.drop_table("tbl_tool_calls")
    op.drop_index(
        "uq_tbl_agent_runs_running_chat",
        table_name="tbl_agent_runs",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_index(op.f("ix_tbl_agent_runs_chat_id"), table_name="tbl_agent_runs")
    op.drop_table("tbl_agent_runs")
    op.drop_table("tbl_personas")
