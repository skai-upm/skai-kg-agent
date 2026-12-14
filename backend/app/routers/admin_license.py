"""Admin: the platform's Anthropic license (the owner's Claude subscription token)."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Auth, require_admin
from ..errors import api_error
from ..services import audit
from ..services import license as lic
from ..services.platform import get_platform

router = APIRouter(prefix="/api/admin/license", tags=["admin"])

SETUP_COMMAND = "claude setup-token"


class LicenseOut(BaseModel):
    status: str
    status_reason: str | None
    masked_token: str | None
    connected_by: str | None
    connected_at: datetime | None
    setup_command: str


class LicenseIn(BaseModel):
    token: str


def _out(ps) -> LicenseOut:
    return LicenseOut(
        status=ps.license_status,
        status_reason=ps.license_status_reason,
        masked_token=f"…{ps.license_last4}" if ps.license_last4 else None,
        connected_by=ps.license_connected_by,
        connected_at=ps.license_connected_at,
        setup_command=SETUP_COMMAND,
    )


@router.get("", response_model=LicenseOut)
def get_license(auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    return _out(get_platform(db))


@router.put("", response_model=LicenseOut)
async def put_license(body: LicenseIn, request: Request, auth: Auth = Depends(require_admin),
                      db: Session = Depends(get_db)):
    token = body.token.strip()
    if not token:
        raise api_error(400, "license_rejected", f"Paste the token printed by `{SETUP_COMMAND}`.")
    problem = lic.check_token_format(token)
    if problem == lic.FORMAT_CONSOLE_KEY:
        raise api_error(400, "console_key_not_accepted",
                        f"This is a Claude Console API key. Paste the subscription token from `{SETUP_COMMAND}` instead.")
    if problem is not None:
        raise api_error(400, "license_rejected",
                        f"This does not look like a subscription token. Copy the whole token printed by `{SETUP_COMMAND}`.")
    validator = request.app.state.license_validator
    result = await validator(token)
    if result.outcome == lic.REJECTED:
        raise api_error(400, "license_rejected",
                        f"Claude rejected this token. Run `{SETUP_COMMAND}` again and paste the new token.")
    if result.outcome == lic.UNAVAILABLE:
        raise api_error(503, "validation_unavailable",
                        "The token could not be checked because Claude could not be reached. Try again.")
    replacing = get_platform(db).license_ciphertext is not None
    ps = lic.store_license(db, request.app.state.secrets, token, auth.user)
    audit.record(db, auth.user, "license.replace" if replacing else "license.connect", "license", None,
                 {"masked": f"…{ps.license_last4}"})
    db.commit()
    return _out(ps)


@router.delete("", response_model=LicenseOut)
def delete_license(auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    ps = lic.remove_license(db)
    audit.record(db, auth.user, "license.remove", "license")
    db.commit()
    return _out(ps)
