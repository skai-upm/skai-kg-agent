"""Login throttling: 10 failures per login or per client address within 15 minutes."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import clock
from ..models import LoginAttempt

MAX_FAILURES = 10
WINDOW = timedelta(minutes=15)


def is_locked(db: Session, login: str, ip: str) -> bool:
    since = clock.now() - WINDOW
    base = select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.success.is_(False), LoginAttempt.created_at >= since
    )
    by_login = db.scalar(base.where(LoginAttempt.login == login)) or 0
    by_ip = db.scalar(base.where(LoginAttempt.ip == ip)) or 0
    return by_login >= MAX_FAILURES or by_ip >= MAX_FAILURES


def record(db: Session, login: str, ip: str, success: bool) -> None:
    db.add(LoginAttempt(login=login, ip=ip, success=success, created_at=clock.now()))


def prune(db: Session) -> None:
    db.query(LoginAttempt).filter(LoginAttempt.created_at < clock.now() - WINDOW * 4).delete(
        synchronize_session=False
    )

