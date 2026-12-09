"""screen walls: one layout spanning several players

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "screen_walls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("cols", sa.Integer(), nullable=False),
        sa.Column("orientation", sa.String(20), nullable=False),
        sa.Column("screen_w", sa.Integer(), nullable=False),
        sa.Column("screen_h", sa.Integer(), nullable=False),
        sa.Column("bezel_h_px", sa.Integer(), nullable=False),
        sa.Column("bezel_v_px", sa.Integer(), nullable=False),
        sa.Column("tiles", sa.JSON(), nullable=False),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("player_groups.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sync_group_id", sa.Integer(), sa.ForeignKey("sync_groups.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("screen_walls")
