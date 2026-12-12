"""user invites and per-user switches

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-12 01:10:00
"""
from alembic import op
import sqlalchemy as sa
import signmaster.models


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('temp_password_expires_at', signmaster.models.TZDateTime(), nullable=True))
        b.add_column(sa.Column('turned_off', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.drop_column('turned_off')
        b.drop_column('temp_password_expires_at')
