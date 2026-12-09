"""two-factor sign-in and single sign-on columns

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("mfa_pending", sa.String(255), nullable=True))
        b.add_column(sa.Column("mfa_recovery", sa.JSON(), nullable=True))
        b.add_column(sa.Column("mfa_last_step", sa.Integer(), nullable=True))
        b.add_column(sa.Column("sso_subject", sa.String(255), nullable=True))
        b.create_index("ix_users_sso_subject", ["sso_subject"])


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.drop_index("ix_users_sso_subject")
        b.drop_column("sso_subject")
        b.drop_column("mfa_last_step")
        b.drop_column("mfa_recovery")
        b.drop_column("mfa_pending")
