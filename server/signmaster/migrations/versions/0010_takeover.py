"""players can show something now, for a set time ("show this now")

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("players") as b:
        b.add_column(sa.Column("takeover", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("players") as b:
        b.drop_column("takeover")
