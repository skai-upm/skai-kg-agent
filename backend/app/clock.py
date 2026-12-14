"""Single source of 'now' so tests can freeze time."""
from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC)
