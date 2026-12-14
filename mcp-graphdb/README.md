# mcp-graphdb

A **read-only** [MCP](https://modelcontextprotocol.io) server that gives an agent access to the
repositories of one Ontotext GraphDB endpoint. The platform's knowledge-graph agent uses it, and you can
connect other MCP clients, such as Claude Code, to it for debugging.

## Tools

| Tool | Arguments | What it does |
|---|---|---|
| `list_repositories` | none | Available repositories, with the name and description the admin wrote for each. |
| `sparql_query` | `repository`, `query`, `limit?` | Runs a SPARQL 1.1 **SELECT / ASK / CONSTRUCT / DESCRIBE** query. |
| `list_named_graphs` | `repository` | Named graphs in the repository. |
| `schema_summary` | `repository`, `graph?` | Classes with instance counts, and properties with usage counts. |
| `describe_resource` | `repository`, `iri`, `graph?` | Outgoing `(predicate, object)` and incoming `(subject, predicate)` statements for a resource. |
| `search_labels` | `repository`, `text`, `lang?`, `limit?` | Resources whose label or name contains the text. Uses the GraphDB Lucene connector when the repository has one, otherwise a bounded `CONTAINS` filter. |
| `export_query` | `repository`, `query`, `format`, `filename?` | Runs a read-only query (same checks as `sparql_query`) and saves the **whole** result as a file, up to `EXPORT_ROW_LIMIT` rows / `EXPORT_TRIPLE_LIMIT` triples / `EXPORT_MAX_BYTES`. SELECT → `csv`, `tsv`, `json` or `xlsx` (numeric literals become numbers; text is never a formula). CONSTRUCT/DESCRIBE → `ttl`, `nt`, `jsonld` or `rdf`. Returns only the file's `url`, name, size, count and `truncated`, not the data. |
| `create_file` | `filename`, `content` | Saves text the agent wrote (`.md`, `.txt`, `.csv`, `.tsv`, `.json`, `.ttl`, `.nt`, `.jsonld`, `.rdf`, `.rq`/`.sparql`), or CSV content as `.xlsx`. Returns the file's `url`. |

The two file tools never touch the knowledge graph. They post the finished bytes to the backend
(`POST /internal/files`, bearer `MCP_TOKEN`, with the caller's `X-Platform-User` and
`X-Platform-Conversation`). The backend stores the file, enforces the size and per-user limits, and
returns a public download link that expires after 48 hours. Backend refusals become tool errors
(`File not created: ...`). The upload uses its own HTTP client, separate from the guarded GraphDB client.

Every tool except `list_repositories` and `create_file` requires a `repository`, which must be one of the
**available** repositories. No tool accepts an endpoint or URL.

### Guarantees

- **Read-only, whatever the GraphDB account may do.** The server alone keeps the graph unchanged:
  1. **Query check.** Every query is parsed before it is sent. SPARQL Update (`INSERT`, `DELETE`,
     `LOAD`, `CLEAR`, `CREATE`, `DROP`, `COPY`, `MOVE`, `ADD`) is refused with a tool error that starts
     with `Write refused:`. The backend stops the answer when it sees that marker and records the
     attempt.
  2. **Outbound request allowlist.** An httpx request hook (`guard_request`) runs before every request
     to GraphDB. It allows only two requests:
     - `POST /repositories/{id}` with a form body of `query`, `timeout` and `infer`, whose query it
       parses again;
     - `GET /repositories/{id}/contexts`.

     Anything else is refused inside the process and logged as `outbound_request_refused`: `/statements`,
     the REST API, an `update` parameter, a query string or another host. Redirects are not followed.
  3. **Account.** A read-only GraphDB account is recommended and adds GraphDB's own check. An admin may
     explicitly accept a write-capable account, for example with GraphDB security disabled. Layers 1
     and 2 then are the barrier.

  `tests/test_allowlist.py` covers the allowlist. `tests/integration/test_write_barrier_live.py`
  (`GRAPHDB_URL=...`) shows against a real GraphDB, with the dev `writer` account, that writes are
  refused and the repository size does not change.
- **No federation.** Queries containing `SERVICE`, including nested ones and `SERVICE SILENT`, are
  refused. Without this rule, a query could reach an excluded repository through GraphDB's internal
  `repository:` federation, or an external endpoint.
- **Bounded.**
  - SELECT results are capped at `ROW_LIMIT` rows (default 500), and CONSTRUCT/DESCRIBE results at
    `TRIPLE_LIMIT` triples (default 2,000). Each response says whether it was `truncated`.
  - Each request has a timeout of `QUERY_TIMEOUT_SECONDS` (default 30), enforced both by the client and
    by GraphDB's `timeout` parameter.
- **Typed results.** SELECT bindings carry their term type: `iri`, `bnode`, or `literal` with a `lang`
  or `datatype`.
- **Audited.** Every operation writes one JSON line to stdout (the `mcp_graphdb.audit` logger)
  containing the timestamp, the platform user (from `X-Platform-User`), the repository, the operation,
  the query text, the duration, the row or triple count and the outcome. No credentials are logged.

## Configuration

The server holds no GraphDB settings of its own. It fetches the endpoint URL, the credentials
and the available repositories from the platform backend (`GET /internal/kg-config`) and caches them
for `CONFIG_CACHE_TTL_SECONDS` (default 30 s). Admin changes therefore apply within a minute, without a
restart. If the backend marks the endpoint as unsafe (the account can write and an admin has not accepted
that), the server receives no repositories and refuses every call.

| Variable | Default | |
|---|---|---|
| `MCP_TOKEN` | **required** (≥ 32 chars) | Shared bearer token; the backend uses the same value. |
| `BACKEND_INTERNAL_URL` | `http://backend:8000` | Where to fetch the configuration. |
| `ROW_LIMIT` / `TRIPLE_LIMIT` | `500` / `2000` | Result caps. |
| `QUERY_TIMEOUT_SECONDS` | `30` | Per-request timeout. |
| `EXPORT_ROW_LIMIT` / `EXPORT_TRIPLE_LIMIT` | `100000` / `500000` | `export_query` caps. |
| `EXPORT_MAX_BYTES` | `26214400` (25 MB) | Largest file `export_query` or `create_file` will send; keep it ≤ the backend's `FILE_MAX_BYTES`. |
| `CONFIG_CACHE_TTL_SECONDS` | `30` | Configuration cache lifetime. |
| `HOST` / `PORT` | `0.0.0.0` / `8080` | Listen address. |

## Transport and authentication

The server uses streamable HTTP at `/mcp` (stateless, JSON responses). Every request except
`GET /healthz` needs `Authorization: Bearer $MCP_TOKEN`. Requests are attributed to a platform user
through the `X-Platform-User` header, which the platform sets on each agent run. Only clients holding
the token can connect, and the token is shared with the backend only.

In `docker-compose.yml`, the service is not published on the host. It sits on the internal network
(reachable by the backend) and on the egress network (to reach GraphDB).

## Connecting from Claude Code (debugging)

To inspect the tools yourself, publish the port temporarily: add `ports: ["127.0.0.1:8080:8080"]` to
the `mcp-graphdb` service, then run `docker compose up -d mcp-graphdb`. Then:

```bash
claude mcp add --transport http kg-debug http://127.0.0.1:8080/mcp \
  --header "Authorization: Bearer $MCP_TOKEN" \
  --header "X-Platform-User: debug-$(whoami)"
claude mcp list                  # kg-debug should be listed as connected
claude mcp remove kg-debug       # when you are done
```

Remove the published port again afterwards.

## Development

```bash
pip install -e ".[dev]"
pytest
MCP_TOKEN=... BACKEND_INTERNAL_URL=http://localhost:8000 mcp-graphdb
```
