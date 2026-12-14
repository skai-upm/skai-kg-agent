import pytest
from sqlalchemy import select

from app.main import create_app
from app.models import ROLE_ADMIN, User
from app.services.bootstrap import BootstrapError
from app import cli

from .conftest import ADMIN_EMAIL, make_user


def test_first_start_creates_admin(app, db):
    admin = db.scalar(select(User).where(User.email == ADMIN_EMAIL))
    assert admin.role == ROLE_ADMIN and admin.must_change_password


def test_restart_with_existing_admin_unchanged(settings, engine, db):
    existing = make_user(db, email="boss@example.org", role=ROLE_ADMIN)
    create_app(settings)
    assert db.scalar(select(User).where(User.email == ADMIN_EMAIL)) is None
    db.refresh(existing)
    assert existing.must_change_password is False


def test_missing_bootstrap_credentials_refuses_start(settings, engine):
    settings.bootstrap_admin_email = None
    settings.bootstrap_admin_password = None
    with pytest.raises(BootstrapError):
        create_app(settings)


def test_cli_create_admin_and_reset(settings, engine, db, monkeypatch, capsys):
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("cli-admin-password-1\n"))
    assert cli.main(["create-admin", "--email", "Ops@example.org", "--password-stdin"]) == 0
    u = db.scalar(select(User).where(User.email == "ops@example.org"))
    assert u.role == ROLE_ADMIN and u.must_change_password
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("another-password-22\n"))
    assert cli.main(["reset-password", "--email", "ops@example.org", "--password-stdin"]) == 0
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("short\n"))
    assert cli.main(["reset-password", "--email", "ops@example.org", "--password-stdin"]) == 1
