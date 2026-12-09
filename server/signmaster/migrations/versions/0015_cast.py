"""screen sharing from a guest's browser, turned on per player

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("players") as b:
        b.add_column(sa.Column("cast", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("players") as b:
        b.drop_column("cast")
