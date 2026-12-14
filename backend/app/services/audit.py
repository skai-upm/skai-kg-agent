"""Admin audit trail. Secrets are never recorded."""
from typing import Any

from sqlalchemy.orm import Session

from ..models import AdminAudit, User

_SECRET_HINTS = ("password", "secret", "token", "api_key", "apikey", "key", "credential")


def scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: ("[redacted]" if any(h in k.lower() for h in _SECRET_HINTS) else scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


def record(
    db: Session,
    actor: User,
    action: str,
    target_type: str,
    target_id: str | None = None,
    details: dict | None = None,
) -> AdminAudit:
    entry = AdminAudit(
        actor_id=actor.id,
        actor_email=actor.email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=scrub(details or {}),
    )
    db.add(entry)
    return entry
