"""GraphDB endpoint + repositories: admin configuration, user listing, internal config for mcp-graphdb."""
import hmac
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Auth, current_user, require_admin
from ..errors import api_error
from ..models import KG_NOT_CONFIGURED, KgRepository, WriteAttempt
from ..services import audit
from ..services import kg_endpoint as kg
from ..services.platform import get_platform
from ..services.repositories import available_repositories

router = APIRouter(tags=["knowledge-graph"])


# ---------- schemas ----------

class EndpointIn(BaseModel):
    base_url: str
    username: str | None = None
    password: str | None = Field(default=None, description="omit to keep the stored password")
    accept_write_access: bool = Field(
        default=False, description="explicitly accept a write-capable account (the agent stays read-only)")


class RepoOut(BaseModel):
    id: str
    display_name: str
    description: str
    excluded: bool
    present: bool
    available: bool


class WriteAccessOut(BaseModel):
    accepted_by: str | None
    accepted_at: datetime | None
    repositories: list[str]


class EndpointOut(BaseModel):
    configured: bool
    base_url: str | None
    username: str | None
    password_set: bool
    status: str
    status_reason: str | None
    last_test_at: datetime | None
    repositories: list[RepoOut]
    write_access: WriteAccessOut | None = None  # set while a write-capable account is accepted


class RepoPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    excluded: bool | None = None


class PublicRepo(BaseModel):
    id: str
    display_name: str
    description: str


def _repo_out(r: KgRepository, healthy: bool) -> RepoOut:
    return RepoOut(id=r.id, display_name=r.display_name, description=r.description, excluded=r.excluded,
                   present=r.present, available=healthy and r.available)


def _endpoint_out(db: Session) -> EndpointOut:
    ps = get_platform(db)
    healthy = ps.kg_status == "ok"
    repos = list(db.scalars(select(KgRepository).order_by(KgRepository.id)))
    return EndpointOut(
        configured=ps.kg_base_url is not None,
        base_url=ps.kg_base_url,
        username=ps.kg_username,
        password_set=ps.kg_password_ciphertext is not None,
        status=ps.kg_status,
        status_reason=ps.kg_status_reason,
        last_test_at=ps.kg_last_test_at,
        repositories=[_repo_out(r, healthy) for r in repos],
        write_access=WriteAccessOut(accepted_by=ps.kg_write_accepted_by, accepted_at=ps.kg_write_accepted_at,
                                    repositories=list(ps.kg_writable_repos or []))
        if ps.kg_write_accepted_for else None,
    )


def _probe(request: Request, base_url, username, password) -> kg.EndpointTest:
    return kg.probe_endpoint(base_url, username, password, transport=request.app.state.kg_transport)


# ---------- admin: write attempts ----------

@router.get("/api/admin/write-attempts")
def list_write_attempts(auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    """The latest writes the query layer refused during answers (newest first)."""
    rows = db.scalars(select(WriteAttempt).order_by(WriteAttempt.created_at.desc(), WriteAttempt.id.desc()).limit(100))
    return [
        {"id": a.id, "user_id": a.user_id, "user_email": a.user_email, "conversation_id": a.conversation_id,
         "run_id": a.run_id, "tool": a.tool, "repository": a.repository, "query": a.query,
         "created_at": a.created_at}
        for a in rows
    ]


# ---------- admin: endpoint ----------

@router.get("/api/admin/kg-endpoint", response_model=EndpointOut)
def get_endpoint(auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    return _endpoint_out(db)


@router.put("/api/admin/kg-endpoint", response_model=EndpointOut)
async def put_endpoint(body: EndpointIn, request: Request, auth: Auth = Depends(require_admin),
                       db: Session = Depends(get_db)):
    box = request.app.state.secrets
    ps = get_platform(db)
    username = (body.username or "").strip() or None
    if body.password is not None:
        password = body.password
    elif ps.kg_password_ciphertext and username == ps.kg_username:
        password = box.decrypt(ps.kg_password_ciphertext)  # keep the stored password
    else:
        password = None
    base = kg.normalize_base_url(body.base_url)
    if base is None:
        raise api_error(400, kg.INVALID_URL, kg.MESSAGES[kg.INVALID_URL])

    test = await run_in_threadpool(_probe, request, base, username, password)
    if test.outcome != kg.OK:
        status = {kg.AUTH_FAILED: 400, kg.NOT_GRAPHDB: 400}.get(test.outcome, 502)
        raise api_error(status, test.outcome, test.message)
    newly_accepted = False
    if test.writable_repos:
        # Read-only by default: a write-capable account needs an explicit acceptance for this URL and username.
        if body.accept_write_access:
            newly_accepted = True
        elif not kg.is_write_accepted(ps, base, username):
            raise api_error(400, "write_access_refused", test.message,
                            writable_repositories=test.writable_repos, can_accept=True)

    ps = get_platform(db, for_update=True)
    changed_endpoint = ps.kg_base_url is not None and ps.kg_base_url != base
    ps.kg_base_url = base
    ps.kg_username = username
    ps.kg_password_ciphertext = box.encrypt(password) if password else None
    if changed_endpoint:  # different GraphDB: forget the old repository list
        db.query(KgRepository).delete()
        db.flush()
    if newly_accepted:
        kg.accept_write_access(ps, auth.user.email, test.writable_repos)
        audit.record(db, auth.user, "kg.write_access_accepted", "settings", base,
                     {"username": username, "writable_repositories": sorted(test.writable_repos)})
    kg.apply_test_result(db, ps, test, background=False)
    audit.record(db, auth.user, "kg.endpoint", "settings", base,
                 {"username": username, "repositories": [r.id for r in test.repositories if r.readable]})
    db.commit()
    return _endpoint_out(db)


@router.post("/api/admin/kg-endpoint/test")
async def retest_endpoint(request: Request, auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    ps = get_platform(db)
    if ps.kg_base_url is None:
        raise api_error(400, KG_NOT_CONFIGURED, "No GraphDB endpoint is configured yet.")
    base, user, pw = kg.stored_credentials(ps, request.app.state.secrets)
    test = await run_in_threadpool(_probe, request, base, user, pw)
    ps = get_platform(db, for_update=True)
    kg.apply_test_result(db, ps, test, background=False)
    db.commit()
    return {
        "outcome": test.outcome,
        "message": test.message,
        "repository_count": len([r for r in test.repositories if r.readable]),
        "writable_repositories": test.writable_repos,
        "endpoint": _endpoint_out(db).model_dump(mode="json"),
    }


# ---------- admin: repositories ----------

@router.get("/api/admin/kg-repositories", response_model=list[RepoOut])
def admin_repositories(auth: Auth = Depends(require_admin), db: Session = Depends(get_db)):
    return _endpoint_out(db).repositories


@router.patch("/api/admin/kg-repositories/{repo_id}", response_model=RepoOut)
def patch_repository(repo_id: str, body: RepoPatch, auth: Auth = Depends(require_admin),
                     db: Session = Depends(get_db)):
    repo = db.get(KgRepository, repo_id)
    if repo is None:
        raise api_error(404, "not_found", "Repository not found.")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(repo, k, v.strip() if isinstance(v, str) else v)
    if changes:
        audit.record(db, auth.user, "kg.repository", "repository", repo_id, changes)
    db.commit()
    return _repo_out(repo, get_platform(db).kg_status == "ok")


# ---------- users ----------

@router.get("/api/repositories", response_model=list[PublicRepo])
def list_repositories(user=Depends(current_user), db: Session = Depends(get_db)):
    return [PublicRepo(id=r.id, display_name=r.display_name, description=r.description)
            for r in available_repositories(db)]


# ---------- internal (mcp-graphdb) ----------

@router.get("/internal/kg-config", include_in_schema=False)
def internal_config(request: Request, db: Session = Depends(get_db)):
    expected = request.app.state.settings.mcp_token.get_secret_value()
    sent = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not sent or not hmac.compare_digest(sent, expected):
        raise api_error(401, "unauthorized", "Invalid internal token.")
    ps = get_platform(db)
    base, user, pw = kg.stored_credentials(ps, request.app.state.secrets)
    repos = available_repositories(db)  # empty unless the endpoint is healthy (never when unsafe)
    return {
        "status": ps.kg_status,
        "base_url": base,
        "username": user,
        "password": pw,
        "repositories": [{"id": r.id, "display_name": r.display_name, "description": r.description}
                         for r in repos],
    }
