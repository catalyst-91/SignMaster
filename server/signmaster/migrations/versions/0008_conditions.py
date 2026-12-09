"""conditions: schedules that play only while the weather, a data value, a switch or a sensor says so

Revision ID: 0008
Revises: 0007
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conditions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("state", sa.Boolean(), nullable=True),
        sa.Column("value", sa.String(300), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("hook_hash", sa.String(64), nullable=True),
        sa.Column("on_until", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("reading_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("changed_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
    )
    op.create_index("ix_conditions_hook_hash", "conditions", ["hook_hash"])
    with op.batch_alter_table("schedules") as b:
        b.add_column(sa.Column("condition_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("condition_negate", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.create_foreign_key("fk_schedules_condition_id", "conditions", ["condition_id"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    with op.batch_alter_table("schedules") as b:
        b.drop_constraint("fk_schedules_condition_id", type_="foreignkey")
        b.drop_column("condition_negate")
        b.drop_column("condition_id")
    op.drop_index("ix_conditions_hook_hash", "conditions")
    op.drop_table("conditions")
