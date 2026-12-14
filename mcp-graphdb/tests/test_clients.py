"""6.1: config client caching and GraphDB client error mapping."""
import httpx
import pytest

from mcp_graphdb.config_client import ConfigClient, KgConfig, RepoMeta
from mcp_graphdb.errors import KGUnavailable, QueryTimeout
from mcp_graphdb.graphdb import GraphDBClient

from .fakes import HOST, PASSWORD, TOKEN, backend_transport, config


async def test_config_cached_until_ttl():
    state = {"config": config(), "calls": 0}
    now = [1000.0]
    cc = ConfigClient("http://backend.test", TOKEN, 30, transport=backend_transport(state), monotonic=lambda: now[0])
    assert set((await cc.get()).repositories) == {"projects", "people"}
    state["config"] = config(repos=("projects",))
    now[0] += 29
    assert set((await cc.get()).repositories) == {"projects", "people"} and state["calls"] == 1
    now[0] += 2
    assert set((await cc.get()).repositories) == {"projects"} and state["calls"] == 2


async def test_config_wrong_token_unavailable():
    state = {"config": config()}
    cc = ConfigClient("http://backend.test", "wrong", 30, transport=backend_transport(state))
    with pytest.raises(KGUnavailable):
        await cc.get()


CFG = KgConfig("ok", f"http://{HOST}", "reader", PASSWORD, {"projects": RepoMeta("projects", "P", "")})


def _client(handler):
    return GraphDBClient(5, transport=httpx.MockTransport(handler))


def _no_secrets(exc):
    text = str(exc)
    assert PASSWORD not in text and HOST not in text and "reader" not in text


async def test_connection_refused():
    def h(req):
        raise httpx.ConnectError("Connection refused to " + HOST, request=req)
    with pytest.raises(KGUnavailable) as e:
        await _client(h).select(CFG, "projects", "SELECT * WHERE {?s ?p ?o}", 10)
    _no_secrets(e.value)


async def test_server_error():
    with pytest.raises(KGUnavailable) as e:
        await _client(lambda req: httpx.Response(503, text=f"down at {HOST}")).select(CFG, "projects", "ASK{}", 10)
    _no_secrets(e.value)


async def test_timeout():
    def h(req):
        raise httpx.ReadTimeout("slow", request=req)
    with pytest.raises(QueryTimeout, match="time limit"):
        await _client(h).select(CFG, "projects", "SELECT * WHERE {?s ?p ?o}", 10)


async def test_server_side_timeout_message():
    with pytest.raises(QueryTimeout):
        await _client(lambda req: httpx.Response(500, text="Query evaluation took too long")).ask(CFG, "projects", "ASK{}")


async def test_requests_use_basic_auth_and_timeout_param():
    seen = {}

    def h(req):
        seen["auth"], seen["body"] = req.headers.get("authorization"), req.content.decode()
        return httpx.Response(200, json={"head": {"vars": ["s"]}, "results": {"bindings": []}})
    await _client(h).select(CFG, "projects", "SELECT ?s WHERE {?s ?p ?o}", 10)
    assert seen["auth"].startswith("Basic ") and "timeout=5" in seen["body"]
