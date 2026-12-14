"""A fake Claude Agent SDK driver and recorded message sequences for run-manager tests."""
import asyncio
import json

from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from app.models import KG_OK, LICENSE_CONNECTED, KgRepository
from app.services.platform import get_platform
from app.services.secrets_box import SecretsBox

LICENSE_KEY = "sk-ant-oat01-" + "K" * 80 + "TEST"  # a subscription token from `claude setup-token`
SID = "11111111-2222-3333-4444-555555555555"
USAGE = {"input_tokens": 1200, "output_tokens": 300, "cache_read_input_tokens": 100,
         "cache_creation_input_tokens": 0}


def ready_platform(db, settings, *, excluded=("secret",)):
    ps = get_platform(db)
    ps.license_ciphertext = SecretsBox(settings).encrypt(LICENSE_KEY)
    ps.license_last4 = "TEST"
    ps.license_status = LICENSE_CONNECTED
    ps.license_generation = 1
    ps.kg_status = KG_OK
    ps.kg_base_url = "http://graphdb:7200"
    db.add_all([
        KgRepository(id="projects", display_name="Research projects", description="Projects and funders."),
        KgRepository(id="people", display_name="People", description="People and employers."),
    ])
    for rid in excluded:
        db.add(KgRepository(id=rid, display_name="Secret HR", description="Salaries.", excluded=True))
    db.commit()


def text_stream(text: str, sid: str = SID) -> list:
    """Stream events for one text block, split in two deltas."""
    half = len(text) // 2
    return [
        StreamEvent(uuid="e1", session_id=sid, event={"type": "content_block_start", "index": 0,
                                                       "content_block": {"type": "text", "text": ""}}),
        StreamEvent(uuid="e2", session_id=sid, event={"type": "content_block_delta", "index": 0,
                                                       "delta": {"type": "text_delta", "text": text[:half]}}),
        StreamEvent(uuid="e3", session_id=sid, event={"type": "content_block_delta", "index": 0,
                                                       "delta": {"type": "text_delta", "text": text[half:]}}),
    ]


def result(sid: str = SID, *, subtype="success", is_error=False, usage=USAGE, cost=0.0123, **kw) -> ResultMessage:
    return ResultMessage(subtype=subtype, duration_ms=10, duration_api_ms=8, is_error=is_error, num_turns=2,
                         session_id=sid, total_cost_usd=cost, usage=usage, **kw)


SPARQL = "SELECT ?p WHERE { ?p a <https://schema.org/ResearchProject> } LIMIT 10"
TOOL_RESULT = {"repository": "projects", "type": "select", "variables": ["p"],
               "rows": [{"p": {"type": "iri", "value": f"https://example.org/kg/project/{i}"}} for i in range(3)],
               "row_count": 3, "truncated": False}


def recorded_success(sid: str = SID) -> list:
    """A recorded SDK sequence: init, a streamed preamble, one SPARQL call, a streamed answer, result."""
    return [
        SystemMessage(subtype="init", data={"session_id": sid, "tools": ["mcp__kg__sparql_query"]}),
        *text_stream("Let me check the projects repository.", sid),
        AssistantMessage(content=[TextBlock("Let me check the projects repository.")], model="claude-opus-5-5",
                         message_id="msg_1", usage={"input_tokens": 500, "output_tokens": 50}, session_id=sid),
        AssistantMessage(content=[ToolUseBlock(id="toolu_1", name="mcp__kg__sparql_query",
                                               input={"repository": "projects", "query": SPARQL})],
                         model="claude-opus-5-5", message_id="msg_1", session_id=sid),
        UserMessage(content=[ToolResultBlock(tool_use_id="toolu_1",
                                             content=[{"type": "text", "text": json.dumps(TOOL_RESULT)}],
                                             is_error=False)]),
        *text_stream("There are **3** projects (from `projects`).", sid),
        AssistantMessage(content=[TextBlock("There are **3** projects (from `projects`).")],
                         model="claude-opus-5-5", message_id="msg_2", session_id=sid),
        result(sid),
    ]


class Hang:
    """Script marker: block until interrupted (then emit the interrupted result) or forever."""

    def __init__(self, honour_interrupt: bool = True):
        self.honour_interrupt = honour_interrupt


class FakeDriver:
    def __init__(self, script, options):
        self.script = script
        self.options = options
        self.prompt: str | None = None
        self.interrupted = asyncio.Event()

    async def stream(self, prompt):
        self.prompt = prompt
        items = self.script(self) if callable(self.script) else self.script
        for item in items:
            if isinstance(item, Exception):
                raise item
            if isinstance(item, Hang):
                if item.honour_interrupt:
                    await self.interrupted.wait()
                    yield result(subtype="error_during_execution", is_error=False,
                                 usage={"input_tokens": 10, "output_tokens": 2})
                    return
                await asyncio.sleep(3600)
            yield item

    async def interrupt(self):
        self.interrupted.set()


class FakeFactory:
    """Installs as run_manager.driver_factory; `scripts` are consumed one per driver."""

    def __init__(self, *scripts):
        self.scripts = list(scripts)
        self.drivers: list[FakeDriver] = []

    def __call__(self, options):
        script = self.scripts.pop(0) if len(self.scripts) > 1 else self.scripts[0]
        d = FakeDriver(script, options)
        self.drivers.append(d)
        return d
