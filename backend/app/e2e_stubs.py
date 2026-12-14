"""Test-only stand-ins for the Claude Agent SDK and subscription-token validation (E2E_STUBS=true).

Used by the Playwright end-to-end suite so that it needs no Claude token and spends nothing.
Never enable this in a real deployment: every chat answer would be scripted.

The stub run reads the repository snapshot from the system prompt (exactly what a real run gets),
"queries" each repository once and answers with the list it was offered. If the message contains
"slow", it streams slowly until it is interrupted, so the Stop button can be tested. If it contains
"export", it stores a real CSV through the file service (as mcp-graphdb would) and answers with the link.
"""
import asyncio
import json
import re
import uuid
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from .services.license import REJECTED, VALID, ValidationResult

_REPO_LINE = re.compile(r"^- id: (\S+) \| name: (.*?) \| description:", re.M)


async def stub_validate_token(token: str) -> ValidationResult:
    """Accepts any well-formed subscription token unless it contains "rejected"."""
    return ValidationResult(REJECTED if "rejected" in token else VALID)


class StubDriver:
    def __init__(self, options: ClaudeAgentOptions) -> None:
        self.options = options
        self._interrupted = asyncio.Event()

    async def interrupt(self) -> None:
        self._interrupted.set()

    async def stream(self, prompt: str):
        sid = self.options.resume or str(uuid.uuid4())
        repos = _REPO_LINE.findall(str(self.options.system_prompt))
        yield SystemMessage(subtype="init", data={"session_id": sid})

        def text(chunk: str) -> StreamEvent:
            return StreamEvent(uuid=str(uuid.uuid4()), session_id=sid, event={
                "type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": chunk}})

        def block_start() -> StreamEvent:
            return StreamEvent(uuid=str(uuid.uuid4()), session_id=sid, event={
                "type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})

        usage = {"input_tokens": 1000, "output_tokens": 200}
        if "slow" in prompt.lower():
            yield block_start()
            for i in range(600):
                if self._interrupted.is_set():
                    break
                yield text(f"word{i} ")
                await asyncio.sleep(0.1)
            yield ResultMessage(subtype="error_during_execution", duration_ms=1, duration_api_ms=1, is_error=False,
                                num_turns=1, session_id=sid, usage=usage, total_cost_usd=0.001)
            return

        if "export" in prompt.lower():
            # Scripted export: store a real file the way mcp-graphdb's export_query does, then give the link.
            from .config import get_settings
            from .db import session_scope
            from .services.files import store_file

            headers = self.options.mcp_servers["kg"]["headers"]  # type: ignore[index]
            repo_id = repos[0][0] if repos else "projects"
            args = {"repository": repo_id, "query": "SELECT ?s WHERE { ?s ?p ?o }", "format": "csv",
                    "filename": "projects"}
            yield block_start()
            yield text("Exporting. ")
            yield AssistantMessage(content=[ToolUseBlock("toolu_stub_x", "mcp__kg__export_query", args)],
                                   model="stub", session_id=sid)
            with session_scope() as db:
                stored = store_file(db, get_settings(), user_id=headers["X-Platform-User"],
                                    conversation_id=headers.get("X-Platform-Conversation"),
                                    filename="projects.csv", data=b"project,title\nP1,Alpha\nP2,Beta\n")
                result = {"url": stored.url, "filename": stored.row.filename, "size_bytes": stored.row.size_bytes,
                          "rows": 2, "truncated": False}
            yield UserMessage(content=[ToolResultBlock("toolu_stub_x", [{"type": "text", "text": json.dumps(result)}],
                                                       False)])
            yield text(f"Here is your file: [{result['filename']}]({result['url']}). "
                       "The link expires in 48 hours.")
            yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=2,
                                session_id=sid, usage=usage, total_cost_usd=0.001)
            return

        if "delete" in prompt.lower():
            # Scripted write attempt: mcp-graphdb answers a SPARQL Update with a "Write refused:" error.
            yield block_start()
            yield text("Deleting those projects. ")
            repo_id = repos[0][0] if repos else "projects"
            yield AssistantMessage(content=[ToolUseBlock("toolu_stub_w", "mcp__kg__sparql_query",
                                                         {"repository": repo_id, "query": "DELETE WHERE { ?s ?p ?o }"})],
                                   model="stub", session_id=sid)
            yield UserMessage(content=[ToolResultBlock("toolu_stub_w", [{"type": "text", "text": (
                "Write refused: the knowledge graph is read-only. Only read queries (SELECT, ASK, CONSTRUCT, "
                "DESCRIBE) are allowed.")}], True)])
            yield text("THIS TEXT MUST NEVER BE SHOWN")
            yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=2,
                                session_id=sid, usage=usage, total_cost_usd=0.001)
            return

        yield block_start()
        yield text("Checking the knowledge graphs. ")
        for i, (repo_id, _name) in enumerate(repos):
            tool_id = f"toolu_stub_{i}"
            query = f"SELECT ?s WHERE {{ ?s ?p ?o }} LIMIT 3  # {repo_id}"
            yield AssistantMessage(content=[ToolUseBlock(tool_id, "mcp__kg__sparql_query",
                                                         {"repository": repo_id, "query": query})],
                                   model="stub", session_id=sid)
            await asyncio.sleep(0.05)
            rows = [{"s": {"type": "iri", "value": f"https://example.org/{repo_id}/{n}"}} for n in range(3)]
            payload = {"repository": repo_id, "type": "select", "variables": ["s"], "rows": rows,
                       "row_count": 3, "truncated": False}
            yield UserMessage(content=[ToolResultBlock(tool_id, [{"type": "text", "text": json.dumps(payload)}],
                                                       False)])
        yield block_start()
        offered = ", ".join(r for r, _ in repos) or "none"
        for chunk in ["**Stub answer.** ", f"Repositories offered: {offered}. ",
                      "Each repository returned 3 rows."]:
            yield text(chunk)
            await asyncio.sleep(0.05)
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=2,
                            session_id=sid, usage=usage, total_cost_usd=0.002)


def stub_driver_factory(options: ClaudeAgentOptions) -> Any:
    return StubDriver(options)
