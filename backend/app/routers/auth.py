"""Sign in / sign out / current user / change own password."""
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import clock
from ..config import Settings
from ..db import get_db
from ..deps import Auth, auth_allow_password_change, client_ip, get_settings_dep
from ..errors import api_error
from ..schemas import UserOut
from ..services import throttle
from ..services.passwords import PasswordPolicyError, verify_password
from ..services.sessions import CSRF_COOKIE, SESSION_COOKIE, create_session, delete_session
from ..services.users import get_by_email, normalize_email, revoke_sessions, set_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

INVALID = ("invalid_credentials", "Invalid login or password.")


class LoginIn(BaseModel):
    email: str
    password: str


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


def _set_cookies(response: Response, token: str, csrf: str, settings: Settings) -> None:
    max_age = settings.session_absolute_days * 86400
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )
    # Readable by the SPA, which echoes it in the X-CSRF-Token header.
    response.set_cookie(
        CSRF_COOKIE, csrf, max_age=max_age, httponly=False, secure=settings.cookie_secure,
        samesite="lax", path="/",
    )


@router.post("/login", response_model=SessionOut)
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
):
    login_name = normalize_email(body.email)
    ip = client_ip(request)
    if throttle.is_locked(db, login_name, ip):
        raise api_error(429, "too_many_attempts", "Too many failed sign-in attempts. Try again later.")
    user = get_by_email(db, login_name)
    ok = verify_password(user.password_hash if user else None, body.password)
    if not ok or user is None or not user.is_active:
        throttle.record(db, login_name, ip, success=False)
        db.commit()
        raise api_error(401, *INVALID)
    throttle.record(db, login_name, ip, success=True)
    throttle.prune(db)
    user.last_login_at = clock.now()
    token, sess = create_session(db, user, settings, ip=ip, user_agent=request.headers.get("user-agent"))
    db.commit()
    _set_cookies(response, token, sess.csrf_token, settings)
    return SessionOut(user=UserOut.of(user), csrf_token=sess.csrf_token)


@router.post("/logout", status_code=204)
def logout(response: Response, auth: Auth = Depends(auth_allow_password_change), db: Session = Depends(get_db)):
    delete_session(db, db.merge(auth.session))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=SessionOut)
def me(auth: Auth = Depends(auth_allow_password_change)):
    return SessionOut(user=UserOut.of(auth.user), csrf_token=auth.session.csrf_token)


@router.post("/change-password", response_model=SessionOut)
def change_password(
    body: ChangePasswordIn,
    auth: Auth = Depends(auth_allow_password_change),
    db: Session = Depends(get_db),
):
    user = db.merge(auth.user)
    if not verify_password(user.password_hash, body.current_password):
        raise api_error(400, "wrong_current_password", "The current password is incorrect.")
    if body.new_password == body.current_password:
        raise api_error(400, "password_unchanged", "Choose a password different from the current one.")
    try:
        set_password(db, user, body.new_password, must_change=False)
    except PasswordPolicyError as exc:
        raise api_error(400, "weak_password", str(exc)) from exc
    revoke_sessions(db, user.id, except_session_id=auth.session.id)
    db.commit()
    return SessionOut(user=UserOut.of(user), csrf_token=auth.session.csrf_token)
