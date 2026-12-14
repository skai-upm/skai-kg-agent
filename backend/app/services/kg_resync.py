"""Background re-check of the saved GraphDB endpoint (repository sync + write-access detection)."""
import asyncio
import logging

import httpx

from ..db import session_scope
from . import kg_endpoint as kg
from .platform import get_platform
from .secrets_box import SecretsBox

log = logging.getLogger(__name__)


def resync_once(box: SecretsBox, transport: httpx.BaseTransport | None = None) -> str | None:
    """Re-test the saved endpoint and apply the result. Returns the outcome, or None if unconfigured."""
    with session_scope() as db:
        ps = get_platform(db)
        if ps.kg_base_url is None:
            return None
        base, user, pw = kg.stored_credentials(ps, box)
    test = kg.probe_endpoint(base, user, pw, transport=transport)
    with session_scope() as db:
        ps = get_platform(db, for_update=True)
        if ps.kg_base_url != base:  # admin changed it meanwhile
            return None
        accepted = kg.is_write_accepted(ps, ps.kg_base_url, ps.kg_username)
        kg.apply_test_result(db, ps, test, background=True)
        if test.writable_repos and not accepted:
            log.warning("GraphDB account gained write access (%s); knowledge-graph queries are now blocked",
                        ", ".join(test.writable_repos))
    return test.outcome


async def resync_loop(box: SecretsBox, interval: float, transport=None) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(resync_once, box, transport)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("GraphDB resync failed")
