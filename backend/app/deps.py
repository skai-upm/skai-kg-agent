"""Request dependencies: session auth, CSRF, roles."""
import hmac
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .config import Settings
from .db import get_db
from .errors import api_error
from .models import User, UserSession
from .services.sessions import CSRF_HEADER, SESSION_COOKIE, resolve_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@dataclass
class Auth:
    user: User
    session: UserSession


def _authenticate(request: Request, db: Session, settings: Settings) -> Auth:
    sess = resolve_session(db, request.cookies.get(SESSION_COOKIE), settings)
    if sess is None:
        raise api_error(401, "not_authenticated", "Please sign in.")
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, sess.csrf_token):
            raise api_error(403, "csrf_failed", "Missing or invalid CSRF token.")
    return Auth(user=sess.user, session=sess)


def auth_allow_password_change(
    request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)
) -> Auth:
    """Authenticated, even if the user still has to change their password."""
    return _authenticate(request, db, settings)


def current_auth(auth: Auth = Depends(auth_allow_password_change)) -> Auth:
    """Authenticated and allowed to use the platform (no pending forced password change)."""
    if auth.user.must_change_password:
        raise api_error(403, "password_change_required", "You must change your password first.")
    return auth


def current_user(auth: Auth = Depends(current_auth)) -> User:
    return auth.user


def require_admin(auth: Auth = Depends(current_auth)) -> Auth:
    if not auth.user.is_admin:
        raise api_error(403, "forbidden", "Administrator access is required.")
    return auth
