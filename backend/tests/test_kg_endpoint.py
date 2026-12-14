import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.models import KG_OK, KG_UNSAFE
from app.services import kg_endpoint as kg
from app.services.kg_resync import resync_once
from app.services.platform import get_platform

from .fake_graphdb import FakeGraphDB

BASE = "http://graphdb.test:7200"


@pytest.fixture
def fake(app):
    f = FakeGraphDB()
    app.state.kg_transport = f.transport()
    return f


# ---------- 5.1 connection test ----------

def test_probe_outcomes():
    f = FakeGraphDB()
    t = f.transport()
    ok = kg.probe_endpoint(BASE, "reader", "reader-pass", transport=t)
    assert ok.outcome == kg.OK and [r.id for r in ok.repositories] == ["projects", "people"]
    assert ok.writable_repos == []
    assert kg.probe_endpoint(BASE, "admin", "admin-pass", transport=t).writable_repos == ["projects", "people"]
    assert kg.probe_endpoint(BASE, "reader", "wrong", transport=t).outcome == kg.AUTH_FAILED
    f.mode = "html"
    assert kg.probe_endpoint(BASE, "reader", "reader-pass", transport=t).outcome == kg.NOT_GRAPHDB
    f.mode = "down"
    assert kg.probe_endpoint(BASE, "reader", "reader-pass", transport=t).outcome == kg.UNREACHABLE
    assert kg.probe_endpoint("ftp://x", None, None).outcome == kg.INVALID_URL


def test_probe_timeout():
    import httpx

    def h(req):
        raise httpx.ReadTimeout("slow", request=req)

    assert kg.probe_endpoint(BASE, "u", "p", transport=httpx.MockTransport(h)).outcome == kg.UNREACHABLE


# ---------- 5.2 save / refuse / password / sync / unsafe ----------

def test_save_read_only_endpoint(admin_client, fake, db):
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE + "/", "username": "reader",
                                                         "password": "reader-pass"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and body["password_set"] is True and body["base_url"] == BASE
    assert {x["id"]: x["available"] for x in body["repositories"]} == {"people": True, "projects": True}
    assert "reader-pass" not in r.text and "reader-pass" not in admin_client.get("/api/admin/kg-endpoint").text
    raw = db.execute(text("select kg_password_ciphertext from platform_settings")).scalar()
    assert raw and "reader-pass" not in raw


def test_writable_account_refused_without_override(admin_client, fake, db):
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "admin",
                                                         "password": "admin-pass"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "write_access_refused"
    assert "read-only" in r.json()["detail"]["message"]
    assert admin_client.get("/api/admin/kg-endpoint").json()["configured"] is False


def test_unsecured_endpoint_refused(admin_client, fake):
    fake.security_enabled = False  # GraphDB security off: anyone can write
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE})
    assert r.json()["detail"]["code"] == "write_access_refused"
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    assert r.json()["detail"]["code"] == "write_access_refused"


def test_unverifiable_permissions_refused(admin_client, fake):
    fake.authorities_endpoint = False
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    assert r.json()["detail"]["code"] == "write_access_refused"
    assert "Could not verify" in r.json()["detail"]["message"]


def test_writable_from_authorities():
    ids = ["a", "b"]
    assert kg.writable_from_authorities(["ROLE_USER", "READ_REPO_a"], ids) == []
    assert kg.writable_from_authorities(["WRITE_REPO_b"], ids) == ["b"]
    assert kg.writable_from_authorities(["WRITE_REPO_*"], ids) == ids
    assert kg.writable_from_authorities(["ROLE_REPO_MANAGER"], ids) == ids
    assert kg.writable_from_authorities(["ROLE_ADMIN"], ids) == ids


@pytest.mark.parametrize("password,mode,code", [("wrong", "ok", "auth_failed"), ("reader-pass", "down", "unreachable"),
                                                ("reader-pass", "html", "not_graphdb")])
def test_failed_test_saves_nothing(admin_client, fake, password, mode, code):
    fake.mode = mode
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": password})
    assert r.json()["detail"]["code"] == code
    assert admin_client.get("/api/admin/kg-endpoint").json()["configured"] is False


def test_keep_stored_password_when_omitted(admin_client, fake):
    admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader"})
    assert r.status_code == 200 and r.json()["password_set"] is True


def test_sync_new_and_missing_repositories(admin_client, fake, db):
    admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    fake.repos = ["projects", "funding"]
    fake.users["reader"] = ("reader-pass", {"projects": False, "funding": False})
    r = admin_client.post("/api/admin/kg-endpoint/test").json()
    assert r["outcome"] == "ok" and r["repository_count"] == 2
    repos = {x["id"]: x for x in r["endpoint"]["repositories"]}
    assert repos["funding"]["available"] is True and repos["funding"]["display_name"] == "funding"
    assert repos["people"]["present"] is False and repos["people"]["available"] is False


def test_background_resync_marks_unsafe_and_withholds_repositories(admin_client, app, fake, db, settings):
    admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    hdr = {"Authorization": "Bearer " + "m" * 40}
    with TestClient(app) as c:
        assert len(c.get("/internal/kg-config", headers=hdr).json()["repositories"]) == 2
    fake.users["reader"] = ("reader-pass", {"projects": True, "people": False})  # gained write access
    assert resync_once(app.state.secrets, fake.transport()) == "ok"
    db.expire_all()
    ps = get_platform(db)
    assert ps.kg_status == KG_UNSAFE and "projects" in ps.kg_status_reason
    with TestClient(app) as c:
        cfg = c.get("/internal/kg-config", headers=hdr).json()
        assert cfg["status"] == "unsafe" and cfg["repositories"] == []
    # Background checks never clear 'unsafe', even after the permission is removed again...
    fake.users["reader"] = ("reader-pass", {"projects": False, "people": False})
    resync_once(app.state.secrets, fake.transport())
    db.expire_all()
    assert get_platform(db).kg_status == KG_UNSAFE
    # ...but an explicit admin test that passes read-only does.
    assert admin_client.post("/api/admin/kg-endpoint/test").json()["endpoint"]["status"] == "ok"


def test_resync_unreachable_keeps_state(admin_client, app, fake, db):
    admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    fake.mode = "down"
    resync_once(app.state.secrets, fake.transport())
    db.expire_all()
    ps = get_platform(db)
    assert ps.kg_status == KG_OK and ps.kg_status_reason


# ---------- 5.3 repositories + internal config ----------

def test_exclusion_hides_from_users_and_internal_config(admin_client, user_client, app, fake):
    admin_client.put("/api/admin/kg-endpoint", json={"base_url": BASE, "username": "reader", "password": "reader-pass"})
    r = admin_client.patch("/api/admin/kg-repositories/people", json={"excluded": True})
    assert r.json()["available"] is False
    admin_client.patch("/api/admin/kg-repositories/projects",
                       json={"display_name": "Research projects", "description": "EU-funded projects"})
    assert user_client.get("/api/repositories").json() == [
        {"id": "projects", "display_name": "Research projects", "description": "EU-funded projects"}]
    with TestClient(app) as c:
        cfg = c.get("/internal/kg-config", headers={"Authorization": "Bearer " + "m" * 40}).json()
    assert [x["id"] for x in cfg["repositories"]] == ["projects"]
    assert cfg["password"] == "reader-pass" and cfg["username"] == "reader"
    actions = [a["action"] for a in admin_client.get("/api/admin/audit").json()]
    assert actions[:3] == ["kg.repository", "kg.repository", "kg.endpoint"]


def test_internal_config_requires_token(app):
    with TestClient(app) as c:
        assert c.get("/internal/kg-config").status_code == 401
        assert c.get("/internal/kg-config", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_kg_admin_routes_admin_only(user_client):
    assert user_client.get("/api/admin/kg-endpoint").status_code == 403
    assert user_client.put("/api/admin/kg-endpoint", json={"base_url": BASE}).status_code == 403
    assert user_client.patch("/api/admin/kg-repositories/x", json={"excluded": True}).status_code == 403


def test_users_see_nothing_before_configuration(user_client):
    assert user_client.get("/api/repositories").json() == []
