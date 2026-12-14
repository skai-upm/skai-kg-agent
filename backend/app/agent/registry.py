"""In-process registry of active agent runs (single-replica, design D5).

The run manager (app.agent.runs) registers each active run here. Other parts of the app, such as
account deactivation and deletion, use it to cancel a user's runs.
"""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field


@dataclass
class ActiveRun:
    run_id: str
    user_id: str
    conversation_id: str
    stop: Callable[[str], Awaitable[None]]  # stop(reason)
    meta: dict = field(default_factory=dict)


class RunRegistry:
    def __init__(self) -> None:
        self._runs: dict[str, ActiveRun] = {}

    def add(self, run: ActiveRun) -> None:
        self._runs[run.run_id] = run

    def remove(self, run_id: str) -> None:
        self._runs.pop(run_id, None)

    def get(self, run_id: str) -> ActiveRun | None:
        return self._runs.get(run_id)

    def for_user(self, user_id: str) -> list[ActiveRun]:
        return [r for r in self._runs.values() if r.user_id == user_id]

    def for_conversation(self, conversation_id: str) -> list[ActiveRun]:
        return [r for r in self._runs.values() if r.conversation_id == conversation_id]

    async def cancel_user_runs(self, user_id: str, reason: str) -> int:
        runs = self.for_user(user_id)
        await asyncio.gather(*(r.stop(reason) for r in runs), return_exceptions=True)
        return len(runs)

    async def cancel_conversation_runs(self, conversation_id: str, reason: str) -> int:
        runs = self.for_conversation(conversation_id)
        await asyncio.gather(*(r.stop(reason) for r in runs), return_exceptions=True)
        return len(runs)
