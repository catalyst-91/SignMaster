"""short links for QR codes that count scans per day

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "qr_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("target_url", sa.String(2000), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(200), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
    )
    op.create_index("ix_qr_links_code", "qr_links", ["code"], unique=True)
    op.create_table(
        "qr_scan_days",
        sa.Column("link_id", sa.Integer(), sa.ForeignKey("qr_links.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("qr_scan_days")
    op.drop_index("ix_qr_links_code", "qr_links")
    op.drop_table("qr_links")
