"""media, layouts and playlists go to Recently deleted for 30 days before they're removed

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TABLES = ("media_assets", "layouts", "playlists")


def upgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.add_column(sa.Column("deleted_at", signmaster.models.TZDateTime(), nullable=True))
            b.add_column(sa.Column("deleted_by", sa.String(200), nullable=True))


def downgrade() -> None:
    for t in TABLES:
        with op.batch_alter_table(t) as b:
            b.drop_column("deleted_by")
            b.drop_column("deleted_at")
