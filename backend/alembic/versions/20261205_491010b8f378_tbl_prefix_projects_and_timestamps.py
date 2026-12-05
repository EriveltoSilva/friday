"""tbl prefix, projects and timestamps

The tables take the tbl_ prefix (renamed, data kept), users and messages get
updated_at, and conversations can belong to a project.

Revision ID: 491010b8f378
Revises: e6aeeb809541
Create Date: 2026-12-05 18:10:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "491010b8f378"
down_revision = "e6aeeb809541"
branch_labels = None
depends_on = None

TABLES = ["users", "chats", "messages"]
INDEXES = [
    ("users", "email"),
    ("users", "username"),
    ("chats", "updated_at"),
    ("chats", "user_id"),
    ("messages", "chat_id"),
]
# what Postgres names them in a new table: renamed too, so old and new databases match
CONSTRAINTS = [
    ("users", "users_pkey"),
    ("chats", "chats_pkey"),
    ("chats", "chats_user_id_fkey"),
    ("messages", "messages_pkey"),
    ("messages", "messages_chat_id_fkey"),
    ("messages", "messages_chat_id_seq_key"),
]


def _rename(prefix_from: str, prefix_to: str) -> None:
    for table in TABLES:
        op.rename_table(f"{prefix_from}{table}", f"{prefix_to}{table}")
    for table, column in INDEXES:
        op.execute(
            f"ALTER INDEX ix_{prefix_from}{table}_{column} RENAME TO ix_{prefix_to}{table}_{column}"
        )
    for table, name in CONSTRAINTS:
        op.execute(
            f"ALTER TABLE {prefix_to}{table} "
            f"RENAME CONSTRAINT {prefix_from}{name} TO {prefix_to}{name}"
        )


def upgrade() -> None:
    _rename("", "tbl_")

    now = sa.text("now()")
    for table in ["tbl_users", "tbl_messages"]:
        op.add_column(
            table,
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        )

    op.create_table(
        "tbl_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["tbl_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_tbl_projects_user_id"), "tbl_projects", ["user_id"])

    op.add_column("tbl_chats", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "tbl_chats_project_id_fkey",
        "tbl_chats",
        "tbl_projects",
        ["project_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_tbl_chats_project_id"), "tbl_chats", ["project_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_tbl_chats_project_id"), table_name="tbl_chats")
    op.drop_constraint("tbl_chats_project_id_fkey", "tbl_chats", type_="foreignkey")
    op.drop_column("tbl_chats", "project_id")
    op.drop_index(op.f("ix_tbl_projects_user_id"), table_name="tbl_projects")
    op.drop_table("tbl_projects")
    for table in ["tbl_users", "tbl_messages"]:
        op.drop_column(table, "updated_at")
    _rename("tbl_", "")
