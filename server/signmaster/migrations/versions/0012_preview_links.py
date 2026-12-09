"""private preview links for checking a layout before it goes up

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preview_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("layout_id", sa.Integer(), sa.ForeignKey("layouts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("created_by", sa.String(200), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
        sa.Column("expires_at", signmaster.models.TZDateTime(), nullable=False),
        sa.Column("revoked_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("last_viewed_at", signmaster.models.TZDateTime(), nullable=True),
        sa.Column("feedback", sa.JSON(), nullable=False),
    )
    op.create_index("ix_preview_links_token_hash", "preview_links", ["token_hash"], unique=True)
    op.create_index("ix_preview_links_layout_id", "preview_links", ["layout_id"])


def downgrade() -> None:
    op.drop_index("ix_preview_links_layout_id", "preview_links")
    op.drop_index("ix_preview_links_token_hash", "preview_links")
    op.drop_table("preview_links")
