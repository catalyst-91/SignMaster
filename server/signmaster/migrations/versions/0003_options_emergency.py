"""player/site options and emergency broadcasts

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa
import signmaster.models

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("players") as b:
        b.add_column(sa.Column("options", sa.JSON(), nullable=False, server_default="{}"))
    with op.batch_alter_table("sites") as b:
        b.add_column(sa.Column("options", sa.JSON(), nullable=False, server_default="{}"))
    op.create_table(
        "emergency_broadcasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("target_ids", sa.JSON(), nullable=False),
        sa.Column("style", sa.JSON(), nullable=False),
        sa.Column("starts_at", signmaster.models.TZDateTime(), nullable=False),
        sa.Column("ends_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("cleared_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("emergency_broadcasts")
    with op.batch_alter_table("sites") as b:
        b.drop_column("options")
    with op.batch_alter_table("players") as b:
        b.drop_column("options")
