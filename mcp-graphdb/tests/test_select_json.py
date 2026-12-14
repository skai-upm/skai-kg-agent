"""SELECT results are read as streamed SPARQL JSON (GraphDB's TSV leaves plain strings unquoted)."""
import json

import httpx
import pytest

from mcp_graphdb.errors import KGUnavailable
from mcp_graphdb.graphdb import BindingsReader, GraphDBClient

from .test_clients import CFG

XSD = "http://www.w3.org/2001/XMLSchema#"
BODY = {"head": {"vars": ["x", "l", "n", "s42", "i", "opt"]}, "results": {"bindings": [
    {"x": {"type": "literal", "value": "hola"},
     "l": {"type": "literal", "xml:lang": "es", "value": "hola"},
     "n": {"type": "literal", "datatype": XSD + "integer", "value": "3"},
     "s42": {"type": "literal", "datatype": XSD + "string", "value": "42"},
     "i": {"type": "uri", "value": "http://ex/a"}},
    {"x": {"type": "literal", "value": "tab\there, \"quotes\", ] and } · Ñandú, índice"}},
]}}


def _chunked(text: str, size: int):
    async def gen():
        for i in range(0, len(text), size):
            yield text[i:i + size].encode()

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            async for c in gen():
                yield c
    return Stream()


def _client(text: str, chunk: int = 7, seen: dict | None = None):
    def handle(req: httpx.Request):
        if seen is not None:
            seen["accept"] = req.headers.get("accept")
        return httpx.Response(200, stream=_chunked(text, chunk),
                              headers={"content-type": "application/sparql-results+json"})
    return GraphDBClient(5, transport=httpx.MockTransport(handle))


@pytest.mark.parametrize("chunk", [1, 3, 7, 64, 100_000])
async def test_plain_strings_and_types_survive_any_chunking(chunk):
    seen = {}
    res = await _client(json.dumps(BODY, indent=2), chunk, seen).select(CFG, "projects", "SELECT * {}", 10)
    assert seen["accept"] == "application/sparql-results+json"
    assert res.variables == ["x", "l", "n", "s42", "i", "opt"] and res.truncated is False
    r0, r1 = res.rows
    assert r0["x"] == {"type": "literal", "value": "hola"}
    assert r0["l"] == {"type": "literal", "value": "hola", "lang": "es"}
    assert r0["n"] == {"type": "literal", "value": "3", "datatype": XSD + "integer"}
    assert r0["s42"] == {"type": "literal", "value": "42"}  # a string, not the number 42
    assert r0["i"] == {"type": "iri", "value": "http://ex/a"} and "opt" not in r0
    assert r1["x"]["value"] == 'tab\there, "quotes", ] and } · Ñandú, índice'


async def test_row_cap_stops_reading():
    rows = [{"s": {"type": "literal", "value": f"v{i}"}} for i in range(1000)]
    text = json.dumps({"head": {"vars": ["s"]}, "results": {"bindings": rows}})
    res = await _client(text, 50).select(CFG, "projects", "SELECT ?s {}", 10)
    assert len(res.rows) == 10 and res.truncated is True


async def test_byte_cap_truncates_cleanly():
    rows = [{"s": {"type": "literal", "value": "x" * 100}} for i in range(1000)]
    text = json.dumps({"head": {"vars": ["s"]}, "results": {"bindings": rows}})
    res = await _client(text, 512).select(CFG, "projects", "SELECT ?s {}", 10_000, max_bytes=5_000)
    assert res.truncated is True and 0 < len(res.rows) < 1000
    assert all(r["s"]["value"] == "x" * 100 for r in res.rows)  # only complete rows


async def test_cut_off_response_is_an_error_not_a_silent_partial_result():
    text = json.dumps(BODY)[:-30]
    with pytest.raises(KGUnavailable, match="incomplete"):
        await _client(text).select(CFG, "projects", "SELECT * {}", 10)


async def test_empty_result():
    res = await _client(json.dumps({"head": {"vars": ["s"]}, "results": {"bindings": []}})).select(
        CFG, "projects", "SELECT ?s {}", 10)
    assert res.variables == ["s"] and res.rows == [] and res.truncated is False


def test_reader_waits_for_complete_objects():
    r = BindingsReader()
    assert r.feed('{"head":{"vars":["a"]},"results":{"bindings":[{"a":{"type":"lit') == []
    assert r.variables == ["a"]
    assert r.feed('eral","value":"v"}}') == [{"a": {"type": "literal", "value": "v"}}]
    assert r.feed("]}}") == [] and r.done
