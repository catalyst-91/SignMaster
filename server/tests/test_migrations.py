def test_upgrade_downgrade_upgrade(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import current_revision, downgrade, migrate, reset_engine
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate()
    assert current_revision() == _head()
    downgrade("base")
    assert current_revision() is None
    migrate()
    assert current_revision() == _head()
    reset_engine()
    reset_settings()



def _head():
    from alembic.script import ScriptDirectory
    from signmaster.db import alembic_config
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def test_models_match_migrations(tmp_path, monkeypatch):
    """Autogenerate must produce no diff: every model change needs a migration."""
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import get_engine, migrate, reset_engine
    from signmaster.models import Base
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate()
    with get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    reset_engine()
    reset_settings()
    assert diff == []


def test_existing_single_sign_on_accounts_carry_over(tmp_path, monkeypatch):
    """0016 copies each user's single sign-on subject into the new identities table."""
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    import sqlalchemy as sa
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import get_engine, migrate, reset_engine
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate("0015")
    with get_engine().begin() as conn:
        conn.execute(sa.text("INSERT INTO organizations (id, name, created_at) VALUES (1, 'x', '2026-01-01 00:00:00')"))
        conn.execute(sa.text("INSERT INTO users (org_id, username, display_name, email, password_hash, role, is_active, "
                             "must_change_password, failed_logins, all_sites, created_at, sso_subject) VALUES "
                             "(1, 'pat', 'Pat', 'pat@example.com', 'x', 'editor', 1, 0, 0, 1, '2026-01-01 00:00:00', 'https://idp|abc')"))
    migrate()
    from sqlalchemy.orm import Session
    from signmaster.models import UserIdentity
    with Session(get_engine()) as db:
        ident = db.scalars(sa.select(UserIdentity)).one()
        assert ident.subject == "https://idp|abc" and ident.provider == "work" and ident.created_at.tzinfo is not None
    reset_engine()
    reset_settings()
