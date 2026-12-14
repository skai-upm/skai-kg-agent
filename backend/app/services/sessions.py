"""Server-side sessions: opaque cookie token, only its SHA-256 stored."""
import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..config import Settings
from ..models import User, UserSession

SESSION_COOKIE = "kgp_session"
CSRF_COOKIE = "kgp_csrf"
CSRF_HEADER = "X-CSRF-Token"
_TOUCH_EVERY = timedelta(minutes=1)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, settings: Settings, *, ip: str | None, user_agent: str | None):
    token = secrets.token_urlsafe(32)
    now = clock.now()
    sess = UserSession(
        user_id=user.id,
        token_hash=_hash(token),
        csrf_token=secrets.token_urlsafe(32),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=settings.session_absolute_days),
        ip=ip,
        user_agent=(user_agent or "")[:400] or None,
    )
    db.add(sess)
    db.flush()
    return token, sess


def resolve_session(db: Session, token: str | None, settings: Settings) -> UserSession | None:
    """Return the live session for a cookie token, deleting it if it has expired."""
    if not token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash(token)))
    if sess is None:
        return None
    now = clock.now()
    idle_limit = sess.last_seen_at + timedelta(hours=settings.session_idle_hours)
    if now >= sess.expires_at or now >= idle_limit or not sess.user.is_active:
        db.delete(sess)
        db.commit()
        return None
    if now - sess.last_seen_at >= _TOUCH_EVERY:
        sess.last_seen_at = now
        db.commit()
    return sess


def delete_session(db: Session, sess: UserSession) -> None:
    db.delete(sess)
