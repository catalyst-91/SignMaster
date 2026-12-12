"""super admin role: existing administrators become super admins

Admins are now limited to the sites they are given and only super admins manage admins, so every
existing administrator becomes a super admin and keeps exactly the access they had.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-12 09:00:00
"""
from alembic import op


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'super_admin' WHERE role = 'admin'")


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'super_admin'")
