# Tasks

## 1. Backend file store

- [x] 1.1 Add the `GeneratedFile` model, migration 0004→0005 and the settings `PUBLIC_BASE_URL`, `FILE_RETENTION_HOURS`, `FILE_MAX_BYTES`, `FILE_MAX_PER_USER`, `FILE_MAX_TOTAL_BYTES_PER_USER` and `FILE_CLEANUP_INTERVAL_SECONDS`.
- [x] 1.2 Add the service that stores files (filename sanitising, type map, limits, token and hash), looks them up and cleans them up (expired rows, orphan files).
- [x] 1.3 Add `POST /internal/files` (bearer MCP token) and the public `GET /files/{token}/{filename}` with the security headers; register both before the SPA catch-all.
- [x] 1.4 Add the periodic cleanup task in the lifespan.
- [x] 1.5 Add tests: upload auth, limits, sanitising, download headers, 404 for unknown or expired links, cleanup, cascades on conversation and user delete, migration round trip.

## 2. MCP tools

- [x] 2.1 Add the export limits to the settings; make the streaming byte cap a parameter.
- [x] 2.2 Add `export_query` (formats by query form, read-only checks, serializers including XLSX) and `create_file`; add the upload client.
- [x] 2.3 Add tests: formats, wrong format for the query form, update refused with no upload, upload errors become tool errors, `create_file` types and CSV→XLSX.

## 3. Agent

- [x] 3.1 Add the new tools to the allowed tool list; add an `X-Platform-Conversation` header; prompt `kg-agent/3`; E2E stub branch that creates a real file.
- [x] 3.2 Add tests: options and prompt.

## 4. Docs and checks

- [x] 4.1 Update the README and the backend README: settings, public links, retention; add the new variables to `.env.example` and compose.
- [x] 4.2 Run every suite; add an E2E step that asks for an export and downloads the link from a browser context that is not signed in.
