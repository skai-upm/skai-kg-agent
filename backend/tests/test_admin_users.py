import asyncio
import os
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db as dbmod
from app.agent.registry import ActiveRun
from app.models import ROLE_ADMIN, AdminAudit, Conversation, Message, User
from app.services import admin_users as svc
from app.services.agent_files import user_config_dir
from app.services.sessions import SESSION_COOKIE

from .conftest import PW, login, make_user


def _audits(db, action=None):
    db.expire_all()
    stmt = select(AdminAudit)
    if action:
        stmt = stmt.where(AdminAudit.action == action)
    return list(db.scalars(stmt))


# ---------- 3.1 CRUD ----------

def test_create_user_forces_password_change(admin_client, app):
    r = admin_client.post("/api/admin/users", json={"email": "New@Example.org", "display_name": "New",
                                                   "role": "user", "password": "initial-password-1"})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new@example.org" and body["must_change_password"] is True
    with TestClient(app) as c:
        login(c, "new@example.org", "initial-password-1")
        assert c.get("/api/auth/me").json()["user"]["must_change_password"] is True


def test_create_duplicate_login(admin_client):
    admin_client.post("/api/admin/users", json={"email": "dup@example.org", "password": PW})
    r = admin_client.post("/api/admin/users", json={"email": "DUP@example.org", "password": PW})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "duplicate_login"


def test_create_weak_password(admin_client):
    r = admin_client.post("/api/admin/users", json={"email": "w@example.org", "password": "short"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "weak_password"


def test_list_search_and_get(admin_client, db):
    make_user(db, email="alice@example.org", name="Alice Smith")
    make_user(db, email="bob@example.org", name="Bob")
    r = admin_client.get("/api/admin/users", params={"q": "smith"})
    assert [u["email"] for u in r.json()] == ["alice@example.org"]
    uid = r.json()[0]["id"]
    assert admin_client.get(f"/api/admin/users/{uid}").json()["display_name"] == "Alice Smith"
    assert admin_client.get("/api/admin/users/nope").status_code == 404


def test_edit_email_name_role(admin_client, app, db):
    u = make_user(db, email="carol@example.org")
    r = admin_client.patch(f"/api/admin/users/{u.id}", json={"email": "carol2@example.org",
                                                             "display_name": "Carol", "role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin" and r.json()["email"] == "carol2@example.org"
    with TestClient(app) as c:  # promoted account reaches the admin panel
        login(c, "carol2@example.org")
        assert c.get("/api/admin/users").status_code == 200


def test_edit_email_to_existing_rejected(admin_client, db):
    make_user(db, email="x@example.org")
    u = make_user(db, email="y@example.org")
    r = admin_client.patch(f"/api/admin/users/{u.id}", json={"email": "X@example.org"})
    assert r.status_code == 409


def test_reset_password_revokes_sessions(admin_client, app, db):
    u = make_user(db, email="dave@example.org")
    with TestClient(app) as victim:
        login(victim, "dave@example.org")
        assert victim.get("/api/auth/me").status_code == 200
        r = admin_client.post(f"/api/admin/users/{u.id}/reset-password", json={"password": "temporary-pass-99"})
        assert r.status_code == 200 and r.json()["must_change_password"] is True
        assert victim.get("/api/auth/me").status_code == 401
    with TestClient(app) as c:
        login(c, "dave@example.org", "temporary-pass-99")
        assert c.get("/api/auth/me").json()["user"]["must_change_password"] is True


# ---------- 3.2 deactivate / delete ----------

def test_deactivate_revokes_session_and_cancels_runs(admin_client, app, db):
    u = make_user(db, email="erin@example.org")
    stopped: list[str] = []

    async def stop(reason):
        stopped.append(reason)

    app.state.runs.add(ActiveRun(run_id="r1", user_id=u.id, conversation_id="c1", stop=stop))
    with TestClient(app) as victim:
        login(victim, "erin@example.org")
        r = admin_client.post(f"/api/admin/users/{u.id}/deactivate")
        assert r.status_code == 200 and r.json()["is_active"] is False
        assert victim.get("/api/auth/me").status_code == 401
    assert stopped == ["account_deactivated"]
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"email": "erin@example.org", "password": PW}).status_code == 401
    assert admin_client.post(f"/api/admin/users/{u.id}/reactivate").json()["is_active"] is True
    with TestClient(app) as c:
        login(c, "erin@example.org")


def test_delete_requires_confirmation_and_cascades(admin_client, app, db, settings):
    u = make_user(db, email="frank@example.org")
    conv = Conversation(owner_id=u.id, title="t", sdk_session_id="abc")
    db.add(conv)
    db.flush()
    db.add(Message(conversation_id=conv.id, seq=1, role="user", content="hello"))
    db.commit()
    uid, conv_id = u.id, conv.id
    cfg = user_config_dir(settings, u.id)
    (cfg / "projects" / "p").mkdir(parents=True)
    (cfg / "projects" / "p" / "abc.jsonl").write_text("{}")

    r = admin_client.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": "wrong@example.org"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "confirmation_mismatch"
    r = admin_client.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": "frank@example.org"})
    assert r.status_code == 204
    db.expunge_all()
    assert db.get(User, uid) is None
    assert db.scalar(select(Conversation).where(Conversation.owner_id == uid)) is None
    assert db.scalar(select(Message).where(Message.conversation_id == conv_id)) is None
    assert not cfg.exists()


# ---------- 3.3 last-admin guard ----------

def _root(db):
    return db.scalar(select(User).where(User.email == "root@example.org"))


def _deactivate_bootstrap_admin(db):
    boot = db.scalar(select(User).where(User.email == "admin@example.org"))
    if boot is not None:  # only present when the app (and its bootstrap) was created
        boot.is_active = False
        db.commit()


def test_last_admin_cannot_demote_self(admin_client, db):
    _deactivate_bootstrap_admin(db)
    root = _root(db)
    r = admin_client.patch(f"/api/admin/users/{root.id}", json={"role": "user"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "last_admin"
    db.expire_all()
    assert _root(db).role == ROLE_ADMIN


def test_self_deactivate_and_delete_refused(admin_client, db):
    root = _root(db)
    r = admin_client.post(f"/api/admin/users/{root.id}/deactivate")
    assert r.json()["detail"]["code"] == "self_action"
    r = admin_client.request("DELETE", f"/api/admin/users/{root.id}", json={"confirm": root.email})
    assert r.json()["detail"]["code"] == "self_action"


def test_demote_other_admin_allowed_when_another_remains(admin_client, db):
    other = make_user(db, email="other-admin@example.org", role=ROLE_ADMIN)
    r = admin_client.patch(f"/api/admin/users/{other.id}", json={"role": "user"})
    assert r.status_code == 200


def test_guard_blocks_deactivate_and_delete_of_last_admin(db):
    # Service-level: the only active admin, acted on by another (inactive) admin.
    _deactivate_bootstrap_admin(db)
    last = make_user(db, email="last@example.org", role=ROLE_ADMIN)
    actor = make_user(db, email="actor@example.org", role=ROLE_ADMIN)
    actor.is_active = False
    db.commit()
    with pytest.raises(svc.AdminActionError, match="without an active administrator"):
        svc.deactivate(db, actor, last)
    db.rollback()
    with pytest.raises(svc.AdminActionError):
        svc.delete(db, actor, last, "last@example.org")
    db.rollback()
    with pytest.raises(svc.AdminActionError):
        svc.update_user(db, actor, last, role="user")


@pytest.mark.skipif("postgresql" not in os.environ.get("TEST_DATABASE_URL", ""),
                    reason="row locking needs Postgres")
def test_concurrent_demotions_only_one_succeeds(db):
    _deactivate_bootstrap_admin(db)
    a = make_user(db, email="a@example.org", role=ROLE_ADMIN)
    b = make_user(db, email="b@example.org", role=ROLE_ADMIN)

    s1 = dbmod.SessionLocal()
    a1 = s1.get(User, a.id)
    svc.update_user(s1, a1, a1, role="user")  # demote A; holds row locks, not committed
    result = {}

    def demote_b():
        s2 = dbmod.SessionLocal()
        try:
            b2 = s2.get(User, b.id)
            svc.update_user(s2, b2, b2, role="user")  # blocks on A's lock
            s2.commit()
            result["b"] = "ok"
        except svc.AdminActionError as exc:
            s2.rollback()
            result["b"] = exc.code
        finally:
            s2.close()

    t = threading.Thread(target=demote_b)
    t.start()
    t.join(timeout=1.0)
    assert t.is_alive(), "second demotion should be waiting on the first transaction's lock"
    s1.commit()
    s1.close()
    t.join(timeout=10)
    assert result["b"] == "last_admin"
    db.expire_all()
    roles = {u.email: u.role for u in db.scalars(select(User).where(User.email.in_(["a@example.org", "b@example.org"])))}
    assert roles == {"a@example.org": "user", "b@example.org": "admin"}


# ---------- 3.4 audit ----------

def test_every_admin_action_audited_without_secrets(admin_client, db):
    r = admin_client.post("/api/admin/users", json={"email": "g@example.org", "password": "initial-password-1"})
    uid = r.json()["id"]
    admin_client.patch(f"/api/admin/users/{uid}", json={"display_name": "Gina"})
    admin_client.post(f"/api/admin/users/{uid}/reset-password", json={"password": "reset-password-123"})
    admin_client.post(f"/api/admin/users/{uid}/deactivate")
    admin_client.post(f"/api/admin/users/{uid}/reactivate")
    admin_client.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": "g@example.org"})
    actions = [a.action for a in _audits(db)]
    assert actions == ["user.create", "user.update", "user.reset_password", "user.deactivate",
                       "user.reactivate", "user.delete"]
    listing = admin_client.get("/api/admin/audit").json()
    assert listing[0]["action"] == "user.delete" and listing[0]["actor_email"] == "root@example.org"
    dump = str(listing)
    assert "initial-password-1" not in dump and "reset-password-123" not in dump


def test_failed_action_not_audited(admin_client, db):
    admin_client.post("/api/admin/users", json={"email": "h@example.org", "password": "short"})
    assert _audits(db, "user.create") == []


def test_audit_scrub():
    from app.services.audit import scrub
    assert scrub({"password": "x", "nested": {"api_key": "y", "ok": 1}}) == {
        "password": "[redacted]", "nested": {"api_key": "[redacted]", "ok": 1}}


def test_user_cannot_read_audit(user_client):
    assert user_client.get("/api/admin/audit").status_code == 403
