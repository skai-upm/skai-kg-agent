"""First-start superuser bootstrap."""
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import ROLE_ADMIN, User
from .users import create_user

log = logging.getLogger(__name__)


class BootstrapError(RuntimeError):
    pass


def ensure_superuser(db: Session, settings: Settings) -> User | None:
    """Create the initial admin when none exists. Returns the created user, or None if one existed."""
    admins = db.scalar(select(func.count()).select_from(User).where(User.role == ROLE_ADMIN)) or 0
    if admins:
        return None
    if not settings.bootstrap_admin_email or not settings.bootstrap_admin_password:
        raise BootstrapError(
            "No administrator exists and BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD are not set. "
            "Set them (or run `kg-admin create-admin`) and start again."
        )
    user = create_user(
        db,
        email=settings.bootstrap_admin_email,
        display_name="Administrator",
        password=settings.bootstrap_admin_password.get_secret_value(),
        role=ROLE_ADMIN,
        must_change_password=True,
    )
    db.commit()
    log.warning("Created initial administrator %s (password change required at first sign-in)", user.email)
    return user
