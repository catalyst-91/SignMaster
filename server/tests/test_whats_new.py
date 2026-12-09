"""What's new after an update, and the update notice for admins."""
from __future__ import annotations

from pathlib import Path

from conftest import ADMIN, login_as, make_user


def test_shipped_changelog_matches_docs():
    root = Path(__file__).resolve().parents[2]
    shipped = root / "server" / "signmaster" / "CHANGELOG.md"
    assert shipped.read_text(encoding="utf-8") == (root / "docs" / "CHANGELOG.md").read_text(encoding="utf-8"), \
        "Copy docs/CHANGELOG.md to server/signmaster/CHANGELOG.md"


def test_unseen_sections(monkeypatch, tmp_path):
    from signmaster import whatsnew
    p = tmp_path / "CHANGELOG.md"
    p.write_text("# Changelog\n\n## Unreleased\n\n- Coming soon\n\n## 1.2.0 (1 March)\n\n- **New** thing\n\n"
                 "## 1.1.0 (1 February)\n\n- Middle\n\n## 1.0.0\n\n- First\n", encoding="utf-8")
    monkeypatch.setattr(whatsnew, "CHANGELOG", p)
    whatsnew.sections.cache_clear()
    try:
        assert [s["version"] for s in whatsnew.unseen("1.0.0", "1.2.0")] == ["1.2.0", "1.1.0"]
        assert whatsnew.unseen("1.2.0", "1.2.0") == []
        assert [s["version"] for s in whatsnew.unseen(None, "1.1.0")] == ["1.1.0"]
        assert [s["version"] for s in whatsnew.unseen("1.0.0", "1.1.0+local")] == ["1.1.0"]
        assert whatsnew.sections()[0]["body"] == "- **New** thing" and whatsnew.sections()[0]["date"] == "1 March"
        assert whatsnew.release_notes("1.1.0") == "- Middle"
    finally:
        whatsnew.sections.cache_clear()


def test_whats_new_endpoint(client, admin, monkeypatch):
    import signmaster
    from signmaster import updates, whatsnew
    monkeypatch.setattr(whatsnew, "sections", lambda: [
        {"version": "9.1.0", "date": "", "body": "- Shiny"}, {"version": "9.0.0", "date": "", "body": "- Old"}])
    # a brand-new admin has already "seen" the running version
    r = admin.get("/api/v1/auth/whats-new").json()
    assert r["sections"] == [] and r["update"] is None

    # the server is updated: everyone sees what changed once
    monkeypatch.setattr(signmaster, "__version__", "9.1.0")
    from signmaster.db import SessionLocal
    from signmaster.models import User
    with SessionLocal() as db:
        for u in db.query(User):
            u.seen_version = "9.0.0"
        db.commit()
    make_user(admin, "viewer2", "viewer")
    with SessionLocal() as db:
        db.query(User).filter_by(username="viewer2").one().seen_version = "9.0.0"
        db.commit()
    assert [s["version"] for s in admin.get("/api/v1/auth/whats-new").json()["sections"]] == ["9.1.0"]
    admin.post("/api/v1/auth/whats-new/seen")
    assert admin.get("/api/v1/auth/whats-new").json()["sections"] == []

    # an update waiting: only admins hear about it
    updates.save_state(available=True, latest="9.2.0", notes="- Even shinier", html_url="https://example.com/r")
    try:
        u = admin.get("/api/v1/auth/whats-new").json()["update"]
        assert u["latest"] == "9.2.0" and u["notes"] == "- Even shinier" and u["window"] == [2, 5]
        login_as(client, "viewer2", "Passw0rdLong")
        v = client.get("/api/v1/auth/whats-new").json()
        assert v["update"] is None and [s["version"] for s in v["sections"]] == ["9.1.0"]
        login_as(client, ADMIN["username"], ADMIN["password"])
    finally:
        updates.save_state(available=False, latest=None)
