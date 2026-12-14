"""Knowledge-graph repositories as seen by users and the agent."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import KG_OK, KgRepository
from .platform import get_platform


def available_repositories(db: Session) -> list[KgRepository]:
    """Repositories the agent may query: endpoint healthy, repository present and not excluded."""
    if get_platform(db).kg_status != KG_OK:
        return []
    return list(
        db.scalars(
            select(KgRepository)
            .where(KgRepository.present.is_(True), KgRepository.excluded.is_(False))
            .order_by(KgRepository.display_name)
        )
    )
