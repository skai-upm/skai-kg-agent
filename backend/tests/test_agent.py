"""Agent runner and chat API (tasks 7.1-7.6), driven by a fake SDK stream."""
import json
import time
from pathlib import Path

import pytest
from datetime import UTC, datetime

from claude_agent_sdk import (
    AssistantMessage,
    CLIConnectionError,
    RateLimitEvent,
    RateLimitInfo,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import clock
from app.agent import runs as runs_mod
from app.agent.options import KG_TOOLS, build_options
from app.agent.prompt import PROMPT_VERSION, RepoInfo
from app.db import session_scope
from app.models import (
    LICENSE_NEEDS_ATTENTION,
    Conversation,
    KgRepository,
    Message,
    Run,
    ToolCall,
    UsageRecord,
    User,
    WriteAttempt,
)
from app.services.platform import get_platform
from app.services.repositories import available_repositories

from .agent_fakes import (
    LICENSE_KEY,
    SID,
    SPARQL,
    FakeFactory,
    Hang,
    ready_platform,
    recorded_success,
    result,
    text_stream,
)
from .conftest import login, make_user


@pytest.fixture
def ready(db, settings):
    ready_platform(db, settings)


@pytest.fixture
def factory(app):
    f = FakeFactory(recorded_success())
    app.state.run_manager.driver_factory = f
    return f


def new_conv(client) -> str:
    r = client.post("/api/conversations", json={})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def send(client, conv_id, content="How many projects are there?"):
    return client.post(f"/api/conversations/{conv_id}/messages", json={"content": content})


def read_events(client, run_id, last_event_id=None) -> list[dict]:
    headers = {"Last-Event-ID": str(last_event_id)} if last_event_id is not None else {}
    out = []
    with client.stream("GET", f"/api/runs/{run_id}/events", headers=headers) as r:
        assert r.status_code == 200, r.read()
        for line in r.iter_lines():
            if line.startswith("data:"):
                out.append(json.loads(line[5:].strip()))
    return out


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError("condition not met in time")


# ---------- 7.1 system prompt ----------

def test_prompt_lists_available_repositories_and_omits_excluded(db, settings, ready):
    repos = [RepoInfo(r.id, r.display_name, r.description) for r in available_repositories(db)]
    opts = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=repos, host_env={})
    p = opts.system_prompt
    assert "id: projects | name: Research projects | description: Projects and funders." in p
    assert "id: people | name: People | description: People and employers." in p
    assert "secret" not in p and "Secret HR" not in p and "Salaries" not in p
    assert PROMPT_VERSION in p
    assert "Check every plausible repository" in p and "say which data came from which repository" in p


def test_prompt_follows_admin_changes(db, settings, ready):
    db.get(KgRepository, "people").excluded = True
    db.commit()
    repos = [RepoInfo(r.id, r.display_name, r.description) for r in available_repositories(db)]
    p = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=repos, host_env={}).system_prompt
    assert "id: projects" in p and "id: people" not in p


# ---------- 7.2 options ----------

def test_options_from_a_real_run(user_client, db, ready, factory):
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    read_events(user_client, run_id)
    opts = factory.drivers[0].options
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    assert opts.env["CLAUDE_CODE_OAUTH_TOKEN"] == LICENSE_KEY  # the subscription token, decrypted at launch
    assert opts.env["ANTHROPIC_API_KEY"] == "" and opts.env["ANTHROPIC_AUTH_TOKEN"] == ""
    assert opts.tools == [] and opts.allowed_tools == KG_TOOLS
    assert all(t.startswith("mcp__kg__") for t in opts.allowed_tools)
    assert opts.permission_mode == "dontAsk" and opts.setting_sources == [] and opts.strict_mcp_config
    kg = opts.mcp_servers["kg"]
    assert kg["type"] == "http"
    assert kg["headers"]["X-Platform-User"] == user.id
    assert set(kg["headers"]) == {"Authorization", "X-Platform-User", "X-Platform-Conversation"}  # no repository binding
    assert kg["headers"]["Authorization"] == "Bearer ${KG_MCP_TOKEN}"  # expanded by the CLI, not in argv
    assert opts.env["KG_MCP_TOKEN"] == "m" * 40
    assert "repository" not in json.dumps(kg).lower()
    assert opts.env["CLAUDE_CONFIG_DIR"].endswith(f"users/{user.id}/claude")
    assert opts.cwd.endswith(f"users/{user.id}/work") and not any(Path(opts.cwd).iterdir())
    assert opts.max_turns == 15 and opts.include_partial_messages and opts.resume is None


def test_host_secrets_and_credentials_are_blanked(settings):
    host = {"DATABASE_URL": "postgresql://x", "SECRETS_ENCRYPTION_KEY": "k", "MCP_TOKEN": "t",
            "CLAUDE_CODE_OAUTH_TOKEN": "oauth", "ANTHROPIC_AUTH_TOKEN": "a", "ANTHROPIC_BASE_URL": "http://evil",
            "PATH": "/usr/bin", "HOME": "/home/app"}
    env = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env=host).env
    for k in ("DATABASE_URL", "SECRETS_ENCRYPTION_KEY", "MCP_TOKEN", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        assert env[k] == ""
    # The host's own OAuth token is replaced by the platform's subscription token.
    assert "PATH" not in env and env["CLAUDE_CODE_OAUTH_TOKEN"] == LICENSE_KEY


# ---------- 7.3 run manager ----------

def test_second_concurrent_run_is_refused(user_client, app, ready):
    f = FakeFactory([*text_stream("Working"), Hang()])
    app.state.run_manager.driver_factory = f
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    other = new_conv(user_client)
    r = send(user_client, other, "Another question")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "run_in_progress"
    user_client.post(f"/api/runs/{run_id}/stop")
    assert read_events(user_client, run_id)[-1]["type"] == "run_stopped"
    assert send(user_client, other, "Another question").status_code == 202  # free again


def test_global_limit_refuses_instead_of_queueing(app, db, ready):
    # One TestClient (one event loop, as in production); users take turns signing in on it.
    app.state.run_manager.settings = app.state.settings.model_copy(update={"max_concurrent_runs": 1})
    app.state.run_manager.driver_factory = FakeFactory([Hang()])
    make_user(db, "a@example.org")
    make_user(db, "b@example.org")
    with TestClient(app) as c:
        login(c, "a@example.org")
        run_a = send(c, new_conv(c)).json()["run_id"]
        login(c, "b@example.org")
        r = send(c, new_conv(c))
        assert r.status_code == 503 and r.json()["detail"]["code"] == "platform_busy"
        login(c, "a@example.org")
        c.post(f"/api/runs/{run_a}/stop")
        assert read_events(c, run_a)[-1]["type"] == "run_stopped"


def test_stop_interrupts_and_keeps_partial_answer(user_client, app, db, ready):
    f = FakeFactory([*text_stream("Partial answer so far"), Hang()])
    app.state.run_manager.driver_factory = f
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    wait_for(lambda: f.drivers and f.drivers[0].prompt is not None)
    assert user_client.post(f"/api/runs/{run_id}/stop").status_code == 202
    assert f.drivers[0].interrupted.is_set()
    evs = read_events(user_client, run_id)
    assert evs[-1] == {"type": "run_stopped", "reason": "user", "message": "Stopped.", "seq": evs[-1]["seq"]}
    db.expire_all()
    msg = db.scalar(select(Message).where(Message.run_id == run_id))
    assert msg.status == "stopped" and msg.content == "Partial answer so far"
    assert db.get(Run, run_id).status == "stopped"
    assert db.scalar(select(UsageRecord).where(UsageRecord.run_id == run_id)).input_tokens == 10


def test_stop_kills_a_run_that_ignores_interrupt(user_client, app, db, ready, monkeypatch):
    monkeypatch.setattr(runs_mod, "STOP_GRACE_SECONDS", 0.3)
    f = FakeFactory([*text_stream("Stuck"), Hang(honour_interrupt=False)])
    app.state.run_manager.driver_factory = f
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    wait_for(lambda: f.drivers and f.drivers[0].prompt is not None)
    user_client.post(f"/api/runs/{run_id}/stop")
    assert read_events(user_client, run_id)[-1]["type"] == "run_stopped"
    db.expire_all()
    assert db.scalar(select(Message).where(Message.run_id == run_id)).content == "Stuck"
    assert not app.state.runs.for_user(db.get(Run, run_id).user_id)


def test_timeout_kills_the_run(user_client, app, db, ready):
    app.state.run_manager.settings = app.state.settings.model_copy(update={"run_timeout_seconds": 1})
    app.state.run_manager.driver_factory = FakeFactory([*text_stream("Slow"), Hang(honour_interrupt=False)])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    assert last["type"] == "run_failed" and last["code"] == "run_timeout"
    db.expire_all()
    msg = db.scalar(select(Message).where(Message.run_id == run_id))
    assert msg.status == "failed" and msg.content == "Slow" and msg.error_code == "run_timeout"


def test_deactivation_cancels_the_users_run(app, db, ready):
    from app.models import ROLE_ADMIN
    u = make_user(db, "c@example.org")
    make_user(db, "boss@example.org", role=ROLE_ADMIN)
    app.state.run_manager.driver_factory = FakeFactory([Hang()])
    with TestClient(app) as c:
        login(c, "c@example.org")
        run_id = send(c, new_conv(c)).json()["run_id"]
        login(c, "boss@example.org")
        assert c.post(f"/api/admin/users/{u.id}/deactivate").status_code == 200
        db.expire_all()
        assert db.get(Run, run_id).status == "stopped"
        assert db.get(Run, run_id).error_code == "account_deactivated"
        assert not app.state.runs.for_user(u.id)


@pytest.mark.parametrize("setup,code,status", [
    ("no_license", "assistant_not_configured", 503),
    ("license_attention", "assistant_unavailable", 503),
    ("all_excluded", "no_knowledge_graph", 503),
    ("kg_unsafe", "no_knowledge_graph", 503),
    ("over_quota", "quota_exceeded", 429),
])
def test_pre_run_refusals(user_client, app, db, ready, factory, setup, code, status):
    ps = get_platform(db)
    if setup == "no_license":
        ps.license_status, ps.license_ciphertext = "not_connected", None
    elif setup == "license_attention":
        ps.license_status = LICENSE_NEEDS_ATTENTION
    elif setup == "all_excluded":
        for r in db.scalars(select(KgRepository)):
            r.excluded = True
    elif setup == "kg_unsafe":
        ps.kg_status = "unsafe"
    elif setup == "over_quota":
        u = db.scalar(select(User).where(User.email == "user@example.org"))
        u.quota_custom, u.daily_token_quota = True, 1000
        db.add(UsageRecord(user_id=u.id, user_email=u.email, input_tokens=1000, created_at=clock.now()))
    db.commit()
    conv = new_conv(user_client)
    r = send(user_client, conv)
    assert r.status_code == status and r.json()["detail"]["code"] == code
    if setup == "over_quota":
        assert "resets_at" in r.json()["detail"]
    assert not factory.drivers
    db.expire_all()
    assert db.scalars(select(Message)).all() == []


def test_license_checked_before_repositories_and_quota(user_client, db, ready, factory):
    ps = get_platform(db)
    ps.license_status, ps.license_ciphertext = "not_connected", None
    for r in db.scalars(select(KgRepository)):
        r.excluded = True
    db.commit()
    r = send(user_client, new_conv(user_client))
    assert r.json()["detail"]["code"] == "assistant_not_configured"


# ---------- 7.4 events, persistence, usage, errors ----------

def test_recorded_sequence_events_rows_and_usage(user_client, db, ready, factory):
    conv = new_conv(user_client)
    r = send(user_client, conv)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    evs = read_events(user_client, run_id)
    types = [e["type"] for e in evs]
    assert types[0] == "run_started" and types[-1] == "run_completed"
    text = "".join(e["text"] for e in evs if e["type"] == "text_delta")
    answer = "Let me check the projects repository.\n\nThere are **3** projects (from `projects`)."
    assert text == answer
    started = next(e for e in evs if e["type"] == "tool_call_started")
    assert started["tool"] == "sparql_query" and started["repository"] == "projects"
    assert started["input"]["query"] == SPARQL
    finished = next(e for e in evs if e["type"] == "tool_call_finished")
    assert finished["status"] == "done" and finished["preview"]["row_count"] == 3
    assert types.index("tool_call_started") < types.index("tool_call_finished")
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))

    db.expire_all()
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv).order_by(Message.seq)).all()
    assert [(m.role, m.status) for m in msgs] == [("user", "complete"), ("assistant", "complete")]
    assert msgs[1].content == answer
    tc = db.scalar(select(ToolCall))
    assert (tc.tool_name, tc.repository, tc.status, tc.is_error) == ("mcp__kg__sparql_query", "projects", "done", False)
    assert len(tc.result_preview["rows"]) == 3
    c = db.get(Conversation, conv)
    assert c.sdk_session_id == SID and c.title == "How many projects are there?"
    usage = db.scalar(select(UsageRecord).where(UsageRecord.run_id == run_id))
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (1200, 300, 100)
    assert usage.cost_usd == pytest.approx(0.0123)
    assert db.get(Run, run_id).status == "completed"


def test_auth_failure_flags_license_and_shows_generic_error(user_client, app, db, ready):
    app.state.run_manager.driver_factory = FakeFactory([
        AssistantMessage(content=[TextBlock("Invalid API key · Please run /login")], model="<synthetic>",
                         error="authentication_failed"),
        result(is_error=True, subtype="success", usage={"input_tokens": 0, "output_tokens": 0}, cost=0,
               api_error_status=401),
    ])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    assert last["type"] == "run_failed" and last["code"] == "assistant_unavailable"
    assert "key" not in last["message"].lower() and "login" not in last["message"].lower()
    db.expire_all()
    ps = get_platform(db)
    assert ps.license_status == LICENSE_NEEDS_ATTENTION and "rejected" in ps.license_status_reason
    assert db.get(Run, run_id).error_code == "authentication_failed"  # admin-visible code
    msg = db.scalar(select(Message).where(Message.run_id == run_id))
    assert msg.error_code == "assistant_unavailable"
    # The next message is refused before any run starts.
    assert send(user_client, new_conv(user_client)).json()["detail"]["code"] == "assistant_unavailable"


def test_rate_limit_does_not_flag_license(user_client, app, db, ready):
    app.state.run_manager.driver_factory = FakeFactory([
        AssistantMessage(content=[TextBlock("Rate limited")], model="<synthetic>", error="rate_limit"),
        result(is_error=True, api_error_status=429),
    ])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    assert read_events(user_client, run_id)[-1]["code"] == "assistant_busy"
    db.expire_all()
    assert get_platform(db).license_status == "connected"


# ---------- subscription token (use-single-claude-code-subscription 2.1 / 2.2) ----------

def test_only_the_token_can_authenticate_even_with_host_credentials(settings):
    host = {"ANTHROPIC_API_KEY": "sk-ant-api03-host", "ANTHROPIC_AUTH_TOKEN": "a",
            "ANTHROPIC_BASE_URL": "http://gateway", "CLAUDE_CODE_USE_BEDROCK": "1",
            "CLAUDE_CODE_USE_VERTEX": "1", "CLAUDE_CODE_USE_FOUNDRY": "1", "AWS_ACCESS_KEY_ID": "AKIA",
            "AWS_BEARER_TOKEN_BEDROCK": "b", "GOOGLE_APPLICATION_CREDENTIALS": "/k.json",
            "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-someone-else"}
    env = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env=host).env
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == LICENSE_KEY
    for k in set(host) - {"CLAUDE_CODE_OAUTH_TOKEN"}:
        assert env[k] == "", k
    # Blanked even when the host does not set them.
    bare = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env={}).env
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
              "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"):
        assert bare[k] == "", k


def test_stored_sign_in_is_removed_from_the_user_config_dir(settings):
    from app.services.agent_files import user_config_dir

    cfg = user_config_dir(settings, "u-1")
    (cfg / ".credentials.json").write_text('{"claudeAiOauth": {"accessToken": "someone-else"}}')
    (cfg / "projects").mkdir(exist_ok=True)  # session transcripts are kept
    build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env={})
    assert not (cfg / ".credentials.json").exists() and (cfg / "projects").exists()


def test_run_aborts_when_another_credential_would_be_used(user_client, app, db, ready, caplog):
    f = FakeFactory([SystemMessage(subtype="init", data={"session_id": SID, "apiKeySource": "ANTHROPIC_API_KEY"}),
                     Hang(honour_interrupt=False)])
    app.state.run_manager.driver_factory = f
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    assert last["type"] == "run_failed" and last["code"] == "assistant_unavailable"
    db.expire_all()
    assert db.get(Run, run_id).error_code == "auth_source_mismatch"
    assert get_platform(db).license_status == "connected"  # a host problem, not the token's
    assert "ANTHROPIC_API_KEY" in caplog.text


def test_token_run_reports_none_as_auth_source_and_completes(user_client, app, db, ready):
    script = recorded_success()
    script[0] = SystemMessage(subtype="init", data={"session_id": SID, "apiKeySource": "none"})
    app.state.run_manager.driver_factory = FakeFactory(script)
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    assert read_events(user_client, run_id)[-1]["type"] == "run_completed"
    db.expire_all()
    rec = db.scalar(select(UsageRecord).where(UsageRecord.run_id == run_id))
    assert rec.cost_kind == "subscription_estimate"


def test_usage_limit_shows_reset_time_and_keeps_license(user_client, app, db, ready):
    resets = 1796000400  # unix time reported by the CLI
    app.state.run_manager.driver_factory = FakeFactory([
        RateLimitEvent(rate_limit_info=RateLimitInfo(status="rejected", resets_at=resets,
                                                     rate_limit_type="five_hour"),
                       uuid="r1", session_id=SID),
        AssistantMessage(content=[TextBlock("Usage limit reached")], model="<synthetic>", error="rate_limit"),
        result(is_error=True, api_error_status=429),
    ])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    expected = datetime.fromtimestamp(resets, tz=UTC)
    assert last["code"] == "assistant_busy" and last["resets_at"] == expected.isoformat()
    assert f"resets at {expected.strftime('%H:%M')} UTC" in last["message"]
    db.expire_all()
    assert get_platform(db).license_status == "connected"


def test_stale_run_cannot_flag_a_replaced_token(user_client, app, db, ready):
    from app.services import license as lic

    def script(driver):
        # The admin replaces the token while this run (started on generation 1) is in flight.
        with session_scope() as s:
            lic.store_license(s, app.state.secrets, LICENSE_KEY[:-4] + "NEW1",
                              actor=type("A", (), {"email": "root@example.org"})())
        yield AssistantMessage(content=[TextBlock("token invalid")], model="<synthetic>",
                               error="authentication_failed")
        yield result(is_error=True, api_error_status=401)

    app.state.run_manager.driver_factory = FakeFactory(script)
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    assert read_events(user_client, run_id)[-1]["code"] == "assistant_unavailable"
    db.expire_all()
    ps = get_platform(db)
    assert ps.license_status == "connected" and ps.license_last4 == "NEW1"


# ---------- write attempts stop the answer (allow-write-capable-graphdb-account 3.1) ----------

def _write_attempt_script(content, *, after=None):
    """The agent explains, tries a DELETE (refused by the query layer), then would carry on."""
    delete = "DELETE WHERE { ?p <https://schema.org/funder> ?f }"
    items = [
        SystemMessage(subtype="init", data={"session_id": SID}),
        *text_stream("Deleting those projects now.", SID),
        AssistantMessage(content=[ToolUseBlock(id="toolu_w", name="mcp__kg__sparql_query",
                                               input={"repository": "projects", "query": delete})],
                         model="claude-opus-5-5", message_id="msg_w", session_id=SID),
        UserMessage(content=[ToolResultBlock(tool_use_id="toolu_w", content=content, is_error=True)]),
    ]
    return items + (after if after is not None else [
        *text_stream("Let me try another way.", SID),
        AssistantMessage(content=[ToolUseBlock(id="toolu_x", name="mcp__kg__sparql_query",
                                               input={"repository": "projects", "query": "CLEAR ALL"})],
                         model="claude-opus-5-5", message_id="msg_x", session_id=SID),
        result(),
    ]), delete


@pytest.mark.parametrize("content", [
    [{"type": "text", "text": "Write refused: the knowledge graph is read-only. Only read queries ..."}],
    "Error: Write refused: the knowledge graph is read-only.",
])
def test_write_attempt_stops_the_answer_and_is_recorded(user_client, app, db, ready, content):
    script, delete = _write_attempt_script(content)
    f = FakeFactory(script)
    app.state.run_manager.driver_factory = f
    conv = new_conv(user_client)
    run_id = send(user_client, conv, "Delete every project funded by Horizon Europe").json()["run_id"]
    events = read_events(user_client, run_id)
    last = events[-1]
    assert last["type"] == "run_failed" and last["code"] == "write_refused"
    assert last["message"] == "The assistant can only read the knowledge graph; it cannot change it."
    # Nothing after the refusal was processed: no second tool call, no further text.
    assert [e["type"] for e in events].count("tool_call_started") == 1
    assert "another way" not in json.dumps(events)
    db.expire_all()
    run = db.get(Run, run_id)
    assert run.status == "failed" and run.error_code == "write_refused"
    msg = db.scalar(select(Message).where(Message.run_id == run_id))
    assert msg.error_code == "write_refused" and "Deleting those projects" in msg.content  # partial text kept
    tc = db.scalar(select(ToolCall).where(ToolCall.message_id == msg.id))
    assert tc.status == "failed" and tc.is_error
    attempt = db.scalar(select(WriteAttempt).where(WriteAttempt.run_id == run_id))
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    assert attempt.user_id == user.id and attempt.user_email == "user@example.org"
    assert attempt.conversation_id == conv and attempt.repository == "projects"
    assert attempt.tool == "sparql_query" and attempt.query == delete
    assert get_platform(db).license_status == "connected"


@pytest.mark.parametrize("error_text", [
    "Federated queries (SERVICE) are not allowed. Query each repository separately ...",
    "SPARQL syntax error: Expected end of text",
])
def test_other_query_errors_do_not_stop_the_answer(user_client, app, db, ready, error_text):
    script, _ = _write_attempt_script([{"type": "text", "text": error_text}], after=[
        *text_stream("Here is the answer.", SID), result()])
    app.state.run_manager.driver_factory = FakeFactory(script)
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    assert read_events(user_client, run_id)[-1]["type"] == "run_completed"
    db.expire_all()
    assert db.scalar(select(WriteAttempt)) is None


def test_prompt_declares_the_graph_read_only(settings):
    p = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env={}).system_prompt
    assert PROMPT_VERSION == "kg-agent/3"
    assert "strictly read-only" in p and "do not call" in p and "reported to the administrators" in p


def test_prompt_and_tools_cover_generated_files(settings):
    opts = build_options(settings, user_id="u-1", oauth_token=LICENSE_KEY, repos=[], host_env={},
                         conversation_id="c-1")
    assert {"mcp__kg__export_query", "mcp__kg__create_file"} <= set(opts.allowed_tools)
    assert opts.tools == []  # still no built-in tools (Write, Bash, ...)
    assert opts.mcp_servers["kg"]["headers"]["X-Platform-Conversation"] == "c-1"
    p = opts.system_prompt
    assert "export_query" in p and "create_file" in p
    assert "expires in 48 hours" in p and "Never invent or modify a download link" in p


def test_turn_limit_saves_partial_answer(user_client, app, db, ready):
    app.state.run_manager.driver_factory = FakeFactory([
        *text_stream("I looked at several things"), result(subtype="error_max_turns", is_error=True)])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    assert last["type"] == "run_stopped" and last["reason"] == "turn_limit"
    assert "maximum number of steps" in last["message"]
    db.expire_all()
    msg = db.scalar(select(Message).where(Message.run_id == run_id))
    assert msg.status == "stopped" and msg.content == "I looked at several things"


def test_sdk_crash_is_reported_without_details(user_client, app, db, ready):
    app.state.run_manager.driver_factory = FakeFactory([CLIConnectionError("boom /secret/path")])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    last = read_events(user_client, run_id)[-1]
    assert last["code"] == "internal_error" and "boom" not in last["message"]


def test_failed_tool_call_is_marked(user_client, app, db, ready):
    from claude_agent_sdk import ToolResultBlock, ToolUseBlock, UserMessage
    app.state.run_manager.driver_factory = FakeFactory([
        AssistantMessage(content=[ToolUseBlock("toolu_9", "mcp__kg__sparql_query",
                                               {"repository": "projects", "query": "SELECT"})], model="m"),
        UserMessage(content=[ToolResultBlock("toolu_9", [{"type": "text", "text": "The knowledge graph is "
                                                          "temporarily unavailable."}], True)]),
        *text_stream("The knowledge graph is temporarily unavailable."), result()])
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    fin = next(e for e in read_events(user_client, run_id) if e["type"] == "tool_call_finished")
    assert fin["status"] == "failed" and fin["is_error"] and "unavailable" in fin["preview"]


# ---------- 7.5 conversation endpoints ----------

def test_conversation_crud_and_history(user_client, db, ready, factory):
    a = new_conv(user_client)
    b = new_conv(user_client)
    read_events(user_client, send(user_client, a).json()["run_id"])
    listed = user_client.get("/api/conversations").json()["conversations"]
    assert [c["id"] for c in listed] == [a, b]  # a was updated last
    hist = user_client.get(f"/api/conversations/{a}").json()
    assert [m["role"] for m in hist["messages"]] == ["user", "assistant"]
    tc = hist["messages"][1]["tool_calls"][0]
    assert tc["tool"] == "sparql_query" and tc["repository"] == "projects" and tc["status"] == "done"
    r = user_client.patch(f"/api/conversations/{b}", json={"title": "  Funding   questions "})
    assert r.json()["title"] == "Funding questions"
    assert user_client.patch(f"/api/conversations/{b}", json={"title": ""}).status_code == 422


def test_other_users_conversations_are_404(app, db, user_client, ready, factory):
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    read_events(user_client, run_id)
    make_user(db, "b@example.org")
    with TestClient(app) as b:
        login(b, "b@example.org")
        assert b.get(f"/api/conversations/{conv}").status_code == 404
        assert b.patch(f"/api/conversations/{conv}", json={"title": "x"}).status_code == 404
        assert send(b, conv).status_code == 404
        assert b.get(f"/api/runs/{run_id}/events").status_code == 404
        assert b.post(f"/api/runs/{run_id}/stop").status_code == 404
        assert b.delete(f"/api/conversations/{conv}").status_code == 404
        assert b.get("/api/conversations").json()["conversations"] == []
        missing = b.get("/api/conversations/does-not-exist")
        assert missing.status_code == 404 and missing.json() == b.get(f"/api/conversations/{conv}").json()
    assert user_client.get(f"/api/conversations/{conv}").status_code == 200


def test_delete_removes_rows_and_session_files(user_client, db, settings, ready, factory):
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    read_events(user_client, run_id)
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    proj = Path(settings.data_dir) / "users" / user.id / "claude" / "projects" / "-srv-work"
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text("{}")
    (proj / "other-session.jsonl").write_text("{}")
    assert user_client.delete(f"/api/conversations/{conv}").status_code == 204
    assert user_client.get(f"/api/conversations/{conv}").status_code == 404
    db.expire_all()
    assert db.scalars(select(Message)).all() == [] and db.scalars(select(ToolCall)).all() == []
    assert db.get(Run, run_id) is None
    assert not (proj / f"{SID}.jsonl").exists() and (proj / "other-session.jsonl").exists()
    assert db.scalar(select(UsageRecord).where(UsageRecord.run_id == run_id)) is not None  # accounting kept


def test_deleted_users_conversations_are_gone(app, db, admin_client, ready, factory):
    u = make_user(db, "gone@example.org")
    with TestClient(app) as c:
        login(c, "gone@example.org")
        conv = new_conv(c)
        read_events(c, send(c, conv).json()["run_id"])
    r = admin_client.request("DELETE", f"/api/admin/users/{u.id}", json={"confirm": "gone@example.org"})
    assert r.status_code in (200, 204)
    make_user(db, "gone@example.org")  # a new account with the same email sees nothing
    with TestClient(app) as c:
        login(c, "gone@example.org")
        assert c.get(f"/api/conversations/{conv}").status_code == 404
        assert c.get("/api/conversations").json()["conversations"] == []
    db.expire_all()
    assert db.get(Conversation, conv) is None


def test_deleting_a_running_conversation_stops_it(user_client, app, db, ready):
    app.state.run_manager.driver_factory = FakeFactory([*text_stream("..."), Hang()])
    conv = new_conv(user_client)
    run_id = send(user_client, conv).json()["run_id"]
    assert user_client.delete(f"/api/conversations/{conv}").status_code == 204
    db.expire_all()
    assert db.get(Run, run_id) is None and not app.state.runs.for_conversation(conv)


# ---------- 7.6 messages, SSE, stop, resume fallback ----------

@pytest.mark.parametrize("content", ["", "   \n\t "])
def test_empty_message_starts_no_run(user_client, ready, factory, content):
    r = send(user_client, new_conv(user_client), content)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "empty_message"
    assert not factory.drivers


def test_sse_reattach_resumes_after_last_event(user_client, ready, factory):
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    full = read_events(user_client, run_id)
    again = read_events(user_client, run_id, last_event_id=3)
    assert again == full[3:]
    assert read_events(user_client, run_id, last_event_id=full[-1]["seq"]) == []


def test_sse_after_buffer_expiry_uses_db(user_client, app, ready, factory):
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    read_events(user_client, run_id)
    app.state.run_manager._states.clear()
    assert read_events(user_client, run_id) == [{"type": "run_completed", "seq": 1}]


def test_follow_up_resumes_the_sdk_session(user_client, settings, db, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    proj = Path(settings.data_dir) / "users" / user.id / "claude" / "projects" / "p"
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text("{}")
    read_events(user_client, send(user_client, conv, "Who funds the first one?").json()["run_id"])
    second = factory.drivers[1]
    assert second.options.resume == SID and second.prompt == "Who funds the first one?"


def test_repository_change_is_announced_to_a_continued_conversation(user_client, settings, db, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    proj = Path(settings.data_dir) / "users" / user.id / "claude" / "projects" / "p"
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text("{}")
    # The admin swaps the knowledge graph: earlier answers now name a repository that is gone.
    db.get(KgRepository, "people").excluded = True
    db.add(KgRepository(id="orca-graph", display_name="orca-graph", description="", excluded=False,
                        present=True, last_seen_at=clock.now()))
    db.commit()
    read_events(user_client, send(user_client, conv, "How many KPIs?").json()["run_id"])
    second = factory.drivers[1]
    assert second.options.resume == SID
    assert second.prompt.startswith("<platform_notice>") and second.prompt.endswith("How many KPIs?")
    assert "id: orca-graph" in second.prompt and "id: projects" in second.prompt
    assert "id: people" not in second.prompt
    stored = db.scalars(select(Message).where(Message.conversation_id == conv, Message.role == "user")).all()
    assert stored[-1].content == "How many KPIs?"  # the notice is for the agent only
    # Announced once: the next message goes through unchanged.
    read_events(user_client, send(user_client, conv, "And per project?").json()["run_id"])
    assert factory.drivers[2].prompt == "And per project?"


def test_conversation_from_before_the_fingerprint_gets_the_current_list(user_client, db, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    db.expire_all()
    assert db.get(Conversation, conv).repos_fingerprint
    db.get(Conversation, conv).repos_fingerprint = None  # as left by migration 0004
    db.commit()
    read_events(user_client, send(user_client, conv, "Again?").json()["run_id"])
    assert "<platform_notice>" in factory.drivers[1].prompt


def test_notice_is_repeated_when_the_announcing_run_produced_nothing(user_client, db, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    db.add(KgRepository(id="orca-graph", display_name="orca-graph", description="", excluded=False,
                        present=True, last_seen_at=clock.now()))
    db.commit()
    factory.scripts = [
        [AssistantMessage(content=[TextBlock("Rate limited")], model="<synthetic>", error="rate_limit"),
         result(is_error=True, api_error_status=429)],
        recorded_success(),
    ]
    events = read_events(user_client, send(user_client, conv, "KPIs?").json()["run_id"])
    assert events[-1]["type"] == "run_failed"
    assert "<platform_notice>" in factory.drivers[1].prompt
    read_events(user_client, send(user_client, conv, "KPIs, again?").json()["run_id"])
    assert "<platform_notice>" in factory.drivers[2].prompt  # not lost to the failed run
    assert "id: orca-graph" in factory.drivers[2].prompt


def test_first_message_has_no_notice(user_client, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv, "Hello").json()["run_id"])
    assert factory.drivers[0].prompt == "Hello"


def test_resume_fallback_when_session_file_is_missing(user_client, db, ready, factory):
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    read_events(user_client, send(user_client, conv, "Who funds the first one?").json()["run_id"])
    second = factory.drivers[1]
    assert second.options.resume is None
    assert "<earlier_conversation>" in second.prompt and "How many projects are there?" in second.prompt
    assert "There are **3** projects" in second.prompt and second.prompt.endswith("Who funds the first one?")


def test_resume_fallback_when_resume_fails(user_client, app, settings, db, ready):
    f = FakeFactory(
        recorded_success(),
        [CLIConnectionError("No conversation found with session ID")],  # resume with an invalid id
        recorded_success("99999999-2222-3333-4444-555555555555"),
    )
    app.state.run_manager.driver_factory = f
    conv = new_conv(user_client)
    read_events(user_client, send(user_client, conv).json()["run_id"])
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    proj = Path(settings.data_dir) / "users" / user.id / "claude" / "projects" / "p"
    proj.mkdir(parents=True)
    (proj / f"{SID}.jsonl").write_text("{}")
    evs = read_events(user_client, send(user_client, conv, "And the second?").json()["run_id"])
    assert evs[-1]["type"] == "run_completed"
    assert f.drivers[1].options.resume == SID
    assert f.drivers[2].options.resume is None and "<earlier_conversation>" in f.drivers[2].prompt
    db.expire_all()
    assert db.get(Conversation, conv).sdk_session_id == "99999999-2222-3333-4444-555555555555"


def test_interrupted_runs_are_closed_at_startup(settings, engine, db):
    from app.main import create_app
    from .conftest import make_user as mk
    u = mk(db, "x@example.org")
    c = Conversation(owner_id=u.id)
    db.add(c)
    db.flush()
    run = Run(user_id=u.id, conversation_id=c.id, status="running")
    db.add(run)
    db.flush()
    db.add(Message(conversation_id=c.id, seq=1, role="assistant", status="running", run_id=run.id))
    db.commit()
    create_app(settings)
    db.expire_all()
    assert db.get(Run, run.id).status == "failed" and db.get(Run, run.id).error_code == "interrupted"


def test_e2e_stub_driver_follows_the_repository_snapshot(user_client, app, db, ready):
    from app.e2e_stubs import stub_driver_factory
    app.state.run_manager.driver_factory = stub_driver_factory
    run_id = send(user_client, new_conv(user_client)).json()["run_id"]
    evs = read_events(user_client, run_id)
    assert evs[-1]["type"] == "run_completed"
    assert {e["repository"] for e in evs if e["type"] == "tool_call_started"} == {"projects", "people"}
    assert "Repositories offered: people, projects." in "".join(e.get("text", "") for e in evs)


def test_e2e_stubs_are_off_by_default(settings):
    assert settings.e2e_stubs is False
