"""GraphDB endpoint connection test, repository sync and the read-only enforcement."""
import hashlib
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..models import KG_NOT_CONFIGURED, KG_OK, KG_UNSAFE, KgRepository, PlatformSettings
from .secrets_box import SecretsBox

OK = "ok"
AUTH_FAILED = "auth_failed"
UNREACHABLE = "unreachable"
NOT_GRAPHDB = "not_graphdb"
INVALID_URL = "invalid_url"

MESSAGES = {
    OK: "Connected.",
    AUTH_FAILED: "GraphDB rejected these credentials.",
    UNREACHABLE: "The endpoint could not be reached.",
    NOT_GRAPHDB: "The URL does not appear to be a GraphDB endpoint.",
    INVALID_URL: "Enter an http(s) URL, for example https://graphdb.example.org.",
}
UNVERIFIED_MESSAGE = (
    "Could not verify that this GraphDB account is read-only (its permissions could not be read). "
    "A read-only GraphDB account with GraphDB security enabled is required."
)
WRITABLE_MESSAGE = (
    "This account can write to the knowledge graph ({repos}). A read-only GraphDB account is recommended: "
    "create a user with read access only (and enable GraphDB security if it is off). "
    "If that is not possible, you can explicitly accept write access; the platform still only runs read queries."
)
WRITE_ACCEPTED_REASON = (
    "This account can write to the knowledge graph ({repos}). Write access was accepted by {by}; only the "
    "platform's query layer keeps the assistant read-only."
)


@dataclass
class RepoInfo:
    id: str
    title: str
    readable: bool
    writable: bool


@dataclass
class EndpointTest:
    outcome: str
    repositories: list[RepoInfo] = field(default_factory=list)
    unverified: bool = False  # the account's permissions could not be read

    @property
    def writable_repos(self) -> list[str]:
        return [r.id for r in self.repositories if r.writable]

    @property
    def message(self) -> str:
        if self.outcome == OK and self.unverified:
            return UNVERIFIED_MESSAGE
        if self.outcome == OK and self.writable_repos:
            return WRITABLE_MESSAGE.format(repos=", ".join(self.writable_repos))
        return MESSAGES[self.outcome]


def normalize_base_url(url: str) -> str | None:
    url = url.strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        return None
    return url


_WRITE_ROLES = {"ROLE_ADMIN", "ROLE_REPO_MANAGER"}


def writable_from_authorities(authorities: list[str], repo_ids: list[str]) -> list[str]:
    """Repositories an account can write, from its GraphDB authorities.

    GraphDB's /rest/repositories `writable` flag describes the repository, not the account, so the
    account's own authorities are the source of truth.
    """
    auth = set(authorities)
    if auth & _WRITE_ROLES or "WRITE_REPO_*" in auth:
        return list(repo_ids)
    return [r for r in repo_ids if f"WRITE_REPO_{r}" in auth]


def _authorities(c: httpx.Client, base: str, auth) -> list[str] | None:
    """The account's authorities, or None when they cannot be determined.

    Security off -> every account (and anonymous) can write: report a write role.
    """
    sec = c.get(f"{base}/rest/security", auth=auth, headers={"Accept": "application/json"})
    if sec.status_code == 200 and sec.text.strip() == "false":
        return ["ROLE_ADMIN"]  # GraphDB security disabled: anyone can write
    if auth is None:
        fa = c.get(f"{base}/rest/security/free-access", headers={"Accept": "application/json"})
        if fa.status_code != 200:
            return None
        body = fa.json()
        return list(body.get("authorities") or []) if body.get("enabled") else []
    me = c.get(f"{base}/rest/security/authenticated-user", auth=auth, headers={"Accept": "application/json"})
    if me.status_code != 200:
        return None
    try:
        body = me.json()
    except ValueError:
        return None
    auths = body.get("authorities", body.get("grantedAuthorities"))
    return list(auths) if isinstance(auths, list) else None


def probe_endpoint(
    base_url: str, username: str | None, password: str | None, *, transport: httpx.BaseTransport | None = None,
    timeout: float = 15.0,
) -> EndpointTest:
    """Read-only probe: list repositories and determine which ones this account could write to."""
    base = normalize_base_url(base_url)
    if base is None:
        return EndpointTest(INVALID_URL)
    auth = httpx.BasicAuth(username, password or "") if username else None
    try:
        with httpx.Client(transport=transport, timeout=timeout, follow_redirects=False) as c:
            r = c.get(f"{base}/rest/repositories", auth=auth, headers={"Accept": "application/json"})
            if r.status_code in (401, 403):
                return EndpointTest(AUTH_FAILED)
            if r.status_code != 200:
                return EndpointTest(NOT_GRAPHDB if r.status_code < 500 else UNREACHABLE)
            try:
                data = r.json()
            except ValueError:
                return EndpointTest(NOT_GRAPHDB)
            if not isinstance(data, list) or not all(isinstance(x, dict) and "id" in x and "readable" in x for x in data):
                return EndpointTest(NOT_GRAPHDB)
            ids = [str(x["id"]) for x in data]
            authorities = _authorities(c, base, auth)
    except httpx.HTTPError:
        return EndpointTest(UNREACHABLE)
    if authorities is None:
        # Cannot prove the account is read-only: treat it as write-capable (refused).
        writable = set(ids)
        unverified = True
    else:
        writable = set(writable_from_authorities(authorities, ids))
        unverified = False
    repos = [RepoInfo(id=str(x["id"]), title=str(x.get("title") or ""), readable=bool(x["readable"]),
                      writable=str(x["id"]) in writable) for x in data]
    return EndpointTest(OK, repos, unverified=unverified)


def sync_repositories(db: Session, test: EndpointTest) -> None:
    """Readable repositories are present (new ones available by default); others are marked not present."""
    now = clock.now()
    readable = {r.id: r for r in test.repositories if r.readable}
    existing = {r.id: r for r in db.scalars(select(KgRepository))}
    for rid, info in readable.items():
        row = existing.get(rid)
        if row is None:
            db.add(KgRepository(id=rid, display_name=rid, description=info.title or "", excluded=False,
                                present=True, last_seen_at=now))
        else:
            row.present = True
            row.last_seen_at = now
    for rid, row in existing.items():
        if rid not in readable:
            row.present = False


def stored_credentials(ps: PlatformSettings, box: SecretsBox) -> tuple[str | None, str | None, str | None]:
    pw = box.decrypt(ps.kg_password_ciphertext) if ps.kg_password_ciphertext else None
    return ps.kg_base_url, ps.kg_username, pw


def acceptance_key(base_url: str | None, username: str | None) -> str:
    """Binds a write-access acceptance to one endpoint URL and username."""
    return hashlib.sha256(f"{base_url or ''}\n{username or ''}".encode()).hexdigest()


def is_write_accepted(ps: PlatformSettings, base_url: str | None, username: str | None) -> bool:
    return ps.kg_write_accepted_for is not None and ps.kg_write_accepted_for == acceptance_key(base_url, username)


def accept_write_access(ps: PlatformSettings, actor_email: str, repos: list[str]) -> None:
    """Record the admin's explicit acceptance for the endpoint and account now saved in `ps`."""
    ps.kg_write_accepted_for = acceptance_key(ps.kg_base_url, ps.kg_username)
    ps.kg_write_accepted_by = actor_email
    ps.kg_write_accepted_at = clock.now()
    ps.kg_writable_repos = sorted(repos)


def clear_write_acceptance(ps: PlatformSettings) -> None:
    ps.kg_write_accepted_for = None
    ps.kg_write_accepted_by = None
    ps.kg_write_accepted_at = None
    ps.kg_writable_repos = None


def apply_test_result(db: Session, ps: PlatformSettings, test: EndpointTest, *, background: bool) -> None:
    """Update endpoint status from a test of the *saved* configuration.

    - Write access with an acceptance for this URL and username: usable (`ok`), writable list updated.
    - Write access without one: the endpoint becomes `unsafe` and no repository is served.
    - Read-only: any acceptance is cleared.
    - Background checks never clear `unsafe`; an explicit admin test that passes (or an acceptance) does.
    - Transient failures (unreachable) keep the current status and repository list.
    """
    ps.kg_last_test_at = clock.now()
    if test.outcome == OK:
        if test.writable_repos:
            if is_write_accepted(ps, ps.kg_base_url, ps.kg_username):
                ps.kg_writable_repos = sorted(test.writable_repos)
                sync_repositories(db, test)
                if ps.kg_status == KG_UNSAFE and background:
                    return
                ps.kg_status = KG_OK
                ps.kg_status_reason = WRITE_ACCEPTED_REASON.format(
                    repos=", ".join(ps.kg_writable_repos), by=ps.kg_write_accepted_by)
                return
            ps.kg_status = KG_UNSAFE
            ps.kg_status_reason = test.message
            return
        clear_write_acceptance(ps)
        sync_repositories(db, test)
        if ps.kg_status == KG_UNSAFE and background:
            return
        ps.kg_status = KG_OK
        ps.kg_status_reason = None
    elif test.outcome == AUTH_FAILED:
        ps.kg_status_reason = MESSAGES[AUTH_FAILED]
    else:
        ps.kg_status_reason = test.message


__all__ = [
    "OK", "AUTH_FAILED", "UNREACHABLE", "NOT_GRAPHDB", "INVALID_URL", "EndpointTest", "RepoInfo",
    "probe_endpoint", "sync_repositories", "stored_credentials", "apply_test_result", "normalize_base_url",
    "acceptance_key", "is_write_accepted", "accept_write_access", "clear_write_acceptance",
    "KG_NOT_CONFIGURED",
]
