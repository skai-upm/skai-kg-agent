from datetime import timedelta

from fastapi import Depends
from fastapi.testclient import TestClient

from app.deps import current_user, require_admin
from app.models import ROLE_ADMIN
from app.services.sessions import SESSION_COOKIE

from .conftest import ADMIN_EMAIL, ADMIN_PW, PW, login, make_user


def test_login_success_sets_hardened_cookie(client, db):
    make_user(db, email="u@example.org")
    r = client.post("/api/auth/login", json={"email": "U@example.org", "password": PW})
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "u@example.org"
    cookie = [h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE)][0].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/api/auth/me").status_code == 200


def test_secure_flag_when_enabled(app, db):
    app.state.settings.cookie_secure = True
    make_user(db, email="u@example.org")
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"email": "u@example.org", "password": PW})
        cookie = [h for h in r.headers.get_list("set-cookie") if h.startswith(SESSION_COOKIE)][0].lower()
        assert "secure" in cookie


def test_unknown_login_and_wrong_password_identical(client, db):
    make_user(db, email="u@example.org")
    a = client.post("/api/auth/login", json={"email": "nobody@example.org", "password": PW})
    b = client.post("/api/auth/login", json={"email": "u@example.org", "password": "wrong-password-xx"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_logout_invalidates_session(client, db):
    make_user(db, email="u@example.org")
    login(client, "u@example.org")
    token = client.cookies.get(SESSION_COOKIE)
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set(SESSION_COOKIE, token)  # replay the old cookie
    assert client.get("/api/auth/me").status_code == 401


def test_idle_expiry(client, db, frozen):
    make_user(db, email="u@example.org")
    login(client, "u@example.org")
    frozen.advance(hours=11, minutes=59)
    assert client.get("/api/auth/me").status_code == 200  # activity resets the idle timer
    frozen.advance(hours=12, minutes=1)
    assert client.get("/api/auth/me").status_code == 401


def test_absolute_expiry(client, db, frozen):
    make_user(db, email="u@example.org")
    login(client, "u@example.org")
    start = frozen.t
    while True:  # stay active every 11h (never idle) until the session ends
        frozen.advance(hours=11)
        r = client.get("/api/auth/me")
        if r.status_code == 401:
            break
    elapsed = frozen.t - start
    assert timedelta(days=7) <= elapsed < timedelta(days=7, hours=11)


def test_forced_password_change_gates_platform_routes(app, db):
    @app.get("/api/_probe")
    def probe(user=Depends(current_user)):
        return {"ok": True}

    make_user(db, email="new@example.org", must_change=True)
    with TestClient(app) as c:
        login(c, "new@example.org")
        assert c.get("/api/_probe").json()["detail"]["code"] == "password_change_required"
        assert c.get("/api/auth/me").status_code == 200
        r = c.post("/api/auth/change-password", json={"current_password": PW, "new_password": "a brand new password"})
        assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False
        assert c.get("/api/_probe").status_code == 200


def test_change_password_rules(user_client):
    r = user_client.post("/api/auth/change-password", json={"current_password": "nope-nope-nope", "new_password": "x" * 20})
    assert r.json()["detail"]["code"] == "wrong_current_password"
    r = user_client.post("/api/auth/change-password", json={"current_password": PW, "new_password": "short"})
    assert r.json()["detail"]["code"] == "weak_password"


def test_throttle_eleventh_attempt_refused_even_with_correct_password(client, db):
    make_user(db, email="u@example.org")
    for _ in range(10):
        assert client.post("/api/auth/login", json={"email": "u@example.org", "password": "bad-password-x"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "u@example.org", "password": PW})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_attempts"


def test_throttle_window_passes(client, db, frozen):
    make_user(db, email="u@example.org")
    for _ in range(10):
        client.post("/api/auth/login", json={"email": "u@example.org", "password": "bad-password-x"})
    frozen.advance(minutes=16)
    assert client.post("/api/auth/login", json={"email": "u@example.org", "password": PW}).status_code == 200


def test_throttle_per_ip_across_logins(client, db):
    for i in range(10):
        client.post("/api/auth/login", json={"email": f"x{i}@example.org", "password": "bad-password-x"})
    make_user(db, email="u@example.org")
    assert client.post("/api/auth/login", json={"email": "u@example.org", "password": PW}).status_code == 429


def test_csrf_required_on_state_change(user_client):
    del user_client.headers["X-CSRF-Token"]
    r = user_client.post("/api/auth/logout")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "csrf_failed"
    user_client.headers["X-CSRF-Token"] = "forged"
    assert user_client.post("/api/auth/logout").status_code == 403


def test_anonymous_gets_401(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "not_authenticated"


def test_user_on_admin_route_gets_403(app, db):
    @app.get("/api/admin/_probe")
    def probe(auth=Depends(require_admin)):
        return {"ok": True}

    make_user(db, email="u@example.org")
    make_user(db, email="a@example.org", role=ROLE_ADMIN)
    with TestClient(app) as c:
        login(c, "u@example.org")
        assert c.get("/api/admin/_probe").status_code == 403
    with TestClient(app) as c:
        login(c, "a@example.org")
        assert c.get("/api/admin/_probe").status_code == 200


def test_deactivated_user_cannot_login(client, db):
    u = make_user(db, email="u@example.org")
    u.is_active = False
    db.commit()
    r = client.post("/api/auth/login", json={"email": "u@example.org", "password": PW})
    assert r.status_code == 401


def test_bootstrap_admin_login_forces_password_change(client):
    r = client.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PW})
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
