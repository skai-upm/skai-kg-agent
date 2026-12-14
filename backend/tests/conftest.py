"""Test fixtures. Uses in-memory SQLite by default; set TEST_DATABASE_URL to run against Postgres."""
import os
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import clock, db as dbmod
from app.config import Settings
from app.db import Base, init_engine
from app.main import create_app
from app.models import ROLE_ADMIN, ROLE_USER
from app.services.users import create_user

ADMIN_EMAIL = "admin@example.org"
ADMIN_PW = "bootstrap-password-123"
PW = "correct horse battery"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=os.environ.get("TEST_DATABASE_URL", "sqlite://"),
        secrets_encryption_key=Fernet.generate_key().decode(),
        session_secret="s" * 40,
        mcp_token="m" * 40,
        bootstrap_admin_email=ADMIN_EMAIL,
        bootstrap_admin_password=ADMIN_PW,
        cookie_secure=False,
        data_dir=tmp_path / "data",
    )


@pytest.fixture
def engine(settings):
    dbmod.dispose_engine()
    eng = init_engine(settings.database_url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    dbmod.dispose_engine()


@pytest.fixture
def app(settings, engine):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db(engine):
    s = dbmod.SessionLocal()
    yield s
    s.close()


class FrozenClock:
    def __init__(self):
        self.t = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def frozen(monkeypatch):
    fc = FrozenClock()
    monkeypatch.setattr(clock, "now", fc)
    return fc


def make_user(db, email="user@example.org", role=ROLE_USER, must_change=False, password=PW, name="User"):
    u = create_user(db, email=email, display_name=name, password=password, role=role,
                    must_change_password=must_change)
    db.commit()
    return u


def login(client: TestClient, email: str, password: str = PW) -> TestClient:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return client


@pytest.fixture
def admin_client(app, db):
    """Client signed in as an active admin with no pending password change."""
    make_user(db, email="root@example.org", role=ROLE_ADMIN, name="Root")
    with TestClient(app) as c:
        yield login(c, "root@example.org")


@pytest.fixture
def user_client(app, db):
    make_user(db, email="user@example.org")
    with TestClient(app) as c:
        yield login(c, "user@example.org")
