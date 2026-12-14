"""Outbound request allowlist: nothing but the two read requests ever reaches GraphDB."""
import logging

import httpx
import pytest

from mcp_graphdb.config_client import KgConfig, RepoMeta
from mcp_graphdb.errors import WRITE_REFUSED_MARKER, WriteRefused
from mcp_graphdb.graphdb import GraphDBClient, guard_request

from .fakes import HOST, PASSWORD

BASE = f"http://{HOST}"
CFG = KgConfig("ok", BASE, "writer", PASSWORD, {"projects": RepoMeta("projects", "P", "")})
READ = "SELECT ?s WHERE { ?s ?p ?o } LIMIT 5"


def _form(**fields) -> bytes:
    return httpx.Request("POST", BASE, data=fields).content


def _req(method, path, *, content=None, ctype="application/x-www-form-urlencoded", base=BASE):
    headers = {"content-type": ctype} if content is not None else {}
    return httpx.Request(method, base + path, content=content, headers=headers)


@pytest.mark.parametrize("req", [
    _req("POST", "/repositories/projects", content=_form(query=READ, timeout="30", infer="true")),
    _req("POST", "/repositories/projects", content=_form(query="ASK { ?s ?p ?o }")),
    _req("POST", "/repositories/my%2Frepo", content=_form(query=READ)),
    _req("GET", "/repositories/projects/contexts"),
])
def test_read_requests_allowed(req):
    guard_request(BASE, req)


@pytest.mark.parametrize("req,why", [
    (_req("POST", "/repositories/projects/statements", content=_form(update="DROP ALL")), "path"),
    (_req("POST", "/repositories/projects/statements", content=b"<a> <b> <c> .", ctype="text/turtle"), "path"),
    (_req("PUT", "/repositories/projects/statements", content=b"", ctype="text/turtle"), "path"),
    (_req("DELETE", "/repositories/projects/statements"), "path"),
    (_req("DELETE", "/repositories/projects"), "path"),
    (_req("POST", "/repositories/projects", content=_form(update="DROP ALL")), "only a read query"),
    (_req("POST", "/repositories/projects", content=_form(query=READ, update="DROP ALL")), "only a read query"),
    (_req("POST", "/repositories/projects", content=_form(query=READ, extra="x")), "only a read query"),
    (_req("POST", "/repositories/projects", content=b"query=" + b"a" * 3 + b"&query=b"), "only a read query"),
    (_req("POST", "/repositories/projects", content=_form(query="INSERT DATA { <a:a> <a:b> <a:c> }")), "read-only"),
    (_req("POST", "/repositories/projects", content=_form(query="SELECT * WHERE { SERVICE <x:y> { ?s ?p ?o } }")),
     "not a plain read query"),
    (_req("POST", "/repositories/projects", content=READ.encode(), ctype="application/sparql-query"), "body"),
    (_req("POST", "/repositories/projects?update=DROP%20ALL", content=_form(query=READ)), "query string"),
    (_req("GET", "/repositories/projects?query=SELECT"), "query string"),
    (_req("POST", "/rest/repositories", content=b"{}", ctype="application/json"), "path"),
    (_req("DELETE", "/rest/repositories/projects"), "path"),
    (_req("POST", "/rest/security/users/x", content=b"{}", ctype="application/json"), "path"),
    (_req("GET", "/repositories/projects/size"), "path"),
    (_req("POST", "/repositories/projects", content=_form(query=READ), base="http://other.example"), "endpoint"),
])
def test_everything_else_refused(req, why, caplog):
    with caplog.at_level(logging.WARNING, logger="mcp_graphdb.graphdb"):
        with pytest.raises(WriteRefused) as exc:
            guard_request(BASE, req)
    msg = str(exc.value)
    assert msg.startswith(WRITE_REFUSED_MARKER)
    assert HOST not in msg and PASSWORD not in msg and "other.example" not in msg
    assert "outbound_request_refused" in caplog.text


async def test_refused_request_never_reaches_graphdb():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"head": {"vars": ["s"]}, "results": {"bindings": []}})

    client = GraphDBClient(5, transport=httpx.MockTransport(handler))
    async with client._client(CFG) as c:
        for call in (
            lambda: c.post(f"{BASE}/repositories/projects/statements", data={"update": "DROP ALL"}),
            lambda: c.post(f"{BASE}/repositories/projects", data={"query": READ, "update": "CLEAR ALL"}),
            lambda: c.put(f"{BASE}/repositories/projects/statements", content=b"<a:a> <a:b> <a:c> ."),
            lambda: c.delete(f"{BASE}/repositories/projects"),
        ):
            with pytest.raises(WriteRefused):
                await call()
    assert seen == []
    # A read through the client's own methods still goes out.
    rows = await client.select(CFG, "projects", READ, 10)
    assert rows.rows == [] and len(seen) == 1 and seen[0].url.path == "/repositories/projects"
