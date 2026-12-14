"""Read-only knowledge-graph MCP server (streamable HTTP, bearer-token protected)."""
import hmac
import json
import logging
import sys
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field

from .config import Settings, get_settings
from .config_client import ConfigClient
from .errors import KGToolError
from .filestore import FileStoreClient
from .graphdb import GraphDBClient
from .tools import KGTools

USER_HEADER = "x-platform-user"
CONVERSATION_HEADER = "x-platform-conversation"
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
# Creates a download for the user; never changes the knowledge graph.
CREATES_FILE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False,
                               openWorldHint=False)

INSTRUCTIONS = (
    "Read-only access to the knowledge graphs (RDF repositories) of one GraphDB endpoint. "
    "Call list_repositories first to see which repositories exist and what they contain. Every other tool "
    "takes the repository to use. Use schema_summary to learn a repository's classes and properties before "
    "writing SPARQL. Updates and federated (SERVICE) queries are refused. export_query and create_file "
    "save downloadable files (temporary public links) and never change the knowledge graph."
)


def _headers(ctx: Context | None) -> dict:
    try:
        headers = ctx.headers if ctx is not None else None
    except ValueError:
        headers = None
    return headers or {}


def _user(ctx: Context | None) -> str:
    return _headers(ctx).get(USER_HEADER, "unknown")[:100]


def _conversation(ctx: Context | None) -> str | None:
    value = _headers(ctx).get(CONVERSATION_HEADER)
    return value[:36] if value else None


INTERNAL_ERROR = (
    "Internal error in the knowledge-graph tool server (a platform bug, not a problem with the query or "
    "the data; it has been logged). Retrying the same call will fail the same way. Tell the user to "
    "report it to the administrator, and continue with other queries if possible."
)
log = logging.getLogger(__name__)


async def _call(coro):
    try:
        return await coro
    except KGToolError as exc:
        raise ToolError(str(exc)) from exc
    except Exception as exc:  # never a bare "Error executing tool": the agent would guess at causes
        log.exception("unexpected tool error")
        raise ToolError(INTERNAL_ERROR) from exc


def build_server(tools: KGTools) -> MCPServer:
    mcp = MCPServer(name="knowledge-graph", instructions=INSTRUCTIONS, version="0.1.0")

    @mcp.tool(annotations=READ_ONLY)
    async def list_repositories(ctx: Context) -> dict:
        """List the available knowledge-graph repositories with their names and descriptions.

        Use the descriptions to decide which repositories are relevant to a question.
        """
        return await _call(tools.list_repositories(_user(ctx)))

    @mcp.tool(annotations=READ_ONLY)
    async def sparql_query(
        repository: Annotated[str, Field(description="Repository id from list_repositories")],
        query: Annotated[str, Field(description="A SPARQL 1.1 SELECT, ASK, CONSTRUCT or DESCRIBE query")],
        ctx: Context,
        limit: Annotated[int | None, Field(description="Optional lower cap on returned rows/triples", ge=1)] = None,
    ) -> dict:
        """Run a read-only SPARQL query against one repository.

        Results are capped (rows for SELECT, triples for CONSTRUCT/DESCRIBE); `truncated` says whether the cap
        was hit. Bindings carry their term type (iri, literal with lang/datatype, bnode).
        """
        return await _call(tools.sparql_query(_user(ctx), repository, query, limit))

    @mcp.tool(annotations=READ_ONLY)
    async def list_named_graphs(
        repository: Annotated[str, Field(description="Repository id from list_repositories")], ctx: Context
    ) -> dict:
        """List the named graphs in a repository."""
        return await _call(tools.list_named_graphs(_user(ctx), repository))

    @mcp.tool(annotations=READ_ONLY)
    async def schema_summary(
        repository: Annotated[str, Field(description="Repository id from list_repositories")],
        ctx: Context,
        graph: Annotated[str | None, Field(description="Optional named graph IRI")] = None,
    ) -> dict:
        """Summarise a repository's schema: classes with instance counts and properties with usage counts."""
        return await _call(tools.schema_summary(_user(ctx), repository, graph))

    @mcp.tool(annotations=READ_ONLY)
    async def describe_resource(
        repository: Annotated[str, Field(description="Repository id from list_repositories")],
        iri: Annotated[str, Field(description="Absolute IRI of the resource")],
        ctx: Context,
        graph: Annotated[str | None, Field(description="Optional named graph IRI")] = None,
    ) -> dict:
        """Show a resource's outgoing (predicate, object) and incoming (subject, predicate) statements."""
        return await _call(tools.describe_resource(_user(ctx), repository, iri, graph))

    @mcp.tool(annotations=READ_ONLY)
    async def search_labels(
        repository: Annotated[str, Field(description="Repository id from list_repositories")],
        text: Annotated[str, Field(description="Text to look for in labels/names (case-insensitive)")],
        ctx: Context,
        lang: Annotated[str | None, Field(description="Optional language tag, e.g. 'en' or 'es'")] = None,
        limit: Annotated[int | None, Field(description="Maximum matches (1-100, default 20)", ge=1, le=100)] = 20,
    ) -> dict:
        """Find resources whose label or name contains the given text."""
        return await _call(tools.search_labels(_user(ctx), repository, text, lang, limit))

    @mcp.tool(annotations=CREATES_FILE)
    async def export_query(
        repository: Annotated[str, Field(description="Repository id from list_repositories")],
        query: Annotated[str, Field(description="A read-only SPARQL SELECT, CONSTRUCT or DESCRIBE query")],
        format: Annotated[str, Field(description="SELECT: csv, tsv, json or xlsx. CONSTRUCT/DESCRIBE: ttl, nt, "
                                                 "jsonld or rdf (RDF/XML)")],
        ctx: Context,
        filename: Annotated[str | None, Field(description="Optional file name; the extension follows the format")] = None,
    ) -> dict:
        """Run a read-only query and save the complete result as a downloadable file.

        Much larger than sparql_query results (up to the export limit), and the data is not returned to
        you: only the file's `url`, name, size, row/triple count and whether it was truncated. The link is
        public and expires after 48 hours; give it to the user as is.
        """
        return await _call(tools.export_query(_user(ctx), _conversation(ctx), repository, query, format, filename))

    @mcp.tool(annotations=CREATES_FILE)
    async def create_file(
        filename: Annotated[str, Field(description="File name with extension: .md, .txt, .csv, .tsv, .json, .ttl, "
                                                   ".nt, .jsonld, .rdf, .rq/.sparql, or .xlsx (built from CSV)")],
        content: Annotated[str, Field(description="The file's text. For .xlsx, CSV text with a header row")],
        ctx: Context,
    ) -> dict:
        """Save text you wrote (a report, a summary, a small table) as a downloadable file.

        For data from the knowledge graph prefer export_query. Returns the file's public `url`, which
        expires after 48 hours; give it to the user as is.
        """
        return await _call(tools.create_file(_user(ctx), _conversation(ctx), filename, content))

    return mcp


class BearerAuth:
    """ASGI wrapper: every HTTP request except /healthz needs `Authorization: Bearer <MCP_TOKEN>`."""

    def __init__(self, app, token: str):
        self.app = app
        self._token = token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") != "/healthz":
            headers = dict(scope.get("headers") or [])
            sent = headers.get(b"authorization", b"")
            ok = sent.startswith(b"Bearer ") and hmac.compare_digest(sent[7:].strip(), self._token)
            if not ok:
                body = json.dumps({"error": "unauthorized"}).encode()
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": body})
                return
        if scope["type"] == "http" and scope.get("path") == "/healthz":
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"status":"ok"}'})
            return
        await self.app(scope, receive, send)


def create_asgi_app(settings: Settings, tools: KGTools | None = None):
    tools = tools or KGTools(
        settings,
        ConfigClient(settings.backend_internal_url, settings.mcp_token.get_secret_value(),
                     settings.config_cache_ttl_seconds),
        GraphDBClient(settings.query_timeout_seconds),
        FileStoreClient(settings.backend_internal_url, settings.mcp_token.get_secret_value()),
    )
    mcp = build_server(tools)
    # Reached only on the internal network and only with the bearer token, so host-header
    # (DNS-rebinding) checks are replaced by token auth.
    app = mcp.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        host=settings.host,
    )
    return BearerAuth(app, settings.mcp_token.get_secret_value())


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s")
    settings = get_settings()
    uvicorn.run(create_asgi_app(settings), host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
