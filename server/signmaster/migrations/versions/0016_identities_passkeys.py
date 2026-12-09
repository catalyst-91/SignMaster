"""several single sign-on accounts per user, and passkeys

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

import signmaster.models
from datetime import datetime, timezone

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False, unique=True),
        sa.Column("provider", sa.String(40), nullable=False, server_default=""),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
        sa.Column("last_used_at", signmaster.models.TZDateTime(), nullable=True),
    )
    op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"])
    op.create_table(
        "passkeys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("credential_id", sa.String(400), nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transports", sa.JSON(), nullable=True),
        sa.Column("name", sa.String(80), nullable=False, server_default="Passkey"),
        sa.Column("rp_id", sa.String(255), nullable=False, server_default=""),
        sa.Column("created_at", signmaster.models.TZDateTime(), nullable=False),
        sa.Column("last_used_at", signmaster.models.TZDateTime(), nullable=True),
    )
    op.create_index("ix_passkeys_user_id", "passkeys", ["user_id"])
    # Accounts that already signed in with single sign-on keep working.
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, sso_subject, email FROM users WHERE sso_subject IS NOT NULL")).fetchall()
    for uid, subject, email in rows:
        conn.execute(sa.text("INSERT INTO user_identities (user_id, subject, provider, email, created_at) VALUES (:u, :s, 'work', :e, :t)")
                     .bindparams(sa.bindparam("t", type_=signmaster.models.TZDateTime())),
                     {"u": uid, "s": subject, "e": email, "t": datetime.now(timezone.utc)})


def downgrade() -> None:
    op.drop_index("ix_passkeys_user_id", "passkeys")
    op.drop_table("passkeys")
    op.drop_index("ix_user_identities_user_id", "user_identities")
    op.drop_table("user_identities")
