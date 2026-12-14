# Design

## Context

The agent's only tools come from the `mcp-graphdb` server. That server reads the admin configuration from the backend over `GET /internal/kg-config`, authenticated with the shared `MCP_TOKEN`, and holds the read-only barrier for GraphDB. The backend owns the database, the per-user data directory and the only public HTTP port. It already passes `X-Platform-User` to the MCP server for each run.

## Decisions

### D1. The tools live in the MCP server; the backend stores the files
- `export_query` has to query GraphDB, so it belongs where the read-only barrier is. It reuses `sparql.classify` and the guarded HTTP client, with larger caps.
- `create_file` sits next to it, so the agent keeps a single tool server and there is a single upload path.
- Both tools send the finished bytes to the backend at `POST /internal/files`, authenticated with the same bearer token as `/internal/kg-config`. The request carries the user and conversation ids taken from the run's MCP headers.
- The backend is the only component that writes to the file store, enforces limits and serves downloads.

Rejected alternatives:
- An in-process SDK tool in the backend could not run exports without bypassing the MCP barrier.
- A shared volume would split ownership of quotas and cleanup.

### D2. Export limits
The MCP settings `export_row_limit` (100,000), `export_triple_limit` (500,000) and `export_max_bytes` (25 MB) apply. The streaming reader takes the byte cap as a parameter; it was a module constant before. A truncated export is still stored, and the tool result says it is truncated.

### D3. Storage and tokens
- **Table `generated_files`:** `id`, `token_hash` (sha256, unique), `user_id` (cascade), `conversation_id` (cascade, nullable), `filename`, `media_type`, `size_bytes`, `created_at`, `expires_at`.
- **Bytes** are stored at `{DATA_DIR}/files/{id}`.
- **Token:** `secrets.token_urlsafe(32)` (256 bits). Only its hash is stored, so a database leak gives no working links.
- **URL:** `{PUBLIC_BASE_URL}/files/{token}/{filename}`. The filename is part of the URL only for readability; lookup uses the token alone.

### D4. Serving
`GET /files/{token}/{filename}` is registered before the SPA catch-all. Expiry is checked on every request (`expires_at > now`), so cleanup timing never extends a link's life. The response carries:
- `Content-Disposition: attachment` with an RFC 5987 filename;
- a media type taken from a fixed extension map (never `text/html`);
- `nosniff`;
- `Content-Security-Policy: default-src 'none'; sandbox`;
- `Referrer-Policy: no-referrer`;
- `X-Robots-Tag: noindex`;
- `Cache-Control: private, no-store`.

### D5. Cleanup
An asyncio task in the app lifespan runs every 15 minutes (configurable) and once at startup. It:
1. deletes rows that have expired;
2. removes their bytes;
3. removes any file in the store that has no row. This covers rows removed by cascade when a conversation or user is deleted.

### D6. Filenames and types
- The name is reduced to its base name, then to `[A-Za-z0-9._-]` (other characters become `_`), and limited to 100 characters.
- The extension must be in the allowed map.
- `export_query` derives the extension from the format.

### D7. Limits
The backend settings `file_max_bytes` (25 MB), `file_max_per_user` (100 live files), `file_max_total_bytes_per_user` (500 MB) and `file_retention_hours` (48) apply. A refusal returns `413` or `429` with a message, and the MCP server turns it into a tool error.

### D8. Prompt
`PROMPT_VERSION` becomes `kg-agent/3`. The scope paragraph now says:
- files are created only with the two file tools;
- `export_query` is preferred for data;
- the agent always gives the returned URL as a Markdown link with the 48-hour expiry;
- the agent never invents links.

The write prohibition is unchanged.

## Risks

- **Public links.** Anyone with a link can download the file until it expires. That is what the owner asked for: it is a personal platform, links are unguessable and short-lived. The guide states the risk.
- **Disk use.** Disk use is bounded by the per-user limits and the 48-hour retention.
