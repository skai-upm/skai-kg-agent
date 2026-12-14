"""SPARQL classification: only SELECT/ASK/CONSTRUCT/DESCRIBE, never updates, never SERVICE."""
from dataclasses import dataclass

from pyparsing import ParseException, ParseResults
from rdflib.plugins.sparql.parser import parseQuery, parseUpdate
from rdflib.plugins.sparql.parserutils import CompValue

from .errors import QueryRejected, WriteRefused

READ_FORMS = {"SelectQuery": "select", "AskQuery": "ask", "ConstructQuery": "construct", "DescribeQuery": "describe"}
MAX_QUERY_CHARS = 20_000


@dataclass(frozen=True)
class QueryInfo:
    form: str  # select | ask | construct | describe
    has_limit: bool
    has_trailing_values: bool

    @property
    def can_append_limit(self) -> bool:
        return self.form != "ask" and not self.has_limit and not self.has_trailing_values


def _contains_service(node) -> bool:
    if isinstance(node, CompValue):
        if node.name == "ServiceGraphPattern":
            return True
        return any(_contains_service(v) for v in node.values())
    if isinstance(node, (ParseResults, list, tuple)):
        return any(_contains_service(v) for v in node)
    if isinstance(node, dict):
        return any(_contains_service(v) for v in node.values())
    return False


def classify(query: str) -> QueryInfo:
    if not query or not query.strip():
        raise QueryRejected("The query is empty.")
    if len(query) > MAX_QUERY_CHARS:
        raise QueryRejected(f"The query is longer than {MAX_QUERY_CHARS} characters.")
    try:
        parsed = parseQuery(query)
    except ParseException as exc:
        try:
            parseUpdate(query)
        except ParseException:
            raise QueryRejected(f"SPARQL syntax error: {exc}") from exc
        raise WriteRefused(
            "the knowledge graph is read-only. Only read queries (SELECT, ASK, CONSTRUCT, DESCRIBE) are allowed; "
            "updates such as INSERT, DELETE, LOAD, CLEAR, CREATE, DROP, COPY, MOVE or ADD are refused."
        ) from exc
    except Exception as exc:  # noqa: BLE001 - rdflib raises assorted errors on odd input
        raise QueryRejected(f"SPARQL syntax error: {exc}") from exc
    body = parsed[1]
    form = READ_FORMS.get(getattr(body, "name", ""))
    if form is None:
        raise QueryRejected("Only SELECT, ASK, CONSTRUCT and DESCRIBE queries are allowed.")
    if _contains_service(parsed):
        raise QueryRejected(
            "Federated queries (SERVICE) are not allowed. Query each repository separately with its own call "
            "and combine the results yourself."
        )
    # CompValue.get() returns the key name for missing keys, so test membership explicitly.
    has_limit = "limitoffset" in body and "limit" in body["limitoffset"]
    return QueryInfo(form=form, has_limit=has_limit, has_trailing_values="valuesClause" in body)
