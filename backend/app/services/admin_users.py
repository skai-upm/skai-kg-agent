"""Admin account management with the last-admin guard (transactional)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ROLE_ADMIN, User
from .users import ROLES, DuplicateLoginError, get_by_email, normalize_email, revoke_sessions, set_password


class AdminActionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _lock_active_admin_ids(db: Session) -> set[str]:
    """Lock every active admin row for the rest of the transaction and return their ids.

    On Postgres, FOR UPDATE makes concurrent role/state changes to admins serialize. Under READ
    COMMITTED, the second transaction re-evaluates the WHERE clause after the first commits, so
    it counts the admins that remain.
    """
    rows = db.execute(
        select(User.id).where(User.role == ROLE_ADMIN, User.is_active.is_(True)).with_for_update()
    ).scalars()
    return set(rows)


def _ensure_not_last_admin(db: Session, target: User) -> None:
    admins = _lock_active_admin_ids(db)
    if target.id in admins and len(admins) <= 1:
        raise AdminActionError(
            "last_admin", "This would leave the platform without an active administrator."
        )


def _ensure_not_self(actor: User, target: User, what: str) -> None:
    if actor.id == target.id:
        raise AdminActionError("self_action", f"You cannot {what} your own account.")


def update_user(
    db: Session,
    actor: User,
    target: User,
    *,
    email: str | None = None,
    display_name: str | None = None,
    role: str | None = None,
) -> dict:
    changes: dict = {}
    if email is not None and normalize_email(email) != target.email:
        email = normalize_email(email)
        if not email or "@" not in email:
            raise AdminActionError("invalid_email", "A valid email address is required.")
        other = get_by_email(db, email)
        if other is not None and other.id != target.id:
            raise DuplicateLoginError("An account with this email already exists.")
        changes["email"] = [target.email, email]
        target.email = email
    if display_name is not None and display_name.strip() != target.display_name:
        changes["display_name"] = [target.display_name, display_name.strip()]
        target.display_name = display_name.strip()
    if role is not None and role != target.role:
        if role not in ROLES:
            raise AdminActionError("invalid_role", f"Role must be one of {ROLES}.")
        if target.role == ROLE_ADMIN:
            _ensure_not_last_admin(db, target)
        changes["role"] = [target.role, role]
        target.role = role
    return changes


def reset_password(db: Session, target: User, new_password: str) -> int:
    set_password(db, target, new_password, must_change=True)
    return revoke_sessions(db, target.id)


def deactivate(db: Session, actor: User, target: User) -> int:
    _ensure_not_self(actor, target, "deactivate")
    if target.is_admin:
        _ensure_not_last_admin(db, target)
    target.is_active = False
    return revoke_sessions(db, target.id)


def reactivate(db: Session, target: User) -> None:
    target.is_active = True


def delete(db: Session, actor: User, target: User, confirm: str) -> None:
    _ensure_not_self(actor, target, "delete")
    if normalize_email(confirm) != target.email:
        raise AdminActionError("confirmation_mismatch", "Type the account's email to confirm deletion.")
    if target.is_admin:
        _ensure_not_last_admin(db, target)
    db.delete(target)
