"""export_query and create_file: formats, read-only checks, limits and the hand-off to the backend."""
import csv
import io
import json

import httpx
import pytest
from openpyxl import load_workbook
from rdflib import Graph

from mcp_graphdb.config_client import ConfigClient
from mcp_graphdb.errors import InvalidArgument, WriteRefused
from mcp_graphdb.filestore import FileNotStored, FileStoreClient
from mcp_graphdb.graphdb import GraphDBClient
from mcp_graphdb.tools import KGTools

from .fakes import TOKEN, backend_transport, tsv

USER, CONV = "user-123", "conv-9"


class FakeStore:
    def __init__(self, status=200, detail=None):
        self.uploads: list[dict] = []
        self.status, self.detail = status, detail

    def handle(self, req: httpx.Request):
        assert req.url.path == "/internal/files"
        self.uploads.append({"auth": req.headers.get("authorization"), "user": req.headers.get("x-platform-user"),
                             "conversation": req.headers.get("x-platform-conversation"),
                             "name": req.headers.get("x-file-name"), "data": req.content})
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": {"code": "x", "message": self.detail}})
        name = req.headers["x-file-name"]
        return httpx.Response(200, json={"url": f"https://kg.example.org/files/TOKEN/{name}", "filename": name,
                                         "media_type": "x", "size_bytes": len(req.content),
                                         "expires_at": "2026-12-13T10:00:00+00:00"})


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def ftools(settings, backend_state, fake_graphdb, store):
    cc = ConfigClient(settings.backend_internal_url, TOKEN, 30, transport=backend_transport(backend_state))
    files = FileStoreClient(settings.backend_internal_url, TOKEN, transport=httpx.MockTransport(store.handle))
    return KGTools(settings, cc, GraphDBClient(settings.query_timeout_seconds, transport=fake_graphdb.transport()),
                   files)


ROWS = [["<http://ex/k1>", '"KPI 1"', '"3"^^<http://www.w3.org/2001/XMLSchema#integer>'],
        ["<http://ex/k2>", '"=HYPERLINK(\\"x\\")"', '"2.5"^^<http://www.w3.org/2001/XMLSchema#decimal>']]


def kpis(repo, q, accept):
    return tsv(["kpi", "label", "value"], ROWS)


async def test_select_to_csv_returns_only_the_link(ftools, fake_graphdb, store):
    fake_graphdb.responder = kpis
    out = await ftools.export_query(USER, CONV, "projects", "SELECT ?kpi ?label ?value WHERE { ?kpi ?p ?o }",
                                    "csv", "kpis")
    assert out["url"] == "https://kg.example.org/files/TOKEN/kpis.csv" and out["rows"] == 2
    assert out["truncated"] is False and "note" not in out and "label" not in json.dumps(out)  # no data back
    up = store.uploads[0]
    assert up["auth"] == f"Bearer {TOKEN}" and up["user"] == USER and up["conversation"] == CONV
    rows = list(csv.reader(io.StringIO(up["data"].decode())))
    assert rows == [["kpi", "label", "value"], ["http://ex/k1", "KPI 1", "3"],
                    ["http://ex/k2", '=HYPERLINK("x")', "2.5"]]


async def test_select_to_xlsx_keeps_numbers_and_never_formulas(ftools, fake_graphdb, store):
    fake_graphdb.responder = kpis
    await ftools.export_query(USER, CONV, "projects", "SELECT * WHERE { ?kpi ?p ?o }", "xlsx")
    ws = load_workbook(io.BytesIO(store.uploads[0]["data"])).active
    values = [[c.value for c in r] for r in ws.iter_rows()]
    assert values[0] == ["kpi", "label", "value"]
    assert values[1] == ["http://ex/k1", "KPI 1", 3]
    assert values[2][1] == '=HYPERLINK("x")' and ws.cell(3, 2).data_type == "s"
    assert values[2][2] == 2.5
    assert store.uploads[0]["name"] == "projects.xlsx"


async def test_select_to_json_and_tsv(ftools, fake_graphdb, store):
    fake_graphdb.responder = kpis
    await ftools.export_query(USER, None, "projects", "SELECT * WHERE { ?kpi ?p ?o }", "json", "out.json")
    data = json.loads(store.uploads[0]["data"])
    assert data["variables"] == ["kpi", "label", "value"] and data["rows"][0]["label"] == "KPI 1"
    assert store.uploads[0]["conversation"] is None
    await ftools.export_query(USER, None, "projects", "SELECT * WHERE { ?kpi ?p ?o }", "TSV", "out.csv")
    assert store.uploads[1]["name"] == "out.tsv" and store.uploads[1]["data"].startswith(b"kpi\tlabel\tvalue\n")


@pytest.mark.parametrize("fmt,parse", [("ttl", "turtle"), ("nt", "nt"), ("jsonld", "json-ld"), ("rdf", "xml")])
async def test_construct_formats(ftools, fake_graphdb, store, fmt, parse):
    nt = "<http://ex/k1> <http://www.w3.org/2000/01/rdf-schema#label> \"KPI 1\" .\n<http://ex/k1> <http://ex/v> \"3\" .\n"
    fake_graphdb.responder = lambda repo, q, accept: httpx.Response(200, text=nt)
    out = await ftools.export_query(USER, CONV, "projects", "CONSTRUCT WHERE { ?s ?p ?o }", fmt)
    assert out["triples"] == 2
    g = Graph().parse(data=store.uploads[0]["data"], format=parse)
    assert len(g) == 2


async def test_export_uses_the_export_limits_not_the_chat_limits(ftools, fake_graphdb, store, settings):
    settings.export_row_limit = 1500
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s"], [[f"<http://ex/{i}>"] for i in range(2000)])
    out = await ftools.export_query(USER, CONV, "projects", "SELECT ?s WHERE { ?s ?p ?o }", "csv")
    assert out["rows"] == 1500 > settings.row_limit and out["truncated"] is True and "incomplete" in out["note"]
    assert "LIMIT 1501" in fake_graphdb.requests[0]["form"]["query"][0]


@pytest.mark.parametrize("query", ["DELETE WHERE { ?s ?p ?o }", "INSERT DATA { <http://a> <http://b> <http://c> }",
                                   "DROP ALL"])
async def test_update_as_export_is_a_write_attempt(ftools, fake_graphdb, store, query):
    with pytest.raises(WriteRefused, match="^Write refused:"):
        await ftools.export_query(USER, CONV, "projects", query, "csv")
    assert fake_graphdb.requests == [] and store.uploads == []


async def test_wrong_format_for_the_query_form(ftools, fake_graphdb, store):
    with pytest.raises(InvalidArgument, match="ttl, nt, jsonld, rdf"):
        await ftools.export_query(USER, CONV, "projects", "CONSTRUCT WHERE { ?s ?p ?o }", "csv")
    with pytest.raises(InvalidArgument, match="csv, tsv, json, xlsx"):
        await ftools.export_query(USER, CONV, "projects", "SELECT * WHERE { ?s ?p ?o }", "ttl")
    with pytest.raises(InvalidArgument, match="nothing to export"):
        await ftools.export_query(USER, CONV, "projects", "ASK { ?s ?p ?o }", "csv")
    assert fake_graphdb.requests == [] and store.uploads == []


async def test_unknown_repository_is_refused(ftools, store):
    with pytest.raises(InvalidArgument, match="Available repositories"):
        await ftools.export_query(USER, CONV, "hr", "SELECT * WHERE { ?s ?p ?o }", "csv")
    assert store.uploads == []


async def test_backend_refusal_becomes_a_tool_error(settings, backend_state, fake_graphdb):
    store = FakeStore(status=429, detail="This user already has 100 files (the limit is 100).")
    cc = ConfigClient(settings.backend_internal_url, TOKEN, 30, transport=backend_transport(backend_state))
    t = KGTools(settings, cc, GraphDBClient(transport=fake_graphdb.transport()),
                FileStoreClient(settings.backend_internal_url, TOKEN, transport=httpx.MockTransport(store.handle)))
    with pytest.raises(FileNotStored, match="File not created: This user already has 100 files"):
        await t.create_file(USER, CONV, "a.md", "# hi")


async def test_oversized_export_is_not_uploaded(ftools, fake_graphdb, store, settings):
    settings.export_max_bytes = 50
    fake_graphdb.responder = kpis
    with pytest.raises(FileNotStored, match="larger than"):
        await ftools.export_query(USER, CONV, "projects", "SELECT * WHERE { ?s ?p ?o }", "json")
    assert store.uploads == []


async def test_create_file_text_and_xlsx(ftools, store):
    out = await ftools.create_file(USER, CONV, "informe.md", "# Informe\n\nTodo bien.")
    assert out["url"].endswith("/informe.md") and store.uploads[0]["data"] == "# Informe\n\nTodo bien.".encode()
    await ftools.create_file(USER, CONV, "tabla.xlsx", "kpi,valor\nK1,=1+1\n")
    ws = load_workbook(io.BytesIO(store.uploads[1]["data"])).active
    assert [[c.value for c in r] for r in ws.iter_rows()] == [["kpi", "valor"], ["K1", "=1+1"]]
    assert ws.cell(2, 2).data_type == "s"


@pytest.mark.parametrize("name", ["page.html", "run.sh", "noext", "x.exe"])
async def test_create_file_refuses_other_types(ftools, store, name):
    with pytest.raises(InvalidArgument, match="Unsupported file type"):
        await ftools.create_file(USER, CONV, name, "x")
    assert store.uploads == []


async def test_without_a_store_files_are_unavailable(tools):
    with pytest.raises(FileNotStored):
        await tools.create_file(USER, CONV, "a.md", "x")
