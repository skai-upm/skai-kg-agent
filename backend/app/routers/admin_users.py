"""Admin: user accounts (create, modify, reset password, deactivate, delete) and the audit trail."""
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Auth, get_settings_dep, require_admin
from ..errors import api_error
from ..models import AdminAudit, ROLE_USER, User
from ..schemas import UserOut
from ..services import admin_users as svc
from ..services import audit
from ..services.agent_files import delete_user_files
from ..services.passwords import PasswordPolicyError
from ..services.users import DuplicateLoginError, create_user

router = APIRouter(prefix="/api/admin", tags=["admin"])


class CreateUserIn(BaseModel):
    email: str
    display_name: str = ""
    role: str = ROLE_USER
    password: str


class UpdateUserIn(BaseModel):
    email: str | None = None
    display_name: str | None = None
    role: str | None = None


class ResetPasswordIn(BaseModel):
    password: str


class DeleteUserIn(BaseModel):
    confirm: str


class AuditOut(BaseModel):
    id: int
    actor_email: str
    action: str
    target_type: str
    target_id: str | None
    details: dict
    created_at: datetime


def _get_target(db: Session, user_id: str) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise api_error(404, "not_found", "Account not found.")
    return u


def _raise(exc: Exception):
    if isinstance(exc, svc.AdminActionError):
        status = 400 if exc.code in {"invalid_email", "invalid_role", "confirmation_mismatch"} else 409
        raise api_error(status, exc.code, str(exc)) from exc
    if isinstance(exc, DuplicateLoginError):
        raise api_error(409, "duplicate_login", str(exc)) from exc
    if isinstance(exc, PasswordPolicyError):
        raise api_error(400, "weak_password", str(exc)) from exc
    if isinstance(exc, ValueError):
        raise api_error(400, "invalid", str(exc)) from exc
    raise exc


@router.get("/users", response_model=list[UserOut])
def list_users(
    q: str | None = Query(default=None, description="search email or name"),
    role: str | None = None,
    active: bool | None = None,
    auth: Auth = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(User).order_by(User.email)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(User.email.like(like), User.display_name.ilike(like)))
    if role:
        stmt = stmt.where(User.role == role)
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    return [UserOut.of(u) for u in db.scalars(stmt)]


@router.post("/users", response_model=UserOut, status_code=201)
def create(body: CreateUserIn, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        u = create_user(db, email=body.email, display_name=body.display_name, password=body.password,
                        role=body.role, must_change_password=True)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise(exc)
    audit.record(db, auth.user, "user.create", "user", u.email, {"role": u.role})
    db.commit()
    return UserOut.of(u)


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: str, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    return UserOut.of(_get_target(db, user_id))


@router.patch("/users/{user_id}", response_model=UserOut)
def update(user_id: str, body: UpdateUserIn, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    target = _get_target(db, user_id)
    try:
        changes = svc.update_user(db, auth.user, target, email=body.email,
                                  display_name=body.display_name, role=body.role)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise(exc)
    if changes:
        audit.record(db, auth.user, "user.update", "user", target.email, changes)
    db.commit()
    return UserOut.of(target)


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(user_id: str, body: ResetPasswordIn, auth: Auth = Depends(require_admin),
                   db: Session = Depends(get_db)):
    target = _get_target(db, user_id)
    try:
        revoked = svc.reset_password(db, target, body.password)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise(exc)
    audit.record(db, auth.user, "user.reset_password", "user", target.email, {"sessions_revoked": revoked})
    db.commit()
    return UserOut.of(target)


@router.post("/users/{user_id}/deactivate", response_model=UserOut)
async def deactivate(user_id: str, request: Request, auth: Auth = Depends(require_admin),
                     db: Session = Depends(get_db)):
    target = _get_target(db, user_id)
    try:
        revoked = svc.deactivate(db, auth.user, target)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise(exc)
    audit.record(db, auth.user, "user.deactivate", "user", target.email, {"sessions_revoked": revoked})
    db.commit()
    await request.app.state.runs.cancel_user_runs(target.id, "account_deactivated")
    return UserOut.of(target)


@router.post("/users/{user_id}/reactivate", response_model=UserOut)
def reactivate(user_id: str, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    target = _get_target(db, user_id)
    svc.reactivate(db, target)
    audit.record(db, auth.user, "user.reactivate", "user", target.email)
    db.commit()
    return UserOut.of(target)


@router.delete("/users/{user_id}", status_code=204)
async def delete(user_id: str, body: DeleteUserIn, request: Request, auth: Auth = Depends(require_admin),
                 db: Session = Depends(get_db)):
    target = _get_target(db, user_id)
    target_id, email = target.id, target.email
    try:
        svc.delete(db, auth.user, target, body.confirm)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _raise(exc)
    audit.record(db, auth.user, "user.delete", "user", email)
    db.commit()
    await request.app.state.runs.cancel_user_runs(target_id, "account_deleted")
    delete_user_files(get_settings_dep(request), target_id)


@router.get("/audit", response_model=list[AuditOut])
def list_audit(
    limit: int = Query(default=100, ge=1, le=1000),
    before_id: int | None = None,
    auth: Auth = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AdminAudit).order_by(AdminAudit.id.desc()).limit(limit)
    if before_id:
        stmt = stmt.where(AdminAudit.id < before_id)
    return [AuditOut.model_validate(a, from_attributes=True) for a in db.scalars(stmt)]
