"""Conversations, messages and agent runs (kg-agent-chat).

Every query is scoped to the signed-in owner; a missing and a foreign id both return 404.
"""
import json
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from .. import clock
from ..db import get_db
from ..deps import current_user, get_settings_dep
from ..errors import api_error
from ..models import Conversation, Message, Run, User
from ..services.agent_files import delete_session_files

router = APIRouter(tags=["chat"])

MAX_MESSAGE_CHARS = 20_000


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class MessageCreate(BaseModel):
    content: str


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def _conv_out(c: Conversation, active_run_id: str | None = None) -> dict:
    return {
        "id": c.id,
        "title": c.title,
        "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at),
        "active_run_id": active_run_id,
    }


def _tool_out(tc) -> dict:
    from ..agent.recorder import tool_display_name

    return {
        "id": tc.id,
        "tool": tool_display_name(tc.tool_name),
        "repository": tc.repository,
        "input": tc.input,
        "status": tc.status,
        "is_error": tc.is_error,
        "result_preview": tc.result_preview,
    }


def _msg_out(m: Message) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "status": m.status,
        "error_code": m.error_code,
        "error_message": m.error_message,
        "run_id": m.run_id,
        "created_at": _iso(m.created_at),
        "tool_calls": [_tool_out(tc) for tc in m.tool_calls],
    }


def _own_conversation(db: Session, user: User, conv_id: str) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.id == conv_id, Conversation.owner_id == user.id))
    if conv is None:
        raise api_error(404, "not_found", "Conversation not found.")
    return conv


def _own_run(db: Session, user: User, run_id: str) -> Run:
    run = db.scalar(select(Run).where(Run.id == run_id, Run.user_id == user.id))
    if run is None:
        raise api_error(404, "not_found", "Run not found.")
    return run


def _active_run(request: Request, conv_id: str) -> str | None:
    runs = request.app.state.runs.for_conversation(conv_id)
    return runs[0].run_id if runs else None


@router.post("/api/conversations", status_code=201)
def create_conversation(body: ConversationCreate | None = None, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    now = clock.now()
    title = " ".join((body.title or "").split()) if body and body.title else ""
    conv = Conversation(owner_id=user.id, title=title or "New conversation", title_is_custom=bool(title),
                        created_at=now, updated_at=now)
    db.add(conv)
    db.commit()
    return _conv_out(conv)


@router.get("/api/conversations")
def list_conversations(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convs = db.scalars(
        select(Conversation)
        .where(Conversation.owner_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    )
    return {"conversations": [_conv_out(c, _active_run(request, c.id)) for c in convs]}


@router.get("/api/conversations/{conv_id}")
def get_conversation(conv_id: str, request: Request, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    conv = _own_conversation(db, user, conv_id)
    return {**_conv_out(conv, _active_run(request, conv.id)), "messages": [_msg_out(m) for m in conv.messages]}


@router.patch("/api/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: ConversationRename, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    conv = _own_conversation(db, user, conv_id)
    title = " ".join(body.title.split())
    if not title:
        raise api_error(400, "invalid_title", "The title cannot be empty.")
    conv.title = title
    conv.title_is_custom = True
    db.commit()
    return _conv_out(conv)


@router.delete("/api/conversations/{conv_id}", status_code=204)
async def delete_conversation(conv_id: str, request: Request, user: User = Depends(current_user),
                              db: Session = Depends(get_db)):
    conv = _own_conversation(db, user, conv_id)
    await request.app.state.runs.cancel_conversation_runs(conv.id, "conversation_deleted")
    db.expire_all()  # the stopped run may have just stored a new session id
    conv = _own_conversation(db, user, conv_id)
    sdk_session_id = conv.sdk_session_id
    db.delete(conv)
    db.commit()
    delete_session_files(get_settings_dep(request), user.id, sdk_session_id)
    return Response(status_code=204)


@router.post("/api/conversations/{conv_id}/messages", status_code=202)
async def post_message(conv_id: str, body: MessageCreate, request: Request, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    content = body.content.strip()
    if not content:
        raise api_error(400, "empty_message", "Type a message first.")
    if len(content) > MAX_MESSAGE_CHARS:
        raise api_error(400, "message_too_long", f"Messages are limited to {MAX_MESSAGE_CHARS} characters.")
    conv = _own_conversation(db, user, conv_id)
    manager = request.app.state.run_manager
    manager.preflight(db, user)
    # No await between preflight and start: the run limits cannot race on the event loop.
    state, user_msg, asst_msg = manager.start(db, user, conv, content)
    return {"run_id": state.run_id, "user_message": _msg_out(user_msg), "assistant_message": _msg_out(asst_msg)}


def _terminal_from_db(db: Session, run: Run) -> dict:
    msg = db.scalar(select(Message).where(Message.run_id == run.id, Message.role == "assistant"))
    if run.status == "completed":
        return {"type": "run_completed", "seq": 1}
    if run.status == "stopped":
        return {"type": "run_stopped", "reason": run.error_code or "user",
                "message": msg.error_message if msg else None, "seq": 1}
    return {"type": "run_failed", "code": (msg.error_code if msg else None) or "internal_error",
            "message": msg.error_message if msg else None, "seq": 1}


@router.get("/api/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """SSE stream of a run. Reattach with the Last-Event-ID header (or ?after=N)."""
    run = _own_run(db, user, run_id)
    raw_after = request.headers.get("last-event-id") or request.query_params.get("after") or "0"
    try:
        after = max(0, int(raw_after))
    except ValueError:
        after = 0
    manager = request.app.state.run_manager
    state = manager.get_state(run.id)
    terminal = None if state is not None else _terminal_from_db(db, run)
    db.close()

    async def gen():
        if state is None:
            if after < terminal["seq"]:
                yield {"event": terminal["type"], "id": str(terminal["seq"]), "data": json.dumps(terminal)}
            return
        async for ev in manager.subscribe(state, after):
            if await request.is_disconnected():
                return
            yield {"event": ev["type"], "id": str(ev["seq"]), "data": json.dumps(ev)}

    return EventSourceResponse(gen(), ping=15, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/runs/{run_id}/stop", status_code=202)
async def stop_run(run_id: str, request: Request, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    run = _own_run(db, user, run_id)
    db.close()
    await request.app.state.run_manager.stop(run.id, "user")
    return {"run_id": run_id, "stopping": True}
