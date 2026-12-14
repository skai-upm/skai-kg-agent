"""Against a seeded test GraphDB (scripts/seed_dev_graphdb.py, for example the end-to-end stack's on
:7210; see the root README), with an account that CAN write (`writer`).

    GRAPHDB_URL=http://localhost:7210 pytest tests/integration

Shows that the graph stays unchanged even when the platform uses a write-capable account:
GraphDB itself refuses an update sent as a query, and the MCP client refuses every write before
sending it.
"""
import os

import httpx
import pytest

from mcp_graphdb.config_client import KgConfig, RepoMeta
from mcp_graphdb.errors import WriteRefused
from mcp_graphdb.graphdb import GraphDBClient

URL = os.environ.get("GRAPHDB_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set GRAPHDB_URL to run against a seeded test GraphDB")
WRITER = ("writer", os.environ.get("DEV_GRAPHDB_WRITER_PASSWORD", "writer-dev-password"))
INSERT = "INSERT DATA { <urn:barrier:s> <urn:barrier:p> <urn:barrier:o> }"


def size() -> int:
    return int(httpx.get(f"{URL}/repositories/projects/size", auth=WRITER).raise_for_status().text)


def test_writer_account_really_can_write():
    # Sanity: the account used below is write-capable, so the barrier is the platform's own.
    auth = httpx.get(f"{URL}/rest/security/authenticated-user", auth=WRITER).raise_for_status().json()
    assert any(a.startswith("WRITE_REPO_") for a in auth["authorities"]), auth


def test_graphdb_refuses_an_update_sent_as_a_query():
    before = size()
    r = httpx.post(f"{URL}/repositories/projects", data={"query": INSERT}, auth=WRITER)
    assert r.status_code >= 400
    assert size() == before


async def test_mcp_client_refuses_every_write_before_sending():
    before = size()
    cfg = KgConfig("ok", URL, WRITER[0], WRITER[1], {"projects": RepoMeta("projects", "P", "")})
    client = GraphDBClient(10)
    with pytest.raises(WriteRefused):
        await client.select(cfg, "projects", INSERT, 10)
    async with client._client(cfg) as c:
        for call in (
            lambda: c.post(f"{URL}/repositories/projects/statements", data={"update": INSERT}),
            lambda: c.post(f"{URL}/repositories/projects/statements", content=b"<urn:a> <urn:b> <urn:c> .",
                           headers={"content-type": "application/n-triples"}),
            lambda: c.post(f"{URL}/repositories/projects", data={"query": "SELECT * {?s ?p ?o} LIMIT 1",
                                                                 "update": INSERT}),
            lambda: c.delete(f"{URL}/repositories/projects/statements"),
        ):
            with pytest.raises(WriteRefused):
                await call()
    rows = await client.select(cfg, "projects", "SELECT ?s WHERE { ?s ?p ?o } LIMIT 3", 3)
    assert len(rows.rows) == 3  # reads still work with the same account
    assert size() == before


async def test_plain_string_results_from_real_graphdb():
    """GraphDB writes `hola` unquoted in TSV; the client reads JSON, so text columns work."""
    reader = ("reader", os.environ.get("DEV_GRAPHDB_READER_PASSWORD", "reader-dev-password"))
    cfg = KgConfig("ok", URL, *reader, {"projects": RepoMeta("projects", "P", "")})
    res = await GraphDBClient(30).select(
        cfg, "projects", 'SELECT ("hola" AS ?x) ("42" AS ?s) (42 AS ?n) ("hola"@es AS ?l) WHERE {}', 10)
    row = res.rows[0]
    assert row["x"] == {"type": "literal", "value": "hola"}
    assert row["s"] == {"type": "literal", "value": "42"}
    assert row["n"]["value"] == "42" and row["n"]["datatype"].endswith("#integer")
    assert row["l"] == {"type": "literal", "value": "hola", "lang": "es"}
