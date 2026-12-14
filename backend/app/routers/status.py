"""What the UI needs to know before letting a user chat."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import KG_OK, LICENSE_CONNECTED, LICENSE_NEEDS_ATTENTION, User
from ..services.platform import get_platform
from ..services.repositories import available_repositories

router = APIRouter(tags=["status"])

MSG_NOT_CONFIGURED = "The assistant is not configured yet. Contact your administrator."
MSG_UNAVAILABLE = "The assistant is temporarily unavailable. Please try again later."
MSG_NO_KG = "No knowledge graph is available yet. Contact your administrator."


def chat_readiness(db: Session) -> tuple[str | None, str | None]:
    """(error_code, user_message) or (None, None) when chatting is possible."""
    ps = get_platform(db)
    if ps.license_status == LICENSE_NEEDS_ATTENTION:
        return "assistant_unavailable", MSG_UNAVAILABLE
    if ps.license_status != LICENSE_CONNECTED:
        return "assistant_not_configured", MSG_NOT_CONFIGURED
    if ps.kg_status != KG_OK or not available_repositories(db):
        return "no_knowledge_graph", MSG_NO_KG
    return None, None


@router.get("/api/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ps = get_platform(db)
    code, message = chat_readiness(db)
    body: dict = {
        "can_chat": code is None,
        "code": code,
        "message": message,
        "repositories_available": len(available_repositories(db)),
    }
    if user.is_admin:
        body["admin"] = {
            "license_status": ps.license_status,
            "license_reason": ps.license_status_reason,
            "kg_status": ps.kg_status,
            "kg_reason": ps.kg_status_reason,
            "kg_write_accepted": ps.kg_write_accepted_for is not None,
            "kg_writable_repositories": list(ps.kg_writable_repos or []),
            "settings_links": {"license": "/admin/license", "knowledge_graph": "/admin/knowledge-graph"},
        }
    return body
