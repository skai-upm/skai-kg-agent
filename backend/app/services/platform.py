"""Access to the singleton platform settings row."""
from sqlalchemy.orm import Session

from ..models import PlatformSettings


def get_platform(db: Session, *, for_update: bool = False) -> PlatformSettings:
    q = db.query(PlatformSettings).filter(PlatformSettings.id == 1)
    if for_update:
        q = q.with_for_update()
    ps = q.one_or_none()
    if ps is None:
        ps = PlatformSettings(id=1)
        db.add(ps)
        db.flush()
    return ps
