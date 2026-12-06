"""tool limits per user

Revision ID: 7ae3f856eb36
Revises: c8d2ca2a111b
Create Date: 2026-12-06 16:10:32.446234
"""

import sqlalchemy as sa
from alembic import op

revision = "7ae3f856eb36"
down_revision = "c8d2ca2a111b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # the limits are now each user's own (the defaults are in the settings): the table is
    # made again, keyed by user and tool; the global rows it may have held don't carry over
    op.drop_table("tbl_tool_limits")
    op.create_table(
        "tbl_tool_limits",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("per_minute", sa.Integer(), nullable=False),
        sa.Column("per_hour", sa.Integer(), nullable=False),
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
        sa.ForeignKeyConstraint(["user_id"], ["tbl_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "tool_name"),
    )


def downgrade() -> None:
    op.drop_table("tbl_tool_limits")
    op.create_table(
        "tbl_tool_limits",
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("per_minute", sa.Integer(), nullable=False),
        sa.Column("per_hour", sa.Integer(), nullable=False),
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
        sa.PrimaryKeyConstraint("tool_name"),
    )
