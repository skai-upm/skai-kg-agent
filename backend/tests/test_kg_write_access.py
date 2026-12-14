"""Explicit acceptance of a write-capable GraphDB account (allow-write-capable-graphdb-account 2.2/2.3)."""
import pytest

from app.models import KG_OK, KG_UNSAFE, WriteAttempt
from app.services.kg_resync import resync_once
from app.services.platform import get_platform
from app.services.repositories import available_repositories

from .fake_graphdb import FakeGraphDB

BASE = "http://graphdb.test:7200"
ADMIN = {"base_url": BASE, "username": "admin", "password": "admin-pass"}


@pytest.fixture
def fake(app):
    f = FakeGraphDB()
    app.state.kg_transport = f.transport()
    return f


def _put(client, **body):
    return client.put("/api/admin/kg-endpoint", json=body)


def test_refusal_offers_acceptance(admin_client, fake):
    r = _put(admin_client, **ADMIN)
    d = r.json()["detail"]
    assert r.status_code == 400 and d["code"] == "write_access_refused" and d["can_accept"] is True
    assert d["writable_repositories"] == ["projects", "people"]
    assert admin_client.get("/api/admin/kg-endpoint").json()["configured"] is False


def test_accepting_saves_a_usable_endpoint_and_audits(admin_client, fake, db):
    r = _put(admin_client, **ADMIN, accept_write_access=True)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and {x["id"] for x in body["repositories"] if x["available"]} == {"projects", "people"}
    wa = body["write_access"]
    assert wa["accepted_by"] == "root@example.org" and wa["accepted_at"]
    assert sorted(wa["repositories"]) == ["people", "projects"]
    db.expire_all()
    assert {r.id for r in available_repositories(db)} == {"projects", "people"}
    audit = admin_client.get("/api/admin/audit").json()
    entry = next(a for a in audit if a["action"] == "kg.write_access_accepted")
    assert entry["details"]["username"] == "admin"
    assert sorted(entry["details"]["writable_repositories"]) == ["people", "projects"]
    assert "admin-pass" not in str(audit)
    st = admin_client.get("/api/status").json()["admin"]
    assert st["kg_write_accepted"] is True and sorted(st["kg_writable_repositories"]) == ["people", "projects"]


def test_unsecured_endpoint_accepted_without_credentials(admin_client, fake):
    fake.security_enabled = False
    assert _put(admin_client, base_url=BASE).json()["detail"]["code"] == "write_access_refused"
    r = _put(admin_client, base_url=BASE, accept_write_access=True)
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["write_access"] is not None


def test_resave_same_url_and_user_keeps_acceptance(admin_client, fake):
    _put(admin_client, **ADMIN, accept_write_access=True)
    r = _put(admin_client, base_url=BASE, username="admin")  # stored password kept, no flag
    assert r.status_code == 200 and r.json()["write_access"] is not None


def test_changed_username_or_url_needs_new_acceptance(admin_client, fake):
    fake.users["writer2"] = ("w2", {"projects": True, "people": True})
    _put(admin_client, **ADMIN, accept_write_access=True)
    r = _put(admin_client, base_url=BASE, username="writer2", password="w2")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "write_access_refused"
    r = _put(admin_client, base_url="http://graphdb2.test:7200", username="admin", password="admin-pass")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "write_access_refused"
    # The saved, accepted endpoint is untouched.
    ep = admin_client.get("/api/admin/kg-endpoint").json()
    assert ep["username"] == "admin" and ep["base_url"] == BASE and ep["write_access"] is not None


def test_background_check_does_not_block_an_accepted_endpoint(admin_client, app, fake, db):
    _put(admin_client, **ADMIN, accept_write_access=True)
    fake.repos.append("extra")
    fake.users["admin"] = ("admin-pass", {"projects": True, "people": True, "extra": True})
    assert resync_once(app.state.secrets, fake.transport()) == "ok"
    db.expire_all()
    ps = get_platform(db)
    assert ps.kg_status == KG_OK and sorted(ps.kg_writable_repos) == ["extra", "people", "projects"]
    assert "accepted by root@example.org" in ps.kg_status_reason


def test_acceptance_cleared_when_account_becomes_read_only(admin_client, app, fake, db):
    _put(admin_client, **ADMIN, accept_write_access=True)
    fake.users["admin"] = ("admin-pass", {"projects": False, "people": False})  # e.g. security enabled
    resync_once(app.state.secrets, fake.transport())
    db.expire_all()
    ps = get_platform(db)
    assert ps.kg_status == KG_OK and ps.kg_write_accepted_for is None and ps.kg_status_reason is None
    assert admin_client.get("/api/admin/kg-endpoint").json()["write_access"] is None
    # If it can write again later, it is blocked: the old acceptance is gone.
    fake.users["admin"] = ("admin-pass", {"projects": True, "people": True})
    resync_once(app.state.secrets, fake.transport())
    db.expire_all()
    assert get_platform(db).kg_status == KG_UNSAFE and available_repositories(db) == []


def test_non_accepted_account_gaining_write_is_still_blocked(admin_client, app, fake, db):
    _put(admin_client, base_url=BASE, username="reader", password="reader-pass")
    fake.users["reader"] = ("reader-pass", {"projects": True, "people": False})
    resync_once(app.state.secrets, fake.transport())
    db.expire_all()
    assert get_platform(db).kg_status == KG_UNSAFE and available_repositories(db) == []
    # The admin can then accept it explicitly.
    r = _put(admin_client, base_url=BASE, username="reader", accept_write_access=True)
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_write_access_and_attempts_admin_only(user_client, fake):
    assert user_client.put("/api/admin/kg-endpoint", json={**ADMIN, "accept_write_access": True}).status_code == 403
    assert user_client.get("/api/admin/write-attempts").status_code == 403
    assert "admin" not in user_client.get("/api/status").json()


def test_write_attempts_listed_newest_first(admin_client, db):
    for i in range(3):
        db.add(WriteAttempt(user_email="ana@example.org", tool="sparql_query", repository="projects",
                            query=f"DELETE WHERE {{ ?s ?p {i} }}"))
        db.commit()
    rows = admin_client.get("/api/admin/write-attempts").json()
    assert [r["query"] for r in rows] == [f"DELETE WHERE {{ ?s ?p {i} }}" for i in (2, 1, 0)]
    assert rows[0]["user_email"] == "ana@example.org" and rows[0]["repository"] == "projects"
