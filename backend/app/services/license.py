"""Platform-wide Anthropic license: the owner's Claude subscription token.

The owner creates the token with `claude setup-token` and the admin pastes it. Every agent run
authenticates with it (as CLAUDE_CODE_OAUTH_TOKEN). Personal use by the subscription holder only.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .. import clock
from ..models import (
    LICENSE_CONNECTED,
    LICENSE_NEEDS_ATTENTION,
    LICENSE_NOT_CONNECTED,
    PlatformSettings,
    User,
)
from .platform import get_platform
from .secrets_box import SecretsBox

VALID = "valid"
REJECTED = "rejected"
UNAVAILABLE = "unavailable"

# `claude setup-token` issues OAuth tokens; Console API keys have a different prefix.
TOKEN_PREFIX = "sk-ant-oat"
CONSOLE_KEY_PREFIX = "sk-ant-api"
MIN_TOKEN_LENGTH = 40

FORMAT_OK = None
FORMAT_CONSOLE_KEY = "console_key"
FORMAT_NOT_A_TOKEN = "not_a_token"


@dataclass
class ValidationResult:
    outcome: str  # valid | rejected | unavailable
    detail: str = ""


def check_token_format(token: str) -> str | None:
    """None when the value looks like a subscription token, else why not. Checked before validation."""
    if token.startswith(CONSOLE_KEY_PREFIX):
        return FORMAT_CONSOLE_KEY
    if not token.startswith(TOKEN_PREFIX) or len(token) < MIN_TOKEN_LENGTH or any(c.isspace() for c in token):
        return FORMAT_NOT_A_TOKEN
    return FORMAT_OK


@dataclass
class LoadedLicense:
    token: str
    generation: int


def store_license(db: Session, box: SecretsBox, token: str, actor: User) -> PlatformSettings:
    ps = get_platform(db, for_update=True)
    ps.license_ciphertext = box.encrypt(token)
    ps.license_last4 = token[-4:]
    ps.license_status = LICENSE_CONNECTED
    ps.license_status_reason = None
    ps.license_connected_by = actor.email
    ps.license_connected_at = clock.now()
    ps.license_generation = (ps.license_generation or 0) + 1
    return ps


def remove_license(db: Session) -> PlatformSettings:
    ps = get_platform(db, for_update=True)
    ps.license_ciphertext = None
    ps.license_last4 = None
    ps.license_status = LICENSE_NOT_CONNECTED
    ps.license_status_reason = None
    ps.license_connected_by = None
    ps.license_connected_at = None
    ps.license_generation = (ps.license_generation or 0) + 1
    return ps


def load_license(db: Session, box: SecretsBox) -> LoadedLicense | None:
    """The decrypted token and its generation when the license is usable (connected), else None."""
    ps = get_platform(db)
    if ps.license_status != LICENSE_CONNECTED or not ps.license_ciphertext:
        return None
    return LoadedLicense(box.decrypt(ps.license_ciphertext), ps.license_generation or 0)


# Agent-run error codes (claude_agent_sdk AssistantMessageError) -> license status reason.
_ATTENTION = {
    "authentication_failed": "The Claude subscription token was rejected (expired or revoked). "
                             "Run `claude setup-token` and connect the new token.",
    "billing_error": "The Claude account behind the token has no active subscription or a billing problem.",
}


def apply_run_error(db: Session, error_code: str, *, used_generation: int | None = None) -> bool:
    """Update the license status after a failed run. Returns True if it now needs attention.

    Rate limits, usage limits and other transient errors leave the status unchanged. A run that
    started on an earlier token generation cannot change the status of a newer one.
    """
    reason = _ATTENTION.get(error_code)
    if reason is None:
        return False
    ps = get_platform(db, for_update=True)
    if used_generation is not None and (ps.license_generation or 0) != used_generation:
        return False
    if ps.license_status == LICENSE_NOT_CONNECTED:
        return False
    ps.license_status = LICENSE_NEEDS_ATTENTION
    ps.license_status_reason = reason
    return True


__all__ = [
    "VALID", "REJECTED", "UNAVAILABLE", "ValidationResult", "check_token_format", "LoadedLicense",
    "store_license", "remove_license", "load_license", "apply_run_error", "TOKEN_PREFIX",
    "CONSOLE_KEY_PREFIX", "FORMAT_CONSOLE_KEY", "FORMAT_NOT_A_TOKEN", "LICENSE_CONNECTED",
    "LICENSE_NEEDS_ATTENTION", "LICENSE_NOT_CONNECTED",
]
