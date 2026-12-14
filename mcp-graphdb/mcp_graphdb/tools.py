"""Tool logic (independent of the MCP transport so it can be unit-tested)."""
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from .config import Settings
from .config_client import ConfigClient, KgConfig
from . import exports
from .errors import InvalidArgument, KGNoLongerAvailable, KGToolError
from .filestore import FileNotStored, FileStoreClient
from .graphdb import GraphDBClient
from .sparql import classify

audit_log = logging.getLogger("mcp_graphdb.audit")

REPO_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,199}$")
IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\s<>\"{}|^`\\]{1,2000}$")
LANG = re.compile(r"^[A-Za-z]{1,8}(-[A-Za-z0-9]{1,8})*$")
LABEL_PREDICATES = [
    "http://www.w3.org/2000/01/rdf-schema#label",
    "http://www.w3.org/2004/02/skos/core#prefLabel",
    "http://www.w3.org/2004/02/skos/core#altLabel",
    "https://schema.org/name",
    "http://schema.org/name",
    "http://xmlns.com/foaf/0.1/name",
    "http://purl.org/dc/terms/title",
    "http://purl.org/dc/elements/1.1/title",
]
LUCENE = "http://www.ontotext.com/connectors/lucene#"
LUCENE_INSTANCE = "http://www.ontotext.com/connectors/lucene/instance#"


def sparql_string(text: str) -> str:
    """A safely escaped SPARQL string literal."""
    out = (text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
           .replace("\t", "\\t"))
    return f'"{out}"'


def lucene_escape(text: str) -> str:
    return re.sub(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)', r"\\\1", text)


def check_iri(value: str, what: str = "IRI") -> str:
    value = (value or "").strip()
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1]
    if not IRI.match(value):
        raise InvalidArgument(f"'{value[:200]}' is not a valid absolute {what}.")
    return value


class KGTools:
    def __init__(self, settings: Settings, config: ConfigClient, graphdb: GraphDBClient,
                 files: FileStoreClient | None = None):
        self.settings = settings
        self.config = config
        self.db = graphdb
        self.files = files
        self._lucene_cache: dict[str, tuple[float, str | None]] = {}

    # ----- helpers -----

    async def _cfg(self) -> KgConfig:
        cfg = await self.config.get()
        if not cfg.usable:
            raise KGNoLongerAvailable(
                "The knowledge graph is not available right now (it is not configured or has been disabled "
                "by an administrator)."
            )
        return cfg

    async def _repo(self, repository: str) -> KgConfig:
        cfg = await self._cfg()
        if not isinstance(repository, str) or not REPO_ID.match(repository or "") or repository not in cfg.repositories:
            names = ", ".join(sorted(cfg.repositories)) or "(none)"
            raise InvalidArgument(
                f"Unknown or unavailable repository '{str(repository)[:100]}'. Available repositories: {names}. "
                "Call list_repositories to see their descriptions."
            )
        return cfg

    async def _audited(self, user: str, repository: str | None, operation: str, query: "str | list | None",
                       fn: Callable[[], Awaitable[tuple[object, int]]]):
        """Run fn and write one audit line. `query` may be a one-item list that fn fills in."""
        start = time.monotonic()
        outcome, count = "ok", 0
        try:
            result, count = await fn()
            return result
        except KGToolError as exc:
            outcome = type(exc).__name__
            raise
        except Exception:
            outcome = "internal_error"
            raise
        finally:
            audit_log.info(json.dumps({
                "ts": datetime.now(UTC).isoformat(), "event": "kg_operation", "user": user or "unknown",
                "repository": repository, "operation": operation,
                "query": query[0] if isinstance(query, list) else query,
                "duration_ms": round((time.monotonic() - start) * 1000, 1), "count": count, "outcome": outcome,
            }))

    async def _select(self, cfg, repo, query, cap):
        info = classify(query)
        q = query + f"\nLIMIT {cap + 1}" if info.can_append_limit else query
        return await self.db.select(cfg, repo, q, cap)

    # ----- tools -----

    async def list_repositories(self, user: str) -> dict:
        async def run():
            cfg = await self._cfg()
            repos = [{"repository": r.id, "name": r.display_name, "description": r.description}
                     for r in sorted(cfg.repositories.values(), key=lambda r: r.id)]
            return {"repositories": repos}, len(repos)
        return await self._audited(user, None, "list_repositories", None, run)

    async def sparql_query(self, user: str, repository: str, query: str, limit: int | None = None) -> dict:
        async def run():
            info = classify(query)  # reject before touching the network
            cfg = await self._repo(repository)
            if info.form == "ask":
                value = await self.db.ask(cfg, repository, query)
                return {"repository": repository, "type": "ask", "boolean": value}, 1
            if info.form == "select":
                cap = min(limit or self.settings.row_limit, self.settings.row_limit)
                q = query + f"\nLIMIT {cap + 1}" if info.can_append_limit else query
                res = await self.db.select(cfg, repository, q, cap)
                return ({"repository": repository, "type": "select", "variables": res.variables, "rows": res.rows,
                         "row_count": len(res.rows), "truncated": res.truncated, "row_limit": cap}, len(res.rows))
            cap = min(limit or self.settings.triple_limit, self.settings.triple_limit)
            q = query + f"\nLIMIT {cap + 1}" if info.can_append_limit else query
            res = await self.db.graph(cfg, repository, q, cap)
            return ({"repository": repository, "type": info.form, "triples": res.triples,
                     "triple_count": len(res.triples), "truncated": res.truncated, "triple_limit": cap},
                    len(res.triples))
        return await self._audited(user, repository, "sparql_query", query, run)

    async def export_query(self, user: str, conversation: str | None, repository: str, query: str, format: str,
                           filename: str | None = None) -> dict:
        """Run a read-only query and store the whole result as a downloadable file."""
        async def run():
            info = classify(query)  # the same read-only checks as sparql_query, before any network call
            fmt = exports.check_format(info.form, format)
            cfg = await self._repo(repository)
            s = self.settings
            if info.form == "select":
                cap = s.export_row_limit
                q = query + f"\nLIMIT {cap + 1}" if info.can_append_limit else query
                res = await self.db.select(cfg, repository, q, cap, s.export_max_bytes)
                data = exports.select_file(res.variables, res.rows, fmt)
                count, truncated, unit = len(res.rows), res.truncated, "rows"
            else:
                cap = s.export_triple_limit
                q = query + f"\nLIMIT {cap + 1}" if info.can_append_limit else query
                g, truncated = await self.db.rdf_graph(cfg, repository, q, cap, s.export_max_bytes)
                data = exports.graph_file(g, fmt)
                count, unit = len(g), "triples"
            stored = await self._store(user, conversation, exports.filename_for(filename, fmt, repository), data)
            out = {**stored, "repository": repository, "format": fmt, unit: count, "truncated": truncated}
            if truncated:
                out["note"] = (f"The export stopped at the limit ({cap} {unit} or "
                               f"{s.export_max_bytes // 1048576} MB); the file is incomplete.")
            return out, count
        return await self._audited(user, repository, "export_query", query, run)

    async def create_file(self, user: str, conversation: str | None, filename: str, content: str) -> dict:
        """Store text written by the agent (a report, a small table...) as a downloadable file."""
        async def run():
            name = (filename or "").strip()
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext == "xlsx":
                data = exports.csv_to_xlsx(content or "")
            elif ext in exports.TEXT_EXTENSIONS:
                data = (content or "").encode("utf-8")
            else:
                raise InvalidArgument(
                    "Unsupported file type. Use one of: "
                    + ", ".join(f".{e}" for e in (*exports.TEXT_EXTENSIONS, "xlsx"))
                    + " (an .xlsx file is built from CSV content)."
                )
            stored = await self._store(user, conversation, name, data)
            return stored, 1
        return await self._audited(user, None, "create_file", None, run)

    async def _store(self, user: str, conversation: str | None, filename: str, data: bytes) -> dict:
        if self.files is None:
            raise FileNotStored("File creation is not available on this server.")
        if len(data) > self.settings.export_max_bytes:
            raise FileNotStored(
                f"File not created: it would be larger than {self.settings.export_max_bytes // 1048576} MB. "
                "Narrow the query or split the export into several files."
            )
        r = await self.files.store(user, conversation, filename, data)
        return {"url": r["url"], "filename": r["filename"], "size_bytes": r["size_bytes"],
                "expires_at": r["expires_at"]}

    async def list_named_graphs(self, user: str, repository: str) -> dict:
        async def run():
            cfg = await self._repo(repository)
            graphs, truncated = await self.db.contexts(cfg, repository)
            return {"repository": repository, "named_graphs": graphs, "truncated": truncated}, len(graphs)
        return await self._audited(user, repository, "list_named_graphs", None, run)

    async def schema_summary(self, user: str, repository: str, graph: str | None = None) -> dict:
        g = check_iri(graph, "graph IRI") if graph else None
        wrap = (lambda p: f"GRAPH <{g}> {{ {p} }}") if g else (lambda p: p)
        classes_q = (f"SELECT ?class (COUNT(?s) AS ?instances) WHERE {{ {wrap('?s a ?class .')} }} "
                     "GROUP BY ?class ORDER BY DESC(?instances)")
        props_q = (f"SELECT ?property (COUNT(*) AS ?uses) WHERE {{ {wrap('?s ?property ?o .')} }} "
                   "GROUP BY ?property ORDER BY DESC(?uses)")

        async def run():
            cfg = await self._repo(repository)
            classes = await self._select(cfg, repository, classes_q, 200)
            props = await self._select(cfg, repository, props_q, 300)
            return ({"repository": repository, "graph": g,
                     "classes": [{"class": r["class"]["value"], "instances": int(r["instances"]["value"])}
                                 for r in classes.rows if r.get("class")],
                     "properties": [{"property": r["property"]["value"], "uses": int(r["uses"]["value"])}
                                    for r in props.rows if r.get("property")],
                     "truncated": classes.truncated or props.truncated},
                    len(classes.rows) + len(props.rows))
        return await self._audited(user, repository, "schema_summary", classes_q + "\n" + props_q, run)

    async def describe_resource(self, user: str, repository: str, iri: str, graph: str | None = None) -> dict:
        i = check_iri(iri)
        g = check_iri(graph, "graph IRI") if graph else None
        wrap = (lambda p: f"GRAPH <{g}> {{ {p} }}") if g else (lambda p: p)
        out_q = f"SELECT ?predicate ?object WHERE {{ {wrap(f'<{i}> ?predicate ?object .')} }}"
        in_q = f"SELECT ?subject ?predicate WHERE {{ {wrap(f'?subject ?predicate <{i}> .')} }}"

        async def run():
            cfg = await self._repo(repository)
            outgoing = await self._select(cfg, repository, out_q, 200)
            incoming = await self._select(cfg, repository, in_q, 100)
            return ({"repository": repository, "iri": i, "outgoing": outgoing.rows, "incoming": incoming.rows,
                     "truncated": outgoing.truncated or incoming.truncated},
                    len(outgoing.rows) + len(incoming.rows))
        return await self._audited(user, repository, "describe_resource", out_q + "\n" + in_q, run)

    async def _lucene_connector(self, cfg, repository) -> str | None:
        now = time.monotonic()
        hit = self._lucene_cache.get(repository)
        if hit and now - hit[0] < 300:
            return hit[1]
        q = f"SELECT ?cntUri ?cntStr WHERE {{ ?cntUri <{LUCENE}listConnectors> ?cntStr . }}"
        try:
            res = await self.db.select(cfg, repository, q, 10)
            name = None
            for r in res.rows:
                uri = (r.get("cntUri") or {}).get("value", "")
                if uri.startswith(LUCENE_INSTANCE):
                    name = uri[len(LUCENE_INSTANCE):]
                    break
        except KGToolError:
            name = None
        self._lucene_cache[repository] = (now, name)
        return name

    async def search_labels(self, user: str, repository: str, text: str, lang: str | None = None,
                            limit: int | None = 20) -> dict:
        text = (text or "").strip()
        if not text or len(text) > 200:
            raise InvalidArgument("Search text must be 1-200 characters.")
        if lang and not LANG.match(lang):
            raise InvalidArgument(f"'{lang[:20]}' is not a valid language tag.")
        n = max(1, min(int(limit or 20), 100))
        preds = " ".join(f"<{p}>" for p in LABEL_PREDICATES)
        lang_filter = f" && langMatches(lang(?label), {sparql_string(lang)})" if lang else ""
        fallback_q = (
            f"SELECT DISTINCT ?resource ?label WHERE {{ VALUES ?p {{ {preds} }} ?resource ?p ?label . "
            f"FILTER(isLiteral(?label) && CONTAINS(LCASE(STR(?label)), LCASE({sparql_string(text)})){lang_filter}) }}"
        )

        executed: list = [None]

        async def run():
            cfg = await self._repo(repository)
            connector = await self._lucene_connector(cfg, repository)
            method = "contains"
            if connector:
                method = "lucene"
                q = (f"SELECT ?resource ?score ?label WHERE {{ ?search a <{LUCENE_INSTANCE}{connector}> ; "
                     f"<{LUCENE}query> {sparql_string(lucene_escape(text))} ; <{LUCENE}limit> \"{n}\" ; "
                     f"<{LUCENE}entities> ?resource . ?resource <{LUCENE}score> ?score . "
                     f"OPTIONAL {{ VALUES ?p {{ {preds} }} ?resource ?p ?label . }} }} ORDER BY DESC(?score)")
            else:
                q = fallback_q
            executed[0] = q
            res = await self._select(cfg, repository, q, n)
            return ({"repository": repository, "method": method,
                     "matches": [{"resource": r.get("resource"), "label": r.get("label")} for r in res.rows],
                     "truncated": res.truncated}, len(res.rows))
        return await self._audited(user, repository, "search_labels", executed, run)
