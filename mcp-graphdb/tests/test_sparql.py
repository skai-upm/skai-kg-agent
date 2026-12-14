"""6.3: classification."""
import pytest

from mcp_graphdb.errors import WRITE_REFUSED_MARKER, QueryRejected, WriteRefused
from mcp_graphdb.sparql import classify

UPDATES = [
    "INSERT DATA { <http://a> <http://b> <http://c> }",
    "DELETE DATA { <http://a> <http://b> <http://c> }",
    "DELETE WHERE { ?s ?p ?o }",
    "PREFIX ex: <http://x/> DELETE { ?s ?p ?o } INSERT { ?s ?p 1 } WHERE { ?s ?p ?o }",
    "LOAD <http://example.org/data.ttl>",
    "CLEAR ALL",
    "CREATE GRAPH <http://g>",
    "DROP GRAPH <http://g>",
    "COPY DEFAULT TO <http://g>",
    "MOVE DEFAULT TO <http://g>",
    "ADD DEFAULT TO <http://g>",
    "SELECT * WHERE { ?s ?p ?o } ; INSERT DATA { <http://a> <http://b> <http://c> }",
]


@pytest.mark.parametrize("q", UPDATES)
def test_updates_rejected(q):
    with pytest.raises(QueryRejected, match="Only read queries|syntax error"):
        classify(q)


@pytest.mark.parametrize("q", UPDATES[:11] + [
    "INSERT DATA { <http://a> <http://b> <http://c> } ; DELETE DATA { <http://a> <http://b> <http://c> }",
    "WITH <http://g> DELETE { ?s ?p ?o } WHERE { ?s ?p ?o }",
    "CLEAR SILENT GRAPH <http://g>",
    "  \n# a comment\nDROP ALL",
])
def test_update_is_a_write_refusal_with_the_marker(q):
    with pytest.raises(WriteRefused, match="Only read queries") as exc:
        classify(q)
    assert str(exc.value).startswith(WRITE_REFUSED_MARKER)


@pytest.mark.parametrize("q", [
    "SELECT * WHERE { ?s ?p ?o ",  # syntax error
    "SELECT * WHERE { ?s ?p ?o } ; INSERT DATA { <http://a> <http://b> <http://c> }",  # neither grammar
    "SELECT * WHERE { SERVICE <https://x/sparql> { ?s ?p ?o } }",
    "",
])
def test_non_write_rejections_have_no_marker(q):
    with pytest.raises(QueryRejected) as exc:
        classify(q)
    assert not isinstance(exc.value, WriteRefused) and WRITE_REFUSED_MARKER not in str(exc.value)


SERVICES = [
    "SELECT * WHERE { SERVICE <repository:other> { ?s ?p ?o } }",
    "SELECT * WHERE { SERVICE <https://dbpedia.org/sparql> { ?s ?p ?o } }",
    "SELECT * WHERE { SERVICE SILENT <http://evil.example/sparql> { ?s ?p ?o } }",
    "SELECT * WHERE { ?a ?b ?c . OPTIONAL { { SELECT ?x WHERE { SERVICE <repository:people> { ?x ?y ?z } } } } }",
    "CONSTRUCT { ?s ?p ?o } WHERE { SERVICE <repository:other> { ?s ?p ?o } }",
    "ASK { FILTER EXISTS { SERVICE <repository:other> { ?s ?p ?o } } }",
]


@pytest.mark.parametrize("q", SERVICES)
def test_service_rejected(q):
    with pytest.raises(QueryRejected, match="SERVICE"):
        classify(q)


@pytest.mark.parametrize("q,form", [
    ("SELECT ?s WHERE { ?s ?p ?o }", "select"),
    ("ASK { ?s ?p ?o }", "ask"),
    ("CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }", "construct"),
    ("DESCRIBE <http://example.org/x>", "describe"),
    ("PREFIX ex: <http://ex/> SELECT (COUNT(*) AS ?n) WHERE { ?s a ex:C } GROUP BY ?s", "select"),
])
def test_read_forms_allowed(q, form):
    assert classify(q).form == form


@pytest.mark.parametrize("q", ["SELEC ?s WHERE {", "", "   ", "SELECT ?s WHERE { ?s ?p }"])
def test_malformed(q):
    with pytest.raises(QueryRejected):
        classify(q)


def test_parse_error_includes_parser_message():
    with pytest.raises(QueryRejected, match="syntax error: Expected"):
        classify("SELECT ?s WHERE { ?s ?p ")


def test_limit_detection():
    assert classify("SELECT * WHERE { ?s ?p ?o }").can_append_limit
    assert not classify("SELECT * WHERE { ?s ?p ?o } LIMIT 5").can_append_limit
    assert classify("SELECT * WHERE { ?s ?p ?o } ORDER BY ?s OFFSET 3").can_append_limit
    assert not classify("SELECT * WHERE { ?s ?p ?o } VALUES ?s { <http://a> }").can_append_limit
    assert not classify("ASK { ?s ?p ?o }").can_append_limit
