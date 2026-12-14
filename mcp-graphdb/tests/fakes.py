"""Fake backend config endpoint and fake GraphDB query endpoint (httpx transports)."""
import json
from urllib.parse import parse_qs

import httpx
from rdflib import BNode, Literal, URIRef
from rdflib.util import from_n3

TOKEN = "t" * 40
PASSWORD = "s3cret-graphdb-password"
HOST = "graphdb.internal.example:7200"


def backend_transport(state: dict) -> httpx.MockTransport:
    """state: {'calls': int, 'config': dict}"""

    def handle(req: httpx.Request):
        state["calls"] = state.get("calls", 0) + 1
        if req.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401)
        return httpx.Response(200, json=state["config"])

    return httpx.MockTransport(handle)


def config(repos=("projects", "people"), status="ok"):
    return {"status": status, "base_url": f"http://{HOST}", "username": "reader", "password": PASSWORD,
            "repositories": [{"id": r, "display_name": r.title(), "description": f"About {r}"} for r in repos]}


class FakeGraphDB:
    """Answers SPARQL by a user-supplied function: responder(repo, query, accept) -> httpx.Response."""

    def __init__(self, responder=None):
        self.requests: list[dict] = []
        self.responder = responder or (lambda repo, q, accept: tsv(["s"], []))

    def handle(self, req: httpx.Request):
        path = req.url.path
        form = parse_qs(req.content.decode()) if req.content else {}
        self.requests.append({"method": req.method, "path": path, "form": form,
                              "accept": req.headers.get("accept"), "auth": req.headers.get("authorization")})
        parts = path.strip("/").split("/")
        if len(parts) >= 2 and parts[0] == "repositories":
            repo = parts[1]
            if len(parts) == 3 and parts[2] == "contexts":
                return httpx.Response(200, json={"head": {"vars": ["contextID"]}, "results": {"bindings": [
                    {"contextID": {"type": "uri", "value": "http://g/1"}}]}})
            return self.responder(repo, form.get("query", [""])[0], req.headers.get("accept"))
        return httpx.Response(404)

    def transport(self):
        return httpx.MockTransport(self.handle)


def _binding(cell: str) -> dict | None:
    if cell == "":
        return None
    t = from_n3(cell)
    if isinstance(t, URIRef):
        return {"type": "uri", "value": str(t)}
    if isinstance(t, BNode):
        return {"type": "bnode", "value": str(t)}
    if not isinstance(t, Literal):  # bare words: what GraphDB's TSV does for plain strings
        return {"type": "literal", "value": cell}
    b = {"type": "literal", "value": str(t)}
    if t.language:
        b["xml:lang"] = t.language
    elif t.datatype:
        b["datatype"] = str(t.datatype)
    return b


def tsv(variables, rows):
    """A SELECT response (SPARQL 1.1 JSON results, as GraphDB sends it) from N-Triples style cells."""
    bindings = []
    for r in rows:
        bindings.append({v: b for v, c in zip(variables, r) if (b := _binding(c)) is not None})
    body = json.dumps({"head": {"vars": list(variables)}, "results": {"bindings": bindings}}, indent=2)
    return httpx.Response(200, text=body, headers={"content-type": "application/sparql-results+json"})


def ask(value: bool):
    return httpx.Response(200, content=json.dumps({"head": {}, "boolean": value}),
                          headers={"content-type": "application/sparql-results+json"})
