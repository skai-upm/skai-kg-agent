# Tasks

## 1. Query layer barrier (mcp-graphdb)

- [x] 1.1 Add `WriteRefused` (message prefix `Write refused:`). Raise it from `classify` for every parseable SPARQL Update. Verify that the tests for every update form (INSERT DATA, DELETE DATA, DELETE/INSERT WHERE, LOAD, CLEAR, CREATE, DROP, COPY, MOVE, ADD, and combined `;` sequences) get the marker, and that syntax errors and `SERVICE` keep `QueryRejected`.
- [x] 1.2 Add the outbound request allowlist as an httpx request hook on every `GraphDBClient` client. It permits only the query POST, whose form keys are limited to `{query, timeout, infer}` and whose query is re-classified, and the contexts GET. Log refusals. Verify with mock-transport tests that:
  - POST `/statements`, an `update` form key, an extra query string, the REST API, PUT and DELETE are refused and never reach the transport;
  - every tool still works.
- [x] 1.3 Add a live integration test against the dev GraphDB (opt-in, `GRAPHDB_URL`). Show that GraphDB itself refuses an update sent in the `query` parameter, and that the MCP client refuses it before sending. Document the layers in `mcp-graphdb/README.md`.

## 2. Endpoint acceptance (backend)

- [x] 2.1 Add migration `0003` for the acceptance columns and the `write_attempts` table, and verify the upgrade/downgrade test and `alembic check`.
- [x] 2.2 Implement `accept_write_access` in `PUT /api/admin/kg-endpoint`:
  - the binding to the URL and username;
  - the audit record;
  - `can_accept` in the refusal.

  Update `apply_test_result` for acceptance (keep `ok`, update the list, clear when read-only). Verify with API tests:
  - refusal without the flag;
  - acceptance;
  - re-save without the flag;
  - changed URL or username refused;
  - background check not blocking;
  - the acceptance cleared when read-only;
  - non-admin 403.
- [x] 2.3 Expose `kg_write_accepted` and `kg_writable_repositories` in the admin view of `/api/status`. Add `GET /api/admin/write-attempts`. Verify with API tests, including user 403.

## 3. Write attempts stop the answer (backend agent runner)

- [x] 3.1 Detect `Write refused:` tool errors in `RunRecorder`, save the `write_attempts` row, and stop the run with `write_refused` and the read-only message. Strengthen the system prompt. Verify with fake-SDK tests:
  - an update attempt stops the run, keeps the partial text and records the attempt;
  - a `SERVICE` or syntax error does not stop the run;
  - prompt-version tests are updated.

## 4. Frontend and docs

- [x] 4.1 On the knowledge graph page, show the acceptance dialog after a `write_access_refused` refusal with `can_accept`: the writable repositories, an explicit checkbox, and "Accept and save". Show the active acceptance (who, when, repositories) and the recent write attempts. Show the non-blocking admin banner. Verify with component tests.
- [x] 4.2 Update the deployment guide and backend README: the acceptance option, its risk, the layers that keep the agent read-only, and the recommended path to a read-only account. Verify that the documented API calls match the tests.

## 5. Integration

- [x] 5.1 Run every suite (backend on SQLite and Postgres, MCP, frontend, E2E). Add an E2E step that accepts a write-capable endpoint against the throwaway stack's GraphDB, using its `writer` account, and shows that a scripted write attempt stops the answer.
