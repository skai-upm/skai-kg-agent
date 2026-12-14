"""Maps Claude Agent SDK messages to SSE events and DB rows for one run (design D4).

Events (the `type` field):
  run_started, text_delta{text}, tool_call_started{id, tool, repository, input},
  tool_call_finished{id, status, is_error, preview}, run_completed, run_failed{code, message},
  run_stopped{reason, message}.
"""
import json
import logging
from collections.abc import Callable
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    RateLimitEvent,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from .. import clock
from ..db import session_scope
from ..models import Message, ToolCall, User, WriteAttempt
from .options import MCP_SERVER, foreign_auth_source

log = logging.getLogger(__name__)

TOOL_PREFIX = f"mcp__{MCP_SERVER}__"
# Contract with mcp-graphdb (errors.WRITE_REFUSED_MARKER): the query layer refused a write.
WRITE_REFUSED_MARKER = "Write refused:"
PREVIEW_ROWS = 50
PREVIEW_CHARS = 20_000

Emit = Callable[[dict], None]


def tool_display_name(name: str) -> str:
    return name[len(TOOL_PREFIX):] if name.startswith(TOOL_PREFIX) else name


def _result_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(item.get("text", ""))
    return "\n".join(parts)


def make_preview(content: Any) -> dict | str:
    """A bounded preview of a tool result: parsed JSON (rows/triples capped) or truncated text."""
    text = _result_text(content)
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return text[:PREVIEW_CHARS]
    if isinstance(data, dict):
        for key in ("rows", "triples", "matches", "named_graphs", "repositories", "outgoing", "incoming", "classes", "properties"):
            val = data.get(key)
            if isinstance(val, list) and len(val) > PREVIEW_ROWS:
                data = {**data, key: val[:PREVIEW_ROWS], "preview_truncated": True}
    if len(json.dumps(data)) > PREVIEW_CHARS:
        return text[:PREVIEW_CHARS]
    return data


def _usage_dict(usage: Any) -> dict:
    return dict(usage) if isinstance(usage, dict) else {}


class RunRecorder:
    """Consumes SDK messages; emits events and persists the assistant message and tool calls."""

    def __init__(self, *, assistant_message_id: str, emit: Emit, user_id: str | None = None,
                 conversation_id: str | None = None, run_id: str | None = None) -> None:
        self.assistant_message_id = assistant_message_id
        self.emit = emit
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.run_id = run_id
        self.write_refused = False  # the query layer refused a write during this run
        self.text = ""
        self.saw_stream = False
        self.produced_output = False
        self.sdk_session_id: str | None = None
        self.result: ResultMessage | None = None
        self.assistant_error: str | None = None
        self.foreign_auth_source: str | None = None  # set when init shows a non-token credential
        self.rate_limit_resets_at: int | None = None  # unix time, from a rejected rate-limit event
        self._tool_seq = 0
        self._tool_ids: dict[str, str] = {}  # tool_use_id -> ToolCall.id
        self._usage_by_message: dict[str, dict] = {}

    # ---- text ---------------------------------------------------------------------------------
    def _append_text(self, chunk: str) -> None:
        if not chunk:
            return
        self.text += chunk
        self.produced_output = True
        self.emit({"type": "text_delta", "text": chunk})

    def _start_text_block(self) -> None:
        if self.text and not self.text.endswith("\n\n"):
            self._append_text("\n\n" if not self.text.endswith("\n") else "\n")

    def _on_stream_event(self, ev: StreamEvent) -> None:
        if ev.parent_tool_use_id:
            return
        e = ev.event or {}
        etype = e.get("type")
        if etype == "content_block_start" and (e.get("content_block") or {}).get("type") == "text":
            self.saw_stream = True
            self._start_text_block()
        elif etype == "content_block_delta":
            delta = e.get("delta") or {}
            if delta.get("type") == "text_delta":
                self.saw_stream = True
                self._append_text(delta.get("text", ""))

    # ---- tool calls ---------------------------------------------------------------------------
    def _on_tool_use(self, block: ToolUseBlock) -> None:
        if block.id in self._tool_ids:
            return
        self._tool_seq += 1
        inp = block.input if isinstance(block.input, dict) else {}
        repo = inp.get("repository") if isinstance(inp.get("repository"), str) else None
        with session_scope() as db:
            msg = db.get(Message, self.assistant_message_id)
            if msg is not None:
                msg.content = self.text  # checkpoint the text so far
            tc = ToolCall(
                message_id=self.assistant_message_id,
                seq=self._tool_seq,
                tool_use_id=block.id,
                tool_name=block.name,
                repository=repo,
                input=inp,
                status="running",
                created_at=clock.now(),
            )
            db.add(tc)
            db.flush()
            self._tool_ids[block.id] = tc.id
        self.produced_output = True
        self.emit(
            {
                "type": "tool_call_started",
                "id": self._tool_ids[block.id],
                "tool": tool_display_name(block.name),
                "repository": repo,
                "input": inp,
            }
        )

    def _on_tool_result(self, block: ToolResultBlock) -> None:
        tc_id = self._tool_ids.get(block.tool_use_id)
        if tc_id is None:
            return
        is_error = bool(block.is_error)
        preview = make_preview(block.content)
        status = "failed" if is_error else "done"
        refused = is_error and WRITE_REFUSED_MARKER in _result_text(block.content)
        with session_scope() as db:
            tc = db.get(ToolCall, tc_id)
            if tc is not None:
                tc.result_preview = preview
                tc.is_error = is_error
                tc.status = status
            if refused:
                self.write_refused = True
                user = db.get(User, self.user_id) if self.user_id else None
                inp = tc.input if tc is not None and isinstance(tc.input, dict) else {}
                db.add(WriteAttempt(
                    user_id=user.id if user else None,
                    user_email=user.email if user else "unknown",
                    conversation_id=self.conversation_id,
                    run_id=self.run_id,
                    tool=tool_display_name(tc.tool_name) if tc is not None else "unknown",
                    repository=tc.repository if tc is not None else None,
                    query=str(inp.get("query") or inp)[:20_000],
                    created_at=clock.now(),
                ))
                log.warning("write attempt refused in run %s (user %s)", self.run_id, self.user_id)
        self.emit(
            {"type": "tool_call_finished", "id": tc_id, "status": status, "is_error": is_error, "preview": preview}
        )

    def unfinished_tool_call_ids(self) -> list[str]:
        return list(self._tool_ids.values())

    # ---- dispatch -----------------------------------------------------------------------------
    def handle(self, msg: Any) -> None:
        if isinstance(msg, StreamEvent):
            self._on_stream_event(msg)
        elif isinstance(msg, AssistantMessage):
            if msg.parent_tool_use_id:
                return
            if msg.error:
                self.assistant_error = str(msg.error)
            if msg.message_id and msg.usage:
                self._usage_by_message[msg.message_id] = _usage_dict(msg.usage)
            if msg.session_id:
                self.sdk_session_id = msg.session_id
            for block in msg.content:
                if isinstance(block, TextBlock) and not self.saw_stream:
                    self._start_text_block()
                    self._append_text(block.text)
                elif isinstance(block, ToolUseBlock):
                    self._on_tool_use(block)
        elif isinstance(msg, UserMessage):
            if msg.parent_tool_use_id or isinstance(msg.content, str):
                return
            for block in msg.content:
                if isinstance(block, ToolResultBlock):
                    self._on_tool_result(block)
        elif isinstance(msg, RateLimitEvent):
            info = msg.rate_limit_info
            if info.status == "rejected" and info.resets_at:
                self.rate_limit_resets_at = int(info.resets_at)
        elif isinstance(msg, SystemMessage):
            self.foreign_auth_source = self.foreign_auth_source or foreign_auth_source(msg)
            if msg.subtype == "init" and isinstance(msg.data, dict) and msg.data.get("session_id"):
                self.sdk_session_id = msg.data["session_id"]
        elif isinstance(msg, ResultMessage):
            self.result = msg
            if msg.session_id:
                self.sdk_session_id = msg.session_id

    # ---- outcome ------------------------------------------------------------------------------
    def usage(self) -> dict | None:
        """Usage from the result, or summed per API message when the run ended without one."""
        if self.result is not None and self.result.usage:
            return _usage_dict(self.result.usage)
        if not self._usage_by_message:
            return None
        total: dict[str, int] = {}
        for u in self._usage_by_message.values():
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                total[k] = total.get(k, 0) + int(u.get(k) or 0)
        return total

    def cost_usd(self) -> float:
        return float(self.result.total_cost_usd or 0.0) if self.result is not None else 0.0
