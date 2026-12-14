"""6.2, 6.4, 6.5: repository selection, query tool, helper tools, audit."""
import json
import logging

import httpx
import pytest

from mcp_graphdb.errors import InvalidArgument, KGNoLongerAvailable, QueryRejected

from .fakes import ask, config, tsv

USER = "user-123"


# ---------- 6.2 repository selection ----------

async def test_list_repositories_only_available(tools, backend_state):
    backend_state["config"] = config(repos=("projects",))  # backend omits excluded ones
    out = await tools.list_repositories(USER)
    assert out == {"repositories": [{"repository": "projects", "name": "Projects", "description": "About projects"}]}


@pytest.mark.parametrize("repo", ["excluded-one", "unknown", "../statements", "projects/statements",
                                  "http://evil.example/repositories/x", "projects?x=1", "", "projects%2Fstatements"])
async def test_bad_repository_refused_without_graphdb_call(tools, fake_graphdb, repo):
    with pytest.raises(InvalidArgument, match="Available repositories: people, projects"):
        await tools.sparql_query(USER, repo, "SELECT * WHERE { ?s ?p ?o }")
    assert fake_graphdb.requests == []


async def test_unusable_endpoint_refuses_everything(tools, backend_state, fake_graphdb):
    backend_state["config"] = config(repos=(), status="unsafe")
    with pytest.raises(KGNoLongerAvailable):
        await tools.sparql_query(USER, "projects", "SELECT * WHERE { ?s ?p ?o }")
    with pytest.raises(KGNoLongerAvailable):
        await tools.list_repositories(USER)
    assert fake_graphdb.requests == []


async def test_query_goes_to_named_repository_only(tools, fake_graphdb):
    await tools.sparql_query(USER, "projects", "SELECT ?s WHERE { ?s ?p ?o }")
    await tools.sparql_query(USER, "people", "SELECT ?s WHERE { ?s ?p ?o }")
    paths = [r["path"] for r in fake_graphdb.requests]
    assert paths == ["/repositories/projects", "/repositories/people"]
    assert all(r["method"] == "POST" and "statements" not in r["path"] for r in fake_graphdb.requests)


async def test_rejected_query_never_reaches_graphdb(tools, fake_graphdb):
    for q in ["INSERT DATA { <http://a> <http://b> <http://c> }",
              "SELECT * WHERE { SERVICE <repository:people> { ?s ?p ?o } }"]:
        with pytest.raises(QueryRejected):
            await tools.sparql_query(USER, "projects", q)
    assert fake_graphdb.requests == []


# ---------- 6.4 query tool ----------

async def test_select_truncated_at_row_limit(tools, fake_graphdb):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s"], [[f"<http://ex/{i}>"] for i in range(10_000)])
    out = await tools.sparql_query(USER, "projects", "SELECT ?s WHERE { ?s ?p ?o }")
    assert out["row_count"] == 500 and out["truncated"] is True and out["row_limit"] == 500
    assert out["rows"][0] == {"s": {"type": "iri", "value": "http://ex/0"}}
    sent = fake_graphdb.requests[0]["form"]["query"][0]
    assert sent.rstrip().endswith("LIMIT 501")


async def test_explicit_lower_limit(tools, fake_graphdb):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s"], [[f"<http://ex/{i}>"] for i in range(50)])
    out = await tools.sparql_query(USER, "projects", "SELECT ?s WHERE { ?s ?p ?o }", limit=10)
    assert out["row_count"] == 10 and out["truncated"] is True


async def test_typed_bindings(tools, fake_graphdb):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s", "label", "n", "b"], [
        ["<http://ex/madrid>", '"Madrid"@es', '"3"^^<http://www.w3.org/2001/XMLSchema#integer>', "_:b0"]])
    out = await tools.sparql_query(USER, "projects", "SELECT * WHERE { ?s ?p ?o }")
    row = out["rows"][0]
    assert row["label"] == {"type": "literal", "value": "Madrid", "lang": "es"}
    assert row["n"] == {"type": "literal", "value": "3", "datatype": "http://www.w3.org/2001/XMLSchema#integer"}
    assert row["s"]["type"] == "iri" and row["b"]["type"] == "bnode"
    assert out["truncated"] is False


async def test_ask_and_construct(tools, fake_graphdb):
    def responder(repo, q, accept):
        if accept == "application/sparql-results+json":
            return ask(True)
        nt = "\n".join(f"<http://ex/{i}> <http://ex/p> \"v{i}\" ." for i in range(3000))
        return httpx.Response(200, text=nt, headers={"content-type": "application/n-triples"})
    fake_graphdb.responder = responder
    assert (await tools.sparql_query(USER, "projects", "ASK { ?s ?p ?o }"))["boolean"] is True
    out = await tools.sparql_query(USER, "projects", "CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }")
    assert out["triple_count"] == 2000 and out["truncated"] is True and out["type"] == "construct"


# ---------- 6.5 helper tools ----------

async def test_list_named_graphs(tools):
    out = await tools.list_named_graphs(USER, "projects")
    assert out["named_graphs"] == ["http://g/1"]


async def test_schema_summary_shape(tools, fake_graphdb):
    def responder(repo, q, accept):
        if "?class" in q:
            return tsv(["class", "instances"], [["<http://ex/Project>", '"3"^^<http://www.w3.org/2001/XMLSchema#integer>']])
        return tsv(["property", "uses"], [["<http://ex/fundedBy>", '"3"^^<http://www.w3.org/2001/XMLSchema#integer>']])
    fake_graphdb.responder = responder
    out = await tools.schema_summary(USER, "projects")
    assert out["classes"] == [{"class": "http://ex/Project", "instances": 3}]
    assert out["properties"] == [{"property": "http://ex/fundedBy", "uses": 3}]


@pytest.mark.parametrize("iri", ["http://ex/a> } ; DROP ALL ; { <x", "not an iri", "http://ex/a b", 'http://e/"x',
                                 "http://ex/{x}", ""])
async def test_describe_rejects_bad_iri(tools, fake_graphdb, iri):
    with pytest.raises(InvalidArgument):
        await tools.describe_resource(USER, "projects", iri)
    assert fake_graphdb.requests == []


async def test_describe_shape(tools, fake_graphdb):
    def responder(repo, q, accept):
        if "?object" in q:
            return tsv(["predicate", "object"], [["<http://www.w3.org/2000/01/rdf-schema#label>", '"Alice"']])
        return tsv(["subject", "predicate"], [["<http://ex/p1>", "<http://ex/hasMember>"]])
    fake_graphdb.responder = responder
    out = await tools.describe_resource(USER, "people", "<http://ex/alice>")
    assert out["iri"] == "http://ex/alice"
    assert out["outgoing"][0]["object"] == {"type": "literal", "value": "Alice"}
    assert out["incoming"][0]["subject"]["value"] == "http://ex/p1"


@pytest.mark.parametrize("text", ['") } ; DROP ALL ; #', 'x" || true || "', 'a\\"b', "\n}", "it's"])
async def test_search_text_cannot_escape_literal(tools, fake_graphdb, text):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["cntUri", "cntStr"], []) if "listConnectors" in q else tsv(["resource", "label"], [])
    await tools.search_labels(USER, "projects", text)
    q = fake_graphdb.requests[-1]["form"]["query"][0]
    from rdflib import Graph, Literal, URIRef
    from rdflib.namespace import RDFS

    from mcp_graphdb.sparql import classify
    assert classify(q).form == "select"  # still a single well-formed read query
    g = Graph()
    g.add((URIRef("http://ex/hit"), RDFS.label, Literal(f"prefix {text} suffix")))
    g.add((URIRef("http://ex/miss"), RDFS.label, Literal("unrelated")))
    hits = {str(r.resource) for r in g.query(q)}
    assert hits == {"http://ex/hit"}  # the text was matched as data, nothing else


async def test_search_rejects_bad_lang_and_length(tools, fake_graphdb):
    with pytest.raises(InvalidArgument):
        await tools.search_labels(USER, "projects", "x", lang='en") } DROP ALL #')
    with pytest.raises(InvalidArgument):
        await tools.search_labels(USER, "projects", "x" * 201)


async def test_search_uses_lucene_when_present(tools, fake_graphdb):
    def responder(repo, q, accept):
        if "listConnectors" in q:
            return tsv(["cntUri", "cntStr"], [["<http://www.ontotext.com/connectors/lucene/instance#labels>", '"{}"']])
        assert "instance#labels" in q
        return tsv(["resource", "score", "label"], [["<http://ex/alice>", '"1.0"', '"Alice"']])
    fake_graphdb.responder = responder
    out = await tools.search_labels(USER, "people", "ali")
    assert out["method"] == "lucene" and out["matches"][0]["label"]["value"] == "Alice"


async def test_search_fallback_shape(tools, fake_graphdb):
    def responder(repo, q, accept):
        if "listConnectors" in q:
            return tsv(["cntUri", "cntStr"], [])
        return tsv(["resource", "label"], [["<http://ex/alice>", '"Alice Moreno"']])
    fake_graphdb.responder = responder
    out = await tools.search_labels(USER, "people", "moreno", lang="en")
    assert out["method"] == "contains" and out["matches"][0]["resource"]["value"] == "http://ex/alice"
    assert 'langMatches(lang(?label), "en")' in fake_graphdb.requests[-1]["form"]["query"][0]


# ---------- audit ----------

async def test_audit_line_per_operation(tools, fake_graphdb, caplog):
    fake_graphdb.responder = lambda repo, q, accept: tsv(["s"], [["<http://ex/1>"], ["<http://ex/2>"]])
    with caplog.at_level(logging.INFO, logger="mcp_graphdb.audit"):
        await tools.sparql_query(USER, "projects", "SELECT ?s WHERE { ?s ?p ?o }")
        with pytest.raises(QueryRejected):
            await tools.sparql_query(USER, "projects", "DROP ALL")
    entries = [json.loads(r.getMessage()) for r in caplog.records if r.name == "mcp_graphdb.audit"]
    assert len(entries) == 2
    ok, bad = entries
    assert ok["user"] == USER and ok["repository"] == "projects" and ok["count"] == 2 and ok["outcome"] == "ok"
    assert ok["query"] == "SELECT ?s WHERE { ?s ?p ?o }" and ok["duration_ms"] >= 0
    assert bad["outcome"] == "WriteRefused"  # a write attempt is audited as such
    assert "s3cret" not in caplog.text
