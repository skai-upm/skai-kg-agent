from datetime import timedelta

from app.services import usage
from app.services.platform import get_platform

from .conftest import make_user


def _rec(db, user, tokens_in, tokens_out, cost=0.01):
    usage.record_run_usage(db, user, None, {"input_tokens": tokens_in, "output_tokens": tokens_out,
                                            "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}, cost)
    db.commit()


def test_aggregation_over_period(admin_client, db, frozen):
    a = make_user(db, email="a@example.org", name="A")
    b = make_user(db, email="b@example.org", name="B")
    _rec(db, a, 100, 50, 0.5)
    frozen.advance(days=2)
    _rec(db, a, 10, 5, 0.1)
    _rec(db, b, 1, 1, 0.01)
    frozen.advance(hours=1)
    r = admin_client.get("/api/admin/usage", params={"from": (frozen.t - timedelta(days=1)).isoformat(),
                                                     "to": frozen.t.isoformat()}).json()
    by = {u["email"]: u for u in r["users"]}
    assert by["a@example.org"]["total_tokens"] == 15 and by["a@example.org"]["runs"] == 1
    assert by["b@example.org"]["total_tokens"] == 2
    r = admin_client.get("/api/admin/usage", params={"from": (frozen.t - timedelta(days=5)).isoformat(),
                                                     "to": frozen.t.isoformat(), "user": a.id}).json()
    # Subscription runs carry only the SDK's estimate; no Console cost was billed.
    assert r["users"][0]["total_tokens"] == 165 and r["users"][0]["estimated_cost_usd"] == 0.6
    assert r["users"][0]["cost_usd"] == 0.0
    assert len(r["days"]) == 2 and r["quota"]["mode"] == "default"


def test_quota_exhausted_with_reset_time(admin_client, db, frozen):
    u = make_user(db, email="q@example.org")
    admin_client.put("/api/admin/quotas/default", json={"daily_token_quota": 100})
    db.expire_all()
    _rec(db, u, 60, 39)
    assert usage.quota_state(db, u).exhausted is False
    _rec(db, u, 1, 0)
    st = usage.quota_state(db, u)
    assert st.exhausted and st.resets_at.isoformat() == "2026-12-02T00:00:00+00:00"
    frozen.advance(hours=15, minutes=1)  # next UTC day
    assert usage.quota_state(db, u).exhausted is False


def test_override_beats_default(admin_client, db):
    u = make_user(db, email="o@example.org")
    admin_client.put("/api/admin/quotas/default", json={"daily_token_quota": 10})
    r = admin_client.put(f"/api/admin/users/{u.id}/quota", json={"mode": "custom", "daily_token_quota": 1000})
    assert r.json()["effective"] == 1000
    db.expire_all()
    _rec(db, u, 500, 0)
    assert usage.quota_state(db, u).exhausted is False
    r = admin_client.put(f"/api/admin/users/{u.id}/quota", json={"mode": "custom", "daily_token_quota": None})
    assert r.json()["effective"] is None  # custom unlimited
    r = admin_client.put(f"/api/admin/users/{u.id}/quota", json={"mode": "default"})
    assert r.json()["effective"] == 10
    db.expire_all()
    assert usage.quota_state(db, u).exhausted is True


def test_me_usage(user_client, db):
    from app.models import User
    u = db.query(User).filter_by(email="user@example.org").one()
    _rec(db, u, 3, 4)
    r = user_client.get("/api/me/usage").json()
    assert r["totals"]["total_tokens"] == 7 and r["quota"]["used_today"] == 7
    assert r["quota"]["daily_token_quota"] is None


def test_quota_endpoints_admin_only(user_client):
    assert user_client.put("/api/admin/quotas/default", json={"daily_token_quota": 5}).status_code == 403
    assert user_client.get("/api/admin/usage").status_code == 403


def test_default_quota_audited(admin_client, db):
    admin_client.put("/api/admin/quotas/default", json={"daily_token_quota": 5})
    assert admin_client.get("/api/admin/audit").json()[0]["action"] == "quota.default"
    db.expire_all()
    assert get_platform(db).default_daily_token_quota == 5


def test_console_history_and_subscription_estimates_are_separate(admin_client, db, frozen):
    from app.models import COST_CONSOLE

    a = make_user(db, email="a@example.org", name="A")
    usage.record_run_usage(db, a, None, {"input_tokens": 10, "output_tokens": 0}, 0.25, cost_kind=COST_CONSOLE)
    _rec(db, a, 5, 5, 0.1)
    frozen.advance(hours=1)
    r = admin_client.get("/api/admin/usage", params={"from": (frozen.t - timedelta(days=1)).isoformat(),
                                                     "to": frozen.t.isoformat(), "user": a.id}).json()
    row = r["users"][0]
    assert row["runs"] == 2 and row["cost_usd"] == 0.25 and row["estimated_cost_usd"] == 0.1
    day = r["days"][0]
    assert day["cost_usd"] == 0.25 and day["estimated_cost_usd"] == 0.1
