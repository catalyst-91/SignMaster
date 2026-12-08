"""encrypt integration credentials and webhook secrets at rest

Revision ID: 0004
Revises: 0003
"""
import json

from alembic import op
import sqlalchemy as sa

from signmaster import secretbox

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _load(value):
    if value is None or isinstance(value, dict):
        return value
    return json.loads(value)


def _rewrite(conv_config, conv_secret) -> None:
    bind = op.get_bind()
    for row in bind.execute(sa.text("SELECT id, config FROM data_sources")).fetchall():
        cfg = _load(row.config)
        new = conv_config(cfg)
        if new != cfg:
            bind.execute(sa.text("UPDATE data_sources SET config = :c WHERE id = :i"), {"c": json.dumps(new), "i": row.id})
    for row in bind.execute(sa.text("SELECT id, secret FROM webhooks")).fetchall():
        new = conv_secret(row.secret)
        if new != row.secret:
            bind.execute(sa.text("UPDATE webhooks SET secret = :s WHERE id = :i"), {"s": new, "i": row.id})


def upgrade() -> None:
    # Encrypted values are longer than the plain secret; PostgreSQL enforces the length.
    with op.batch_alter_table("webhooks") as b:
        b.alter_column("secret", type_=sa.String(512), existing_type=sa.String(128), existing_nullable=False)
    _rewrite(secretbox.encrypt_config, lambda v: secretbox.encrypt(v) if v else v)


def downgrade() -> None:
    def dec(v):
        try:
            return secretbox.decrypt(v)
        except secretbox.SecretKeyError:
            return v

    def dec_cfg(cfg):
        if not isinstance(cfg, dict):
            return cfg
        return {k: (dec(v) if k in secretbox.SECRET_KEYS else v) for k, v in cfg.items()}

    _rewrite(dec_cfg, dec)
    with op.batch_alter_table("webhooks") as b:
        b.alter_column("secret", type_=sa.String(128), existing_type=sa.String(512), existing_nullable=False)
