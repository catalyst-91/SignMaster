def test_upgrade_downgrade_upgrade(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import current_revision, downgrade, migrate, reset_engine
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate()
    assert current_revision() == "0004"
    downgrade("base")
    assert current_revision() is None
    migrate()
    assert current_revision() == "0004"
    reset_engine()
    reset_settings()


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
