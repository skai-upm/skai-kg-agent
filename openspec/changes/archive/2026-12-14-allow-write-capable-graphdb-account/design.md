# Design

## Context

The base platform checks write capability with `probe_endpoint` (`/rest/security/authenticated-user` authorities; security off reports `ROLE_ADMIN`). It refuses write-capable accounts in `PUT /api/admin/kg-endpoint` (`write_access_refused`). A background re-check marks a saved endpoint `unsafe`, which empties `available_repositories`.

`mcp-graphdb` already:
- parses every query with rdflib (`classify`) and rejects updates and `SERVICE`;
- sends queries only as `POST /repositories/{id}` with a `query` form field;
- lists named graphs with `GET /repositories/{id}/contexts`.

Both properties hold today only by convention in `GraphDBClient`. Nothing stops a future code path from calling `/statements`.

## Goals / Non-Goals

**Goals:**
- Let the admin knowingly use a write-capable (or unsecured) GraphDB.
- Make the query layer a complete, tested barrier against writes, so the guarantee no longer depends on GraphDB.
- Make any write attempt, typically from a user prompt or injected graph text, visible and immediately stop the answer.

**Non-Goals:**
- Enabling GraphDB security or managing GraphDB users from the platform.
- Classifying user prompts before the agent runs. An LLM pre-check costs tokens and is bypassable; the technical barrier is what guarantees safety.
- Locking out users who attempt writes. The platform has a single owner; attempts are recorded and stopped instead.

## Decisions

### Acceptance is a stored, bound fact, not a mode
- New `platform_settings` columns:
  - `kg_write_accepted_for`: a hash of the normalized base URL and username;
  - `kg_write_accepted_by` and `kg_write_accepted_at`;
  - `kg_writable_repos`: a JSON list.
- `PUT /api/admin/kg-endpoint` takes `accept_write_access: bool`:
  - **Write-capable, no valid acceptance, flag not set:** `400 write_access_refused`, now with `can_accept: true` and the writable list.
  - **Flag set:** the acceptance is stored for this URL and username, and recorded in the audit log as `kg.write_access_accepted` with the repositories.
  - **Same URL and username already accepted:** saves without the flag.
- `apply_test_result`:
  - write-capable and accepted for the current URL and username → `ok`, and the writable list is updated;
  - write-capable and not accepted → `unsafe` (unchanged);
  - read-only → `ok`, and the acceptance fields are cleared.
- Binding to URL and username means a changed account can't inherit an old acceptance.
- Alternative rejected: a global "allow writable" toggle. It would silently cover a later endpoint change.

### Outbound request allowlist in the MCP HTTP client
`GraphDBClient._client` installs an httpx `request` event hook. It runs before anything is sent, for every request, including streamed ones. A request is allowed only if it is:
- `POST {base}/repositories/{id}`, with a urlencoded body whose keys are a subset of `{query, timeout, infer}`, no `update` key and no query string, and whose `query` passes `classify` again;
- `GET {base}/repositories/{id}/contexts`, with no query string.

Anything else raises `WriteRefused`, a `KGToolError`, and logs `outbound_request_refused`. Redirects stay disabled, so a redirect can't turn an allowed request into another one.

Alternative rejected: wrapping only the tool functions. A hook at the transport boundary also covers code paths added later and the queries the tools build themselves.

### A stable "write refused" error
- `WriteRefused` subclasses `QueryRejected`. Its message starts with the marker `Write refused:`.
- `classify` raises it for any text that parses as a SPARQL Update. The allowlist hook raises it for disallowed requests.
- The audit outcome is `WriteRefused`.
- `SERVICE` and syntax errors keep `QueryRejected`, so an ordinary agent mistake doesn't stop the answer.

### The run stops on the first refused write
- `RunRecorder` sees a `ToolResultBlock` with `is_error` and text starting with `Write refused:`. It marks the tool call failed, sets `write_attempt`, and saves a `write_attempts` row:
  - the user, conversation and run;
  - the tool, the repository and the refused query, from the tool call input.
- `RunManager._drive` then interrupts the run, using the same path as a user stop. It finalizes as `failed` with:
  - admin code `write_refused`;
  - user code `write_refused`;
  - message "The assistant can only read the knowledge graph; it cannot change it."
- Text produced so far is kept.
- `GET /api/admin/write-attempts` (admin only) lists the latest 100 attempts. The knowledge graph admin page shows them.
- The system prompt states that the graph is read-only and that requests to change data must be declined without calling tools. This reduces attempts; it is not relied on for safety.

### Admin visibility
- `/api/status` gains `admin.kg_write_accepted` and `admin.kg_writable_repositories`. The admin banner shows a non-blocking warning while an acceptance is active.
- The knowledge graph page shows who accepted and when, plus the acceptance dialog. The dialog appears after a `write_access_refused` response with `can_accept`, and requires ticking an explicit checkbox.

## Risks / Trade-offs

- [A query-layer bug could allow a write that GraphDB would not stop] → Three independent checks guard every request:
  - the parser;
  - the allowlist hook, which re-parses the query;
  - the fixed request shape.

  Unit tests try every update form and every disallowed path. A live test against the dev GraphDB shows that an update sent as `query` is refused by GraphDB too.
- [The stored GraphDB credentials can write if leaked] → They are encrypted at rest as before. With security off, they grant nothing anonymous access doesn't already have.
- [A stopped answer may frustrate a legitimate read question if the agent writes an update by mistake] → Only parseable updates count. A syntax error does not stop the answer.

## Migration Plan

Alembic `0003` adds the acceptance columns and the `write_attempts` table. Existing endpoints keep their status: a previously refused endpoint was never saved, and an `unsafe` endpoint stays unsafe until the admin accepts write access or saves read-only credentials.

Rollback: downgrade `0003`. An accepted write-capable endpoint then becomes `unsafe` on the next check.
