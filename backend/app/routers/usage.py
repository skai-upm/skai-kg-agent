"""Usage views (admin + own) and quota settings."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import clock
from ..db import get_db
from ..deps import Auth, current_user, require_admin
from ..errors import api_error
from ..models import User
from ..services import audit, usage
from ..services.platform import get_platform

router = APIRouter(tags=["usage"])


def _period(frm: datetime | None, to: datetime | None) -> tuple[datetime, datetime]:
    to = to or clock.now()
    frm = frm or to - timedelta(days=30)
    if frm >= to:
        raise api_error(400, "invalid_period", "'from' must be before 'to'.")
    return frm, to


class QuotaIn(BaseModel):
    daily_token_quota: int | None = Field(default=None, ge=1, description="null = unlimited")


class UserQuotaIn(BaseModel):
    mode: str = Field(pattern="^(default|custom)$")
    daily_token_quota: int | None = Field(default=None, ge=1, description="custom: null = unlimited")


@router.get("/api/admin/usage")
def admin_usage(
    frm: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    user: str | None = Query(default=None, description="user id to drill into"),
    auth: Auth = Depends(require_admin),
    db: Session = Depends(get_db),
):
    frm, to = _period(frm, to)
    users = {u.id: u for u in db.query(User).all()}
    rows = usage.aggregate(db, frm, to, user_id=user)
    for r in rows:
        u = users.get(r["user_id"])
        r["display_name"] = u.display_name if u else None
        r["deleted"] = u is None
    body: dict = {"from": frm, "to": to, "users": rows,
                  "default_daily_token_quota": get_platform(db).default_daily_token_quota}
    if user:
        target = users.get(user)
        if target is None:
            raise api_error(404, "not_found", "Account not found.")
        st = usage.quota_state(db, target)
        body["days"] = usage.daily_breakdown(db, frm, to, user)
        body["quota"] = {"mode": "custom" if target.quota_custom else "default", "daily_token_quota": st.quota,
                         "used_today": st.used_today, "resets_at": st.resets_at}
    return body


@router.put("/api/admin/quotas/default")
def set_default_quota(body: QuotaIn, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    ps = get_platform(db, for_update=True)
    old = ps.default_daily_token_quota
    ps.default_daily_token_quota = body.daily_token_quota
    audit.record(db, auth.user, "quota.default", "settings", None, {"from": old, "to": body.daily_token_quota})
    db.commit()
    return {"default_daily_token_quota": ps.default_daily_token_quota}


@router.put("/api/admin/users/{user_id}/quota")
def set_user_quota(user_id: str, body: UserQuotaIn, auth: Auth = Depends(require_admin),
                   db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        raise api_error(404, "not_found", "Account not found.")
    target.quota_custom = body.mode == "custom"
    target.daily_token_quota = body.daily_token_quota if target.quota_custom else None
    audit.record(db, auth.user, "quota.user", "user", target.email,
                 {"mode": body.mode, "daily_token_quota": target.daily_token_quota})
    db.commit()
    return {"mode": body.mode, "daily_token_quota": target.daily_token_quota,
            "effective": usage.effective_quota(db, target)}


@router.get("/api/me/usage")
def my_usage(
    frm: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    frm, to = _period(frm, to)
    rows = usage.aggregate(db, frm, to, user_id=user.id)
    st = usage.quota_state(db, user)
    return {
        "from": frm, "to": to,
        "totals": rows[0] if rows else {"runs": 0, "total_tokens": 0, "cost_usd": 0.0, "estimated_cost_usd": 0.0},
        "days": usage.daily_breakdown(db, frm, to, user.id),
        "quota": {"daily_token_quota": st.quota, "used_today": st.used_today, "resets_at": st.resets_at},
    }
