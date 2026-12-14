"""Fetches the admin-managed GraphDB configuration from the backend (cached)."""
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from .errors import KGUnavailable


@dataclass(frozen=True)
class RepoMeta:
    id: str
    display_name: str
    description: str


@dataclass(frozen=True)
class KgConfig:
    status: str
    base_url: str | None
    username: str | None
    password: str | None
    repositories: dict[str, RepoMeta] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.status == "ok" and bool(self.base_url)


class ConfigClient:
    def __init__(
        self,
        backend_url: str,
        token: str,
        ttl_seconds: float = 30.0,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self._url = backend_url.rstrip("/") + "/internal/kg-config"
        self._token = token
        self._ttl = ttl_seconds
        self._transport = transport
        self._now = monotonic
        self._cached: KgConfig | None = None
        self._fetched_at = 0.0

    async def get(self) -> KgConfig:
        if self._cached is not None and self._now() - self._fetched_at < self._ttl:
            return self._cached
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as c:
                r = await c.get(self._url, headers={"Authorization": f"Bearer {self._token}"})
            r.raise_for_status()
            d = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            if self._cached is not None:  # keep serving the last known configuration briefly
                return self._cached
            raise KGUnavailable("configuration could not be loaded") from exc
        cfg = KgConfig(
            status=d.get("status", "not_configured"),
            base_url=d.get("base_url"),
            username=d.get("username"),
            password=d.get("password"),
            repositories={
                x["id"]: RepoMeta(x["id"], x.get("display_name") or x["id"], x.get("description") or "")
                for x in d.get("repositories", [])
            },
        )
        self._cached, self._fetched_at = cfg, self._now()
        return cfg
