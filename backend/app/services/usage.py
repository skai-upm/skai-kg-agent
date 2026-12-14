"""Per-user usage records and daily token quotas (UTC days)."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .. import clock
from ..models import COST_CONSOLE, COST_SUBSCRIPTION_ESTIMATE, UsageRecord, User
from .platform import get_platform

TOKENS = (
    UsageRecord.input_tokens
    + UsageRecord.output_tokens
    + UsageRecord.cache_read_tokens
    + UsageRecord.cache_creation_tokens
)
# Console runs were billed; subscription runs only carry the SDK's cost estimate.
CONSOLE_COST = case((UsageRecord.cost_kind == COST_CONSOLE, UsageRecord.cost_usd), else_=0.0)
ESTIMATED_COST = case((UsageRecord.cost_kind == COST_CONSOLE, 0.0), else_=UsageRecord.cost_usd)


def utc_day_start(t: datetime) -> datetime:
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


def next_reset(t: datetime | None = None) -> datetime:
    return utc_day_start(t or clock.now()) + timedelta(days=1)


def record_run_usage(
    db: Session, user: User, run_id: str | None, usage: dict | None, cost_usd: float | None,
    cost_kind: str = COST_SUBSCRIPTION_ESTIMATE,
) -> UsageRecord:
    usage = usage or {}
    rec = UsageRecord(
        user_id=user.id,
        user_email=user.email,
        run_id=run_id,
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
        cache_creation_tokens=int(usage.get("cache_creation_input_tokens") or 0),
        cost_usd=float(cost_usd or 0.0),
        cost_kind=cost_kind,
        created_at=clock.now(),
    )
    db.add(rec)
    return rec


def tokens_used_today(db: Session, user_id: str) -> int:
    start = utc_day_start(clock.now())
    return int(
        db.scalar(
            select(func.coalesce(func.sum(TOKENS), 0)).where(
                UsageRecord.user_id == user_id, UsageRecord.created_at >= start
            )
        )
        or 0
    )


def effective_quota(db: Session, user: User) -> int | None:
    """Daily token quota for a user; None means unlimited."""
    if user.quota_custom:
        return user.daily_token_quota
    return get_platform(db).default_daily_token_quota


@dataclass
class QuotaState:
    used_today: int
    quota: int | None
    resets_at: datetime

    @property
    def exhausted(self) -> bool:
        return self.quota is not None and self.used_today >= self.quota


def quota_state(db: Session, user: User) -> QuotaState:
    return QuotaState(tokens_used_today(db, user.id), effective_quota(db, user), next_reset())


def aggregate(db: Session, frm: datetime, to: datetime, user_id: str | None = None) -> list[dict]:
    stmt = (
        select(
            UsageRecord.user_id,
            UsageRecord.user_email,
            func.count(UsageRecord.id),
            func.coalesce(func.sum(UsageRecord.input_tokens), 0),
            func.coalesce(func.sum(UsageRecord.output_tokens), 0),
            func.coalesce(func.sum(UsageRecord.cache_read_tokens), 0),
            func.coalesce(func.sum(UsageRecord.cache_creation_tokens), 0),
            func.coalesce(func.sum(CONSOLE_COST), 0.0),
            func.coalesce(func.sum(ESTIMATED_COST), 0.0),
        )
        .where(UsageRecord.created_at >= frm, UsageRecord.created_at < to)
        .group_by(UsageRecord.user_id, UsageRecord.user_email)
        .order_by(func.sum(TOKENS).desc())
    )
    if user_id:
        stmt = stmt.where(UsageRecord.user_id == user_id)
    out = []
    for uid, email, runs, i, o, cr, cc, cost, est in db.execute(stmt):
        out.append({
            "user_id": uid, "email": email, "runs": int(runs),
            "input_tokens": int(i), "output_tokens": int(o),
            "cache_read_tokens": int(cr), "cache_creation_tokens": int(cc),
            "total_tokens": int(i) + int(o) + int(cr) + int(cc),
            "cost_usd": round(float(cost), 6),
            "estimated_cost_usd": round(float(est), 6),
        })
    return out


def daily_breakdown(db: Session, frm: datetime, to: datetime, user_id: str) -> list[dict]:
    rows = db.execute(
        select(UsageRecord.created_at, TOKENS, CONSOLE_COST, ESTIMATED_COST).where(
            UsageRecord.user_id == user_id, UsageRecord.created_at >= frm, UsageRecord.created_at < to
        )
    )
    days: dict[str, dict] = {}
    for created, tokens, cost, est in rows:
        d = days.setdefault(created.date().isoformat(), {"date": created.date().isoformat(), "runs": 0,
                                                         "total_tokens": 0, "cost_usd": 0.0,
                                                         "estimated_cost_usd": 0.0})
        d["runs"] += 1
        d["total_tokens"] += int(tokens)
        d["cost_usd"] = round(d["cost_usd"] + float(cost), 6)
        d["estimated_cost_usd"] = round(d["estimated_cost_usd"] + float(est), 6)
    return [days[k] for k in sorted(days)]
