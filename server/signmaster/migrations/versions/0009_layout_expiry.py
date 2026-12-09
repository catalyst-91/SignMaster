"""layouts can expire, like media

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("layouts") as b:
        b.add_column(sa.Column("expires_at", signmaster.models.TZDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("layouts") as b:
        b.drop_column("expires_at")
