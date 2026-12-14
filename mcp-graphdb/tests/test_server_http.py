"""6.6: the MCP server over streamable HTTP with bearer auth and audit logging."""
import json
import logging
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from mcp_graphdb.server import create_asgi_app

from .fakes import PASSWORD, TOKEN, tsv

FILE_TOOLS = {"export_query", "create_file"}
EXPECTED_TOOLS = {"list_repositories", "sparql_query", "list_named_graphs", "schema_summary",
                  "describe_resource", "search_labels"}


@pytest.fixture
def server_url(settings, tools, fake_graphdb):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s"], [["<http://ex/1>"]])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_asgi_app(settings, tools)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(timeout=5)


async def _session_call(url, headers, fn):
    async with create_mcp_http_client(headers=headers) as http:
        async with streamable_http_client(f"{url}/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await fn(session)


def test_unauthenticated_rejected(server_url):
    r = httpx.post(f"{server_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    r = httpx.post(f"{server_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Authorization": "Bearer wrong", "Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    assert httpx.get(f"{server_url}/healthz").status_code == 200


async def test_lists_six_read_only_tools_and_two_file_tools(server_url):
    result = await _session_call(server_url, {"Authorization": f"Bearer {TOKEN}"}, lambda s: s.list_tools())
    tools = {t.name: t for t in result.tools}
    assert set(tools) == EXPECTED_TOOLS | FILE_TOOLS
    for name, t in tools.items():
        props = set((t.input_schema or {}).get("properties", {}))
        assert not props & {"endpoint", "url", "base_url", "host"}, name
        if name in FILE_TOOLS:  # they create a download, never touch the graph
            assert t.annotations.read_only_hint is False and t.annotations.destructive_hint is False
        else:
            assert t.annotations.read_only_hint is True
        if name not in ("list_repositories", "create_file"):
            assert "repository" in t.input_schema.get("required", []), name


async def test_query_emits_one_audit_line_with_user(server_url, caplog):
    async def call(s):
        return await s.call_tool("sparql_query", {"repository": "projects", "query": "SELECT ?s WHERE { ?s ?p ?o }"})

    with caplog.at_level(logging.INFO, logger="mcp_graphdb.audit"):
        res = await _session_call(server_url, {"Authorization": f"Bearer {TOKEN}", "X-Platform-User": "u-42"}, call)
    assert res.is_error is False
    payload = res.structured_content or json.loads(res.content[0].text)
    assert payload["rows"] == [{"s": {"type": "iri", "value": "http://ex/1"}}]
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "mcp_graphdb.audit"]
    assert len(lines) == 1
    assert lines[0]["user"] == "u-42" and lines[0]["repository"] == "projects"
    assert PASSWORD not in caplog.text and TOKEN not in caplog.text


async def test_tool_errors_are_reported_as_tool_errors(server_url):
    async def call(s):
        return await s.call_tool("sparql_query", {"repository": "projects", "query": "DROP ALL"})

    res = await _session_call(server_url, {"Authorization": f"Bearer {TOKEN}"}, call)
    assert res.is_error is True and "Only read queries" in res.content[0].text


async def test_unexpected_errors_reach_the_agent_with_a_clear_message(server_url, fake_graphdb):
    def boom(repo, q, accept):
        raise RuntimeError("parser exploded")
    fake_graphdb.responder = boom

    async def call(s):
        return await s.call_tool("sparql_query", {"repository": "projects", "query": "SELECT ?s WHERE { ?s ?p ?o }"})

    res = await _session_call(server_url, {"Authorization": f"Bearer {TOKEN}"}, call)
    text = res.content[0].text
    assert res.is_error is True and "Internal error in the knowledge-graph tool server" in text
    assert "not a problem with the query or the data" in text and "parser exploded" not in text
