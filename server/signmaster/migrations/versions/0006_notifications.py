"""outbound alert channels and their delivery log

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notify_channels",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("site_ids", sa.JSON(), nullable=False),
        sa.Column("offline_minutes", sa.Integer(), nullable=False),
        sa.Column("daily_hour", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_status", sa.String(20), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_sent_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
    )
    op.create_table(
        "notify_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel_id", sa.Integer(), sa.ForeignKey("notify_channels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("key", sa.String(200), nullable=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
        sa.UniqueConstraint("channel_id", "key", name="uq_notify_log_channel_key"),
    )
    op.create_index("ix_notify_log_channel_id", "notify_log", ["channel_id"])


def downgrade() -> None:
    op.drop_index("ix_notify_log_channel_id", "notify_log")
    op.drop_table("notify_log")
    op.drop_table("notify_channels")
