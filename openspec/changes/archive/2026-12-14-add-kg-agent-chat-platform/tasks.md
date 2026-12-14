# Tasks

## 1. Project scaffolding

- [x] 1.1 Create the `backend/` (FastAPI, `pyproject.toml` with pinned `fastapi`, `uvicorn`, `sqlalchemy`, `alembic`, `argon2-cffi`, `cryptography`, `anthropic`, `claude-agent-sdk`, `pytest`, `httpx`), `mcp-graphdb/` (`mcp`, `httpx`, `rdflib`, `pytest`) and `frontend/` (Vite + React + TypeScript) skeletons. Verify that `pip install -e .` succeeds in both Python packages and `npm run build` succeeds in the frontend.
- [x] 1.2 Add `docker-compose.yml` with postgres, graphdb (dev only), mcp-graphdb and backend on an internal network, plus `.env.example` (`SECRETS_ENCRYPTION_KEY`, `SESSION_SECRET`, `MCP_TOKEN`, `BOOTSTRAP_ADMIN_EMAIL`/`PASSWORD`, DB URL, limits). Verify that `docker compose config` validates and that `GET /healthz` returns 200 after `docker compose up`.
- [x] 1.3 Add settings modules (pydantic-settings) for the backend and MCP server that fail fast on missing secrets. Verify with a unit test that a missing `SECRETS_ENCRYPTION_KEY` raises at startup.

## 2. Persistence, auth and roles (user-accounts)

- [x] 2.1 Define the SQLAlchemy models and the first Alembic migration for every table in design D11. Verify that `alembic upgrade head` and `alembic downgrade base` both succeed against Postgres.
- [x] 2.2 Implement Argon2id hashing, the 12-character minimum and case-insensitive unique logins. Verify with unit tests for a short password, a duplicate login in different case, and that no plaintext is stored.
- [x] 2.3 Implement sign-in, sign-out, current user and change own password with server-side sessions (cookie flags, 12 h idle and 7 d absolute expiry), the generic error, and `must_change_password` gating. Verify with API tests for success, identical errors for an unknown login and a wrong password, logout invalidation, idle expiry with a frozen clock, and that a forced-change user gets 403 on chat routes.
- [x] 2.4 Add login throttling (10 failures in 15 min per login and per IP), CSRF double-submit, the auth dependency and the `require_admin` dependency. Verify with tests that the 11th attempt is refused, a missing CSRF token gives 403, an anonymous request gives 401, and a `user` calling `/api/admin/*` gives 403.
- [x] 2.5 Implement superuser bootstrap from env (forced password change, refusal to start with no admin and no bootstrap credentials) and the admin CLI (`create-admin`, `reset-password`). Verify with tests for first start, restart with an existing admin (unchanged), and missing bootstrap credentials.

## 3. Admin user management (user-accounts)

- [x] 3.1 Implement admin user CRUD (list/search, create with forced password change, edit email, name and role, reset password with session revocation). Verify with API tests for each operation, including a duplicate login, and that a reset invalidates the target's sessions.
- [x] 3.2 Implement deactivate and reactivate (revoke sessions, cancel active runs through the run manager hook) and delete (cascade conversations and SDK session files, `confirm` must equal the email). Verify with API tests that a deactivated user's session gets 401 and that a deleted user's conversations return 404 with their files gone.
- [x] 3.3 Implement the last-admin guard (transactional) and the ban on self-deactivation and self-deletion. Verify with tests that demoting, deactivating or deleting the last admin is refused, including two concurrent demotions where only one can succeed.
- [x] 3.4 Implement the `admin_audit` recording for every admin action, with secrets removed, and a `GET /api/admin/audit` endpoint. Verify with tests that each admin endpoint writes one entry and that no entry contains a password or key.

## 4. Anthropic license (anthropic-license)

- [x] 4.1 Implement the Fernet secrets helper and the `sk-ant-` log redaction filter. Verify with unit tests for the round trip, failure without the master key, and redaction of a logged key.
- [x] 4.2 Implement the `GET/PUT/DELETE /api/admin/license` endpoints. PUT validates with `models.list(limit=1)` and maps 401/403 to "rejected" and connection errors to "unavailable". GET returns the status, the last 4 characters, and who connected it and when. Verify with API tests that mock the Anthropic client, and that no response contains the full key.
- [x] 4.3 Implement the license status transitions (`needs_attention` on auth or billing errors, unchanged on rate limit) and a `GET /api/status` that tells the UI whether the assistant is configured, with an admin-only reason. Verify with unit tests per error code and API tests for the user and admin views.
- [x] 4.4 Implement usage recording from `ResultMessage` (tokens and cost per run), daily quota checks (platform default plus per-user override, UTC reset), `GET /api/admin/usage?from&to[&user]`, `PUT` quota settings and `GET /api/me/usage`. Verify with tests: aggregation over a period, refusal once a user is over quota with the reset time, and that the override beats the default.

## 5. GraphDB endpoint configuration (kg-endpoint-config)

- [x] 5.1 Implement the endpoint connection test against `GET {base}/rest/repositories` (auth failure, unreachable, not GraphDB, success with `readable`/`writable` per repository). Verify with unit tests using `httpx.MockTransport` for each outcome.
- [x] 5.2 Implement `GET/PUT /api/admin/kg-endpoint`: a save requires a passing test and is refused outright if any repository is writable for the account (no override), the password is encrypted and GET shows only "password set", and repositories are synced (new readable ones added as available, missing ones marked not present), plus a 5-minute background resync that marks the endpoint `unsafe` and withholds all repositories from `/internal/kg-config` when write access appears. Verify with API tests for each case, including a refused writable save and the `unsafe` transition, and for the absence of the password in responses.
- [x] 5.3 Implement `GET/PATCH /api/admin/kg-repositories` (exclude or include, display name, description), the user-facing `GET /api/repositories` (available only: not excluded and present), and the internal `GET /internal/kg-config` (MCP token required; URL, credentials, available repositories with descriptions). Verify with API tests that excluded repositories are hidden from users and from the internal config, and that `/internal/kg-config` rejects missing or wrong tokens.
- [x] 5.4 Seed the dev GraphDB with two sample repositories, one read-only user and one admin user. Verify that the connection test reports the read-only user as non-writable and that saving with the admin user is refused.

## 6. GraphDB MCP server (kg-query-access)

- [x] 6.1 Implement the config client (fetch `/internal/kg-config`, 30 s cache) and the GraphDB HTTP client (Basic auth, timeout, error mapping to "knowledge graph unavailable" with no secrets). Verify with unit tests that a config change is picked up after the cache TTL, and with tests for connection refused, 5xx and timeout.
- [x] 6.2 Implement `list_repositories` and the required `repository` argument on every other tool, validated against the available set (the error lists the valid ids; URLs are built only from the configured base plus a validated id). Verify with tests that an excluded or unknown id, or one with path or URL injection, is refused without calling GraphDB, that `list_repositories` omits excluded ones, and that no tool schema has an endpoint field.
- [x] 6.3 Implement rdflib query classification (allow SELECT/ASK/CONSTRUCT/DESCRIBE; reject every Update form; reject any `SERVICE` clause, including nested ones and `SERVICE SILENT`; return parse errors with the parser message). Verify with parametrised tests over each Update keyword, `SERVICE <repository:other>`, external `SERVICE` URLs, the read forms and malformed input, with GraphDB never called on rejection.
- [x] 6.4 Implement `sparql_query` with row and triple caps, the truncation flag and typed bindings. Verify with tests that a 10k-row mock is cut to 500 with `truncated=true` and that `"Madrid"@es` comes back with `lang=es`.
- [x] 6.5 Implement `list_named_graphs`, `schema_summary`, `describe_resource` and `search_labels` (Lucene when present, bounded fallback). Verify with tests that malicious IRI or text input cannot alter the templates and that each tool returns the documented shape.
- [x] 6.6 Expose the tools through FastMCP over streamable HTTP with bearer auth and the JSON audit log (user, repository, query, duration, count, outcome). Verify with an MCP client test: an unauthenticated connection is rejected, an authenticated one lists exactly 6 tools, and a query emits one audit line containing the user and repository and no secrets.
- [x] 6.7 Write `mcp-graphdb/README.md` covering the tools, the headers, configuration and connecting from Claude Code for debugging. Verify that the documented command connects and lists the tools against the dev stack.

## 7. Agent runner and chat API (kg-agent-chat)

- [x] 7.1 Write the versioned agent system prompt (choose relevant repositories, check every plausible one before saying "no data", combine and attribute results by repository) with a slot for the available-repository list. Verify with a unit test that the options builder renders the current available repositories' ids, names and descriptions, and omits excluded ones.
- [x] 7.2 Implement the `ClaudeAgentOptions` builder per design D2 (platform license in env, per-user `CLAUDE_CONFIG_DIR` and empty cwd, no setting sources, only `mcp__kg__*` allowed, MCP headers with the user id only, `max_turns`, partial messages, resume). Verify with a unit test asserting the env key comes from the license, no built-in tool is allowed, and the headers carry that user's id and no repository.
- [x] 7.3 Implement the run manager (background task, per-user lock, global semaphore, timeout, interrupt or kill on stop, event buffer, a cancel hook used by deactivation) and the pre-run checks in order: license, at least one repository available, quota. Verify with tests using a fake SDK stream for the second concurrent run being refused, stop → `stopped`, timeout kill, and each pre-run refusal code.
- [x] 7.4 Map SDK messages to SSE events and persist messages, tool calls, run outcome and usage. Map Anthropic errors to user and admin codes. Verify with tests replaying a recorded SDK sequence: assert the events, the DB rows and usage, and that an auth failure sets the license to `needs_attention` while showing the user a generic error.
- [x] 7.5 Implement the conversation endpoints (create, list newest-first, get with history including each tool call's repository, rename, delete) with owner scoping. Verify with API tests that user B gets 404 on user A's conversation, and that delete removes the rows and session files.
- [x] 7.6 Implement `POST /messages` (refused when empty, when the license is not ready, when no repository is available, or when over quota), SSE `GET /runs/{id}/events` with reattach, `POST /runs/{id}/stop`, and the resume fallback. Verify with API tests for each refusal, SSE reattach, and the fallback with an invalid session id.
- [x] 7.7 Write an opt-in live smoke test (real license key, dev GraphDB with sample data) that asks a question, asks a follow-up that relies on context, asks a question that needs both sample repositories, makes an out-of-scope request, and asks about an excluded repository. Verify that the test passes: the answers are grounded, the cross-repository answer attributes data to both, the follow-up is resolved, only `mcp__kg__*` tools are used, and the MCP audit log never shows the excluded repository.
- [x] 7.8 Document the backend and admin APIs and the agent configuration in `backend/README.md`. Verify that the documented curl sequence (admin login → license → endpoint → describe repositories → create user → user login → chat → stream) works against the local stack.
  - 7.7 and 7.8 were verified through `use-single-claude-code-subscription` task 3.3, with the subscription token instead of a Console key.
  - On 2026-12-14, the live test passed 3/3, and the README curl walkthrough ran end to end on a fresh stack: token connected, endpoint `ok`, `hr` excluded, user created, streamed run completed with `search_labels`/`schema_summary`/`sparql_query` calls on `people` and `projects`.

## 8. Frontend

- [x] 8.1 Build sign-in, forced and voluntary password change, the auth context (CSRF, redirect on 401) and role-aware navigation. Verify with Vitest + Testing Library tests for the error message, the forced-change redirect, and the admin menu being hidden for `user`.
- [x] 8.2 Build the chat layout: conversation sidebar (new, rename, delete), an "Available knowledge graphs" panel, an input disabled while running, a Stop button, and empty states for "no knowledge graph" and "assistant not configured". Verify with component tests for each empty state, the panel listing, and the Stop call.
- [x] 8.3 Implement the SSE client, progressive sanitised Markdown and collapsible tool cards (repository label, highlighted SPARQL, result table, failed state), plus inline error messages (quota, busy, unavailable, turn limit). Verify with component tests that feed recorded event streams for each case.
- [x] 8.4 Build the admin Users page (list/search, create, edit, reset password, deactivate, delete with a typed confirmation) and the Audit page. Verify with component tests for the confirmation gating and for the last-admin error being displayed.
- [x] 8.5 Build the admin Anthropic license page (explanation that Claude.ai login can't be used, "Sign in to Claude Console" link, paste-and-validate, masked status, replace or remove) and the global needs-attention banner. Verify with component tests for each status and that the full key is never rendered after saving.
- [x] 8.6 Build the admin Knowledge graph page (endpoint form, test result, read-only refusal message, unsafe-endpoint banner, repository exclude toggles, names and descriptions) and the admin Usage and quotas page plus My usage. Verify with component tests for the refusal message, the banner, the toggles and the quota editing.
- [x] 8.7 Serve the built SPA from the backend in production mode. Verify that `docker compose up` serves the UI at `/` with same-origin API calls.

## 9. End-to-end integration

- [ ] 9.1 Run Playwright end-to-end tests against the full compose stack with a stubbed SDK run, covering the full admin and user journey:
  - Admin path: the bootstrap admin changes the password → connects the license (validation mocked) → configures the endpoint (two repositories discovered as available) → describes them → creates a user.
  - User path: the user changes the password → starts a conversation → sees streamed text and a query card → stops a second answer.
  - Restrictions: the stubbed run's tool calls to both repositories show their repository labels; the admin excludes one repository and it disappears from the user's panel and from the next run's repository list; the admin deactivates the user and the user's session ends; a second user cannot see the first user's conversation.

  Verify that the suite passes in CI.
- [x] 9.2 Write a root `README.md` deployment guide covering:
  - generating secrets and bootstrapping the admin;
  - creating the license in the Claude Console (with a dedicated workspace and spend limit);
  - setting up a read-only GraphDB account;
  - running the migrations;
  - backing up the encryption key;
  - the single-replica constraint.

  Verify by following it on a clean checkout to a working local stack.
