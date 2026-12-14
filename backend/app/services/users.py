"""User account operations shared by the API, bootstrap and CLI."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ROLE_ADMIN, ROLE_USER, User, UserSession
from .passwords import hash_password

ROLES = (ROLE_USER, ROLE_ADMIN)


class DuplicateLoginError(ValueError):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def create_user(
    db: Session,
    *,
    email: str,
    display_name: str,
    password: str,
    role: str = ROLE_USER,
    must_change_password: bool = True,
) -> User:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    email = normalize_email(email)
    if not email or "@" not in email:
        raise ValueError("A valid email address is required.")
    if get_by_email(db, email) is not None:
        raise DuplicateLoginError("An account with this email already exists.")
    user = User(
        email=email,
        display_name=display_name.strip() or email,
        password_hash=hash_password(password),
        role=role,
        must_change_password=must_change_password,
    )
    db.add(user)
    db.flush()
    return user


def set_password(db: Session, user: User, password: str, *, must_change: bool) -> None:
    user.password_hash = hash_password(password)
    user.must_change_password = must_change


def revoke_sessions(db: Session, user_id: str, *, except_session_id: str | None = None) -> int:
    q = db.query(UserSession).filter(UserSession.user_id == user_id)
    if except_session_id:
        q = q.filter(UserSession.id != except_session_id)
    return q.delete(synchronize_session=False)


def count_active_admins(db: Session) -> int:
    return db.scalar(
        select(func.count()).select_from(User).where(User.role == ROLE_ADMIN, User.is_active.is_(True))
    ) or 0
