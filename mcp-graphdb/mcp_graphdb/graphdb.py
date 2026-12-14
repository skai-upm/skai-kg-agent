"""Read-only GraphDB (RDF4J protocol) client with streaming result caps.

Only two kinds of request are ever made: SPARQL queries to /repositories/{id} and the context list
from /repositories/{id}/contexts. Every request passes an allowlist hook before it is sent
(`guard_request`), so no code path can reach /statements, the REST API or an `update` parameter,
even when the GraphDB account itself is allowed to write.
"""
import json
import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote

import httpx
from rdflib import Graph

from .config_client import KgConfig
from .errors import KGNoLongerAvailable, KGUnavailable, QueryRejected, QueryTimeout, WriteRefused
from .sparql import classify
from .terms import binding_json, term_json

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
QUERY_FORM_KEYS = frozenset({"query", "timeout", "infer"})
FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"

log = logging.getLogger(__name__)


def _refuse(method: str, where: str, why: str) -> WriteRefused:
    # No hostname or credentials in the message: only the method and the path below the base URL.
    log.warning("outbound_request_refused method=%s path=%s reason=%s", method, where, why)
    return WriteRefused(f"the knowledge graph is read-only; the request was blocked ({why}).")


def guard_request(base_url: str, request: httpx.Request) -> None:
    """Allow only the two read requests; raise WriteRefused for anything else, before it is sent."""
    base = httpx.URL(base_url.rstrip("/") + "/")
    url = request.url
    method = request.method.upper()
    raw_path = url.raw_path.split(b"?", 1)[0].decode("ascii", "replace")
    base_path = base.raw_path.split(b"?", 1)[0].decode("ascii", "replace")
    where = raw_path[len(base_path) - 1:] if raw_path.startswith(base_path) else raw_path
    if (url.scheme, url.host, url.port) != (base.scheme, base.host, base.port) or not raw_path.startswith(base_path):
        raise _refuse(method, where, "not the configured endpoint")
    if url.query:
        raise _refuse(method, where, "query string not allowed")
    parts = raw_path[len(base_path):].split("/")
    if len(parts) < 2 or parts[0] != "repositories" or not parts[1]:
        raise _refuse(method, where, "path not allowed")
    rest = parts[2:]
    if method == "GET" and rest == ["contexts"]:
        return
    if method == "POST" and rest == []:
        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype != FORM_CONTENT_TYPE:
            raise _refuse(method, where, "unexpected request body")
        form = parse_qs(request.content.decode("utf-8", "replace"), keep_blank_values=True)
        if not set(form) <= QUERY_FORM_KEYS or "query" not in form or any(len(v) != 1 for v in form.values()):
            raise _refuse(method, where, "only a read query may be sent")
        try:
            classify(form["query"][0])  # the same read-only check, again, on exactly what is sent
        except WriteRefused:
            log.warning("outbound_request_refused method=%s path=%s reason=update in query", method, where)
            raise
        except QueryRejected as exc:
            raise _refuse(method, where, "the query is not a plain read query") from exc
        return
    raise _refuse(method, where, "method or path not allowed")


_DECODER = json.JSONDecoder()
_VARS = re.compile(r'"vars"\s*:\s*')
SELECT_ACCEPT = "application/sparql-results+json"


class BindingsReader:
    """Incremental reader of SPARQL 1.1 JSON results: yields each binding as soon as it is complete.

    JSON, not TSV: GraphDB writes simple string literals in TSV without quotes (`hola`), which is
    ambiguous (the string "42" and the number 42 look the same) and which rdflib cannot parse.
    Streaming keeps the row and byte caps without reading the whole response.
    """

    def __init__(self) -> None:
        self.variables: list[str] = []
        self.done = False
        self._buf = ""
        self._in_rows = False

    def feed(self, text: str) -> list[dict]:
        self._buf += text
        out: list[dict] = []
        if not self._in_rows:
            i = self._buf.find('"bindings"')
            j = self._buf.find("[", i) if i >= 0 else -1
            if j < 0:
                return out
            m = _VARS.search(self._buf, 0, i)
            if m:
                self.variables = [str(v) for v in _DECODER.raw_decode(self._buf, m.end())[0]]
            self._buf, self._in_rows = self._buf[j + 1:], True
        pos, buf = 0, self._buf
        while not self.done:
            while pos < len(buf) and buf[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(buf):
                break
            if buf[pos] == "]":
                self.done = True
                break
            try:
                obj, pos = _DECODER.raw_decode(buf, pos)
            except json.JSONDecodeError:
                break  # incomplete: wait for the next chunk
            out.append(obj)
        self._buf = buf[pos:]
        return out


@dataclass
class SelectResult:
    variables: list[str]
    rows: list[dict]
    truncated: bool


@dataclass
class GraphResult:
    triples: list[dict]
    truncated: bool


class GraphDBClient:
    def __init__(self, timeout_seconds: float = 30.0, transport: httpx.AsyncBaseTransport | None = None):
        self.timeout = timeout_seconds
        self._transport = transport

    def _client(self, cfg: KgConfig) -> httpx.AsyncClient:
        auth = httpx.BasicAuth(cfg.username, cfg.password or "") if cfg.username else None

        async def guard(request: httpx.Request) -> None:
            guard_request(cfg.base_url, request)

        return httpx.AsyncClient(transport=self._transport, auth=auth, follow_redirects=False,
                                 timeout=httpx.Timeout(self.timeout, connect=10.0),
                                 event_hooks={"request": [guard]})

    @staticmethod
    def _repo_url(cfg: KgConfig, repo: str) -> str:
        return f"{cfg.base_url.rstrip('/')}/repositories/{quote(repo, safe='')}"

    def _form(self, query: str) -> dict:
        # `timeout` (seconds) makes GraphDB abort the evaluation server-side too.
        return {"query": query, "timeout": str(max(1, int(self.timeout))), "infer": "true"}

    async def _check(self, r: httpx.Response) -> None:
        if r.status_code < 400:
            return
        body = (await r.aread()).decode(errors="replace")[:500]
        if r.status_code == 404:
            raise KGNoLongerAvailable("This repository no longer exists on the knowledge graph endpoint.")
        if r.status_code == 400:
            raise QueryRejected(f"GraphDB rejected the query: {body.strip()}")
        if "timeout" in body.lower() or "took too long" in body.lower():
            raise QueryTimeout(self.timeout)
        if r.status_code in (401, 403):
            raise KGUnavailable("access to the knowledge graph was denied")
        raise KGUnavailable()

    async def _stream_lines(self, cfg: KgConfig, repo: str, query: str, accept: str, max_lines: int,
                            max_bytes: int = MAX_RESPONSE_BYTES):
        """POST the query and read at most max_lines lines (plus the size cap). Returns (lines, truncated)."""
        lines: list[str] = []
        truncated = False
        size = 0
        try:
            async with self._client(cfg) as c:
                async with c.stream("POST", self._repo_url(cfg, repo), data=self._form(query),
                                    headers={"Accept": accept}) as r:
                    await self._check(r)
                    async for line in r.aiter_lines():
                        size += len(line) + 1
                        if len(lines) >= max_lines or size > max_bytes:
                            truncated = True
                            break
                        lines.append(line)
        except httpx.TimeoutException as exc:
            raise QueryTimeout(self.timeout) from exc
        except httpx.HTTPError as exc:
            raise KGUnavailable() from exc
        return lines, truncated

    async def select(self, cfg: KgConfig, repo: str, query: str, max_rows: int,
                     max_bytes: int = MAX_RESPONSE_BYTES) -> SelectResult:
        reader = BindingsReader()
        rows: list[dict] = []
        truncated = False
        size = 0
        try:
            async with self._client(cfg) as c:
                async with c.stream("POST", self._repo_url(cfg, repo), data=self._form(query),
                                    headers={"Accept": SELECT_ACCEPT}) as r:
                    await self._check(r)
                    async for chunk in r.aiter_text():
                        size += len(chunk)
                        for b in reader.feed(chunk):
                            if len(rows) >= max_rows:
                                truncated = True
                                break
                            rows.append(b)
                        if truncated or reader.done:
                            break
                        if size > max_bytes:
                            truncated = True
                            break
        except httpx.TimeoutException as exc:
            raise QueryTimeout(self.timeout) from exc
        except httpx.HTTPError as exc:
            raise KGUnavailable() from exc
        if not truncated and not reader.done and (rows or reader.variables or size):
            raise KGUnavailable("the knowledge graph returned an incomplete result")
        variables = reader.variables
        return SelectResult(variables, [{v: binding_json(b.get(v)) for v in variables if b.get(v)} for b in rows],
                            truncated)

    async def ask(self, cfg: KgConfig, repo: str, query: str) -> bool:
        try:
            async with self._client(cfg) as c:
                r = await c.post(self._repo_url(cfg, repo), data=self._form(query),
                                 headers={"Accept": "application/sparql-results+json"})
                await self._check(r)
                return bool(r.json().get("boolean"))
        except httpx.TimeoutException as exc:
            raise QueryTimeout(self.timeout) from exc
        except httpx.HTTPError as exc:
            raise KGUnavailable() from exc

    async def rdf_graph(self, cfg: KgConfig, repo: str, query: str, max_triples: int,
                        max_bytes: int = MAX_RESPONSE_BYTES) -> tuple[Graph, bool]:
        lines, truncated = await self._stream_lines(cfg, repo, query, "application/n-triples", max_triples + 1,
                                                    max_bytes)
        data = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
        if len(data) > max_triples:
            data, truncated = data[:max_triples], True
        g = Graph()
        g.parse(data="\n".join(data) + "\n", format="nt")
        return g, truncated

    async def graph(self, cfg: KgConfig, repo: str, query: str, max_triples: int) -> GraphResult:
        g, truncated = await self.rdf_graph(cfg, repo, query, max_triples)
        triples = [{"s": term_json(s), "p": term_json(p), "o": term_json(o)} for s, p, o in g]
        return GraphResult(triples, truncated)

    async def contexts(self, cfg: KgConfig, repo: str, max_items: int = 1000) -> tuple[list[str], bool]:
        try:
            async with self._client(cfg) as c:
                r = await c.get(self._repo_url(cfg, repo) + "/contexts",
                                headers={"Accept": "application/sparql-results+json"})
                await self._check(r)
                ids = [b["contextID"]["value"] for b in r.json()["results"]["bindings"] if "contextID" in b]
        except httpx.TimeoutException as exc:
            raise QueryTimeout(self.timeout) from exc
        except httpx.HTTPError as exc:
            raise KGUnavailable() from exc
        return ids[:max_items], len(ids) > max_items
