"""Agent run manager (design D3-D5).

One background task per run. Limits: one active run per user and MAX_CONCURRENT_RUNS overall
(refused, never queued), the turn cap, and a wall-clock timeout. Runs keep an in-memory event
buffer so the SSE stream can reattach; run state is in memory, so the backend is single-replica.
"""
import asyncio
import contextlib
import dataclasses
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock
from ..config import Settings
from ..db import session_scope
from ..errors import api_error
from ..models import Conversation, Message, Run, ToolCall, User
from ..routers.status import MSG_UNAVAILABLE, chat_readiness
from ..services.agent_files import session_file_exists
from ..services.license import apply_run_error, load_license
from ..services.repositories import available_repositories
from ..services.secrets_box import SecretsBox
from ..services.usage import quota_state, record_run_usage
from .options import build_options
from .prompt import RepoInfo, repos_fingerprint, repository_change_notice
from .recorder import RunRecorder
from .registry import ActiveRun, RunRegistry

log = logging.getLogger(__name__)

TERMINAL = {"run_completed", "run_failed", "run_stopped"}
STOP_GRACE_SECONDS = 5.0
BUFFER_KEEP_SECONDS = 600.0
REPLAY_CHAR_BUDGET = 24_000

# SDK error (admin-visible, stored on the run) -> (user code, user message).
MSG_BUSY = "The assistant is busy right now. Please try again in a minute."
MSG_BUSY_LIMIT = "The Claude subscription's usage limit has been reached."
MSG_ERROR = "The assistant could not answer this message. Please try again."
SDK_ERRORS: dict[str, tuple[str, str]] = {
    "authentication_failed": ("assistant_unavailable", MSG_UNAVAILABLE),
    "billing_error": ("assistant_unavailable", MSG_UNAVAILABLE),
    "rate_limit": ("assistant_busy", MSG_BUSY),
    "invalid_request": ("assistant_error", MSG_ERROR),
    "server_error": ("assistant_error", MSG_ERROR),
    "unknown": ("assistant_error", MSG_ERROR),
}
AUTH_SOURCE_MISMATCH = "auth_source_mismatch"  # the CLI would have used a credential other than the token


class ForeignCredentialError(RuntimeError):
    """The agent process reported a credential source other than the subscription token."""


HTTP_TO_SDK_ERROR = {401: "authentication_failed", 403: "authentication_failed", 402: "billing_error",
                     429: "rate_limit", 400: "invalid_request"}
STOP_MESSAGES = {
    "user": "Stopped.",
    "account_deactivated": "Stopped because the account was deactivated.",
    "account_deleted": "Stopped because the account was deleted.",
    "conversation_deleted": "Stopped because the conversation was deleted.",
    "turn_limit": "The answer reached the maximum number of steps and was stopped. "
                  "Ask a narrower question or continue in a new message.",
}
MSG_TIMEOUT = "The answer took too long and was stopped. Try a narrower question."
WRITE_REFUSED = "write_refused"
MSG_WRITE_REFUSED = "The assistant can only read the knowledge graph; it cannot change it."
MSG_INTERNAL = "Something went wrong while answering. Please try again."


class AgentDriver(Protocol):
    def stream(self, prompt: str) -> AsyncIterator[Any]: ...
    async def interrupt(self) -> None: ...


DriverFactory = Callable[[ClaudeAgentOptions], AgentDriver]


class SdkDriver:
    """Runs one prompt in a Claude Code subprocess; disconnecting kills the process."""

    def __init__(self, options: ClaudeAgentOptions) -> None:
        self._client = ClaudeSDKClient(options)
        self._connected = False

    async def stream(self, prompt: str) -> AsyncIterator[Any]:
        await self._client.connect()
        self._connected = True
        try:
            await self._client.query(prompt)
            async for msg in self._client.receive_response():
                yield msg
        finally:
            self._connected = False
            with contextlib.suppress(Exception):
                await self._client.disconnect()

    async def interrupt(self) -> None:
        if self._connected:
            await self._client.interrupt()


@dataclass
class RunState:
    run_id: str
    user_id: str
    conversation_id: str
    assistant_message_id: str
    events: list[dict] = field(default_factory=list)
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)
    done: bool = False
    finished_mono: float | None = None
    stop_reason: str | None = None
    driver: AgentDriver | None = None
    task: asyncio.Task | None = None


def derive_title(text: str, limit: int = 60) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def build_replay_prompt(history: list[tuple[str, str]], new_message: str) -> str:
    """A compact replay of the stored conversation, used when the SDK session cannot be resumed."""
    parts: list[str] = []
    used = 0
    for role, content in reversed(history):
        if not content.strip():
            continue
        line = f"{'User' if role == 'user' else 'Assistant'}: {content.strip()}"
        if used + len(line) > REPLAY_CHAR_BUDGET:
            break
        parts.append(line)
        used += len(line)
    if not parts:
        return new_message
    earlier = "\n\n".join(reversed(parts))
    return (
        "This conversation started earlier; its stored transcript (your earlier tool calls are not "
        "included) is below. Continue it.\n<earlier_conversation>\n"
        f"{earlier}\n</earlier_conversation>\n\nThe user's new message:\n{new_message}"
    )


class RunManager:
    def __init__(
        self,
        settings: Settings,
        registry: RunRegistry,
        secrets: SecretsBox,
        driver_factory: DriverFactory = SdkDriver,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.secrets = secrets
        self.driver_factory = driver_factory
        self._states: dict[str, RunState] = {}

    # ---- pre-run checks (the request handler calls these, in order) ---------------------------
    def preflight(self, db: Session, user: User) -> None:
        if self.registry.for_user(user.id):
            raise api_error(409, "run_in_progress",
                            "An answer is still in progress. Wait for it to finish or stop it first.")
        if len(self.registry._runs) >= self.settings.max_concurrent_runs:
            raise api_error(503, "platform_busy",
                            "The assistant is handling too many requests right now. Please try again shortly.")
        code, message = chat_readiness(db)  # license -> repositories
        if code:
            raise api_error(503, code, message)
        q = quota_state(db, user)
        if q.exhausted:
            raise api_error(429, "quota_exceeded",
                            "You have used your daily allowance. It resets at "
                            f"{q.resets_at.strftime('%H:%M')} UTC.",
                            resets_at=q.resets_at.isoformat(), used_today=q.used_today, quota=q.quota)

    # ---- start --------------------------------------------------------------------------------
    def start(self, db: Session, user: User, conv: Conversation, content: str) -> tuple[RunState, Message, Message]:
        """Persist the user message, an assistant placeholder and the run, then launch it.

        Must be called right after preflight() with no await in between (single event loop), so
        the per-user and global limits cannot race.
        """
        self._gc()
        history = [(m.role, m.content) for m in conv.messages]
        seq = (conv.messages[-1].seq if conv.messages else 0) + 1
        now = clock.now()
        run = Run(user_id=user.id, conversation_id=conv.id, status="running", started_at=now)
        db.add(run)
        db.flush()
        user_msg = Message(conversation_id=conv.id, seq=seq, role="user", content=content, created_at=now)
        asst_msg = Message(conversation_id=conv.id, seq=seq + 1, role="assistant", content="",
                           status="running", run_id=run.id, created_at=now)
        db.add_all([user_msg, asst_msg])
        if not history and not conv.title_is_custom:
            conv.title = derive_title(content)
        conv.updated_at = now
        db.commit()

        state = RunState(run_id=run.id, user_id=user.id, conversation_id=conv.id,
                         assistant_message_id=asst_msg.id)
        self._states[run.id] = state
        self.registry.add(ActiveRun(run_id=run.id, user_id=user.id, conversation_id=conv.id,
                                    stop=lambda reason, rid=run.id: self.stop(rid, reason)))
        self._emit(state, {"type": "run_started", "run_id": run.id, "message_id": asst_msg.id})
        state.task = asyncio.create_task(
            self._execute(state, content, conv.sdk_session_id, history), name=f"run-{run.id}"
        )
        return state, user_msg, asst_msg

    # ---- events -------------------------------------------------------------------------------
    def _emit(self, state: RunState, event: dict) -> None:
        event = {**event, "seq": len(state.events) + 1}
        state.events.append(event)

        async def notify() -> None:
            async with state.cond:
                state.cond.notify_all()

        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(notify())

    def get_state(self, run_id: str) -> RunState | None:
        return self._states.get(run_id)

    async def subscribe(self, state: RunState, after: int = 0) -> AsyncIterator[dict]:
        """Yield buffered events after `after`, then live ones, until the run's terminal event."""
        idx = max(0, after)
        while True:
            while idx < len(state.events):
                ev = state.events[idx]
                idx += 1
                yield ev
                if ev["type"] in TERMINAL:
                    return
            if state.done:
                return
            async with state.cond:
                if idx >= len(state.events) and not state.done:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(state.cond.wait(), timeout=15)

    def _gc(self) -> None:
        cutoff = time.monotonic() - BUFFER_KEEP_SECONDS
        for rid in [r for r, s in self._states.items() if s.done and (s.finished_mono or 0) < cutoff]:
            self._states.pop(rid, None)

    # ---- stop ---------------------------------------------------------------------------------
    async def stop(self, run_id: str, reason: str) -> None:
        state = self._states.get(run_id)
        if state is None or state.done:
            return
        if state.stop_reason is None:
            state.stop_reason = reason
        if state.driver is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(state.driver.interrupt(), timeout=2)
        task = state.task
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=STOP_GRACE_SECONDS)
        except TimeoutError:
            task.cancel()  # kills the subprocess (driver disconnect)
            with contextlib.suppress(BaseException):
                await asyncio.wait_for(task, timeout=STOP_GRACE_SECONDS)
        except BaseException:  # noqa: BLE001 - the task's own errors are handled inside it
            pass

    # ---- execution ----------------------------------------------------------------------------
    async def _drive(self, state: RunState, recorder: RunRecorder, prompt: str, options: ClaudeAgentOptions) -> None:
        if state.stop_reason:
            return
        driver = self.driver_factory(options)
        state.driver = driver
        stream = driver.stream(prompt)
        try:
            async for msg in stream:
                recorder.handle(msg)
                if recorder.foreign_auth_source:
                    # init precedes any API call: end the process before another credential is used.
                    raise ForeignCredentialError(recorder.foreign_auth_source)
                if recorder.write_refused and state.stop_reason is None:
                    # A write attempt ends the answer at once; closing the stream kills the process.
                    state.stop_reason = WRITE_REFUSED
                    break
                if state.stop_reason and recorder.result is not None:
                    break
        finally:
            state.driver = None
            with contextlib.suppress(Exception):
                await stream.aclose()

    async def _execute(self, state: RunState, content: str, resume: str | None,
                       history: list[tuple[str, str]]) -> None:
        recorder = RunRecorder(assistant_message_id=state.assistant_message_id,
                               emit=lambda e: self._emit(state, e), user_id=state.user_id,
                               conversation_id=state.conversation_id, run_id=state.run_id)
        exc_code: str | None = None
        used_generation: int | None = None
        try:
            with session_scope() as db:
                loaded = load_license(db, self.secrets)
                used_generation = loaded.generation if loaded else None
                repos = [RepoInfo(r.id, r.display_name, r.description) for r in available_repositories(db)]
                conv = db.get(Conversation, state.conversation_id)
                seen_fp = conv.repos_fingerprint if conv else None
            if loaded is None or not repos:
                exc_code = "assistant_not_configured" if loaded is None else "no_knowledge_graph"
            else:
                fingerprint = repos_fingerprint(repos)
                if history and seen_fp != fingerprint:
                    content = repository_change_notice(repos) + content
                prompt = content
                if resume and not session_file_exists(self.settings, state.user_id, resume):
                    resume, prompt = None, build_replay_prompt(history, content)
                async with asyncio.timeout(self.settings.run_timeout_seconds):
                    opts = build_options(self.settings, user_id=state.user_id, oauth_token=loaded.token,
                                         repos=repos, resume=resume, conversation_id=state.conversation_id)
                    del loaded
                    try:
                        await self._drive(state, recorder, prompt, opts)
                    except ForeignCredentialError:
                        raise
                    except Exception:
                        if not resume or recorder.produced_output or state.stop_reason:
                            raise
                        log.warning("run %s: resume failed, replaying stored history", state.run_id)
                        recorder.result = None
                    if (resume and not recorder.produced_output and not state.stop_reason
                            and (recorder.result is None or recorder.result.is_error)):
                        # The SDK session could not be resumed: start a new one seeded with a replay.
                        recorder.result = None
                        recorder.assistant_error = None
                        recorder.sdk_session_id = None
                        fresh = dataclasses.replace(opts, resume=None)
                        await self._drive(state, recorder, build_replay_prompt(history, content), fresh)
                # Remember what the agent was told only once it really answered: a run that ended on an
                # SDK error (whose synthetic text counts as output) must announce the change again.
                if recorder.produced_output and recorder.assistant_error is None:
                    with session_scope() as db:
                        conv = db.get(Conversation, state.conversation_id)
                        if conv is not None:
                            conv.repos_fingerprint = fingerprint
        except TimeoutError:
            if state.stop_reason is None:
                state.stop_reason = "timeout"
        except asyncio.CancelledError:
            if state.stop_reason is None:
                state.stop_reason = "user"
        except ForeignCredentialError as exc:
            log.error("run %s aborted: the agent process reported credential source %r instead of the "
                      "subscription token; check the host environment", state.run_id, str(exc))
            exc_code = AUTH_SOURCE_MISMATCH
        except Exception:
            log.exception("run %s failed", state.run_id)
            exc_code = "internal_error"
        finally:
            try:
                self._finalize(state, recorder, exc_code, used_generation)
            except Exception:  # e.g. the account was deleted meanwhile
                log.exception("run %s: could not save the outcome", state.run_id)
                self._finish(state, {"type": "run_failed", "code": "internal_error", "message": MSG_INTERNAL})

    def _outcome(self, state: RunState, rec: RunRecorder, exc_code: str | None) -> tuple[str, str | None, str | None, str | None, dict]:
        """(status, admin_code, user_code, user_message, terminal_event)."""
        reason = state.stop_reason
        if reason == WRITE_REFUSED:
            return "failed", WRITE_REFUSED, WRITE_REFUSED, MSG_WRITE_REFUSED, {
                "type": "run_failed", "code": WRITE_REFUSED, "message": MSG_WRITE_REFUSED}
        if reason == "timeout":
            return "failed", "run_timeout", "run_timeout", MSG_TIMEOUT, {
                "type": "run_failed", "code": "run_timeout", "message": MSG_TIMEOUT}
        if reason:
            msg = STOP_MESSAGES.get(reason, STOP_MESSAGES["user"])
            return "stopped", reason, reason, msg, {"type": "run_stopped", "reason": reason, "message": msg}
        if exc_code in ("assistant_not_configured", "no_knowledge_graph"):
            from ..routers.status import MSG_NO_KG, MSG_NOT_CONFIGURED
            m = MSG_NOT_CONFIGURED if exc_code == "assistant_not_configured" else MSG_NO_KG
            return "failed", exc_code, exc_code, m, {"type": "run_failed", "code": exc_code, "message": m}
        if exc_code == AUTH_SOURCE_MISMATCH:
            return "failed", exc_code, "assistant_unavailable", MSG_UNAVAILABLE, {
                "type": "run_failed", "code": "assistant_unavailable", "message": MSG_UNAVAILABLE}
        sdk_code = rec.assistant_error
        result = rec.result
        if sdk_code is None and result is not None and result.is_error and result.subtype != "error_max_turns":
            sdk_code = HTTP_TO_SDK_ERROR.get(result.api_error_status or 0)
            if sdk_code is None and result.api_error_status and result.api_error_status >= 500:
                sdk_code = "server_error"
            sdk_code = sdk_code or "unknown"
        if sdk_code:
            user_code, m = SDK_ERRORS.get(sdk_code, SDK_ERRORS["unknown"])
            terminal = {"type": "run_failed", "code": user_code, "message": m}
            if user_code == "assistant_busy" and rec.rate_limit_resets_at:
                resets = datetime.fromtimestamp(rec.rate_limit_resets_at, tz=UTC)
                m = f"{MSG_BUSY_LIMIT} It resets at {resets.strftime('%H:%M')} UTC."
                terminal.update(message=m, resets_at=resets.isoformat())
            return "failed", sdk_code, user_code, m, terminal
        if result is not None and result.subtype == "error_max_turns":
            m = STOP_MESSAGES["turn_limit"]
            return "stopped", "turn_limit", "turn_limit", m, {"type": "run_stopped", "reason": "turn_limit", "message": m}
        if exc_code or result is None:
            return "failed", exc_code or "no_result", "internal_error", MSG_INTERNAL, {
                "type": "run_failed", "code": "internal_error", "message": MSG_INTERNAL}
        return "completed", None, None, None, {"type": "run_completed"}

    def _finalize(self, state: RunState, rec: RunRecorder, exc_code: str | None,
                  used_generation: int | None) -> None:
        status, admin_code, user_code, user_message, terminal = self._outcome(state, rec, exc_code)
        if admin_code and admin_code not in SDK_ERRORS and status == "failed":
            log.warning("run %s failed: %s", state.run_id, admin_code)
        with session_scope() as db:
            now = clock.now()
            run = db.get(Run, state.run_id)
            msg = db.get(Message, state.assistant_message_id)
            if run is None or msg is None:  # conversation or account deleted meanwhile
                self._finish(state, terminal)
                return
            run.status = status
            run.error_code = admin_code
            run.finished_at = now
            msg.content = rec.text
            msg.status = "complete" if status == "completed" else status
            msg.error_code = user_code
            msg.error_message = user_message
            for tc in db.scalars(select(ToolCall).where(ToolCall.message_id == msg.id, ToolCall.status == "running")):
                tc.status = "failed"
                tc.is_error = True
                tc.result_preview = "The answer ended before this call returned."
            conv = db.get(Conversation, state.conversation_id)
            if conv is not None:
                if rec.sdk_session_id:
                    conv.sdk_session_id = rec.sdk_session_id
                conv.updated_at = now
            user = db.get(User, state.user_id)
            usage = rec.usage()
            if user is not None and (usage or rec.result is not None):
                record_run_usage(db, user, state.run_id, usage, rec.cost_usd())
            if admin_code in ("authentication_failed", "billing_error"):
                if apply_run_error(db, admin_code, used_generation=used_generation):
                    log.warning("license marked needs_attention after a run error: %s", admin_code)
        self._finish(state, terminal)

    def _finish(self, state: RunState, terminal: dict) -> None:
        if state.done:
            return
        self._emit(state, terminal)
        state.done = True
        state.finished_mono = time.monotonic()
        self.registry.remove(state.run_id)

        async def notify() -> None:
            async with state.cond:
                state.cond.notify_all()

        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(notify())

    async def shutdown(self) -> None:
        for state in list(self._states.values()):
            if not state.done:
                await self.stop(state.run_id, "user")


def mark_interrupted_runs(db: Session) -> int:
    """At startup: runs left 'running' by a previous process can never finish."""
    n = 0
    for run in db.scalars(select(Run).where(Run.status == "running")):
        run.status = "failed"
        run.error_code = "interrupted"
        run.finished_at = clock.now()
        n += 1
    for msg in db.scalars(select(Message).where(Message.status == "running")):
        msg.status = "failed"
        msg.error_code = "internal_error"
        msg.error_message = MSG_INTERNAL
    return n
