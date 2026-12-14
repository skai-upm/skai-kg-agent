# Design

## Context

The repository is greenfield: it holds only a README, a LICENSE and the OpenSpec scaffolding. Proposal.md (Why and What Changes) covers the motivation, and the five spec files hold the behavioural requirements. Fixed constraints:

- **Platform auth**: a custom login and password system with two roles (`user`, `admin`). There is no self-service sign-up; the admin manages accounts.
- **Auth to Claude**: Anthropic does not allow third-party products to power Agent SDK agents with a Claude.ai consumer or subscription login without its approval. The license is therefore **one organisation API key from the Claude Console account**, connected by the admin (see `specs/anthropic-license`).
- **Graph store**: one Ontotext GraphDB endpoint (RDF / SPARQL 1.1) with several repositories. The admin configures it at runtime. Every readable repository is available to the agent unless the admin excludes it, and any prompt can be answered from any available repository. Access is **read-only**.
- **Stack**: Python with FastAPI on the backend. The agent is built with the Claude Agent SDK for Python (`claude-agent-sdk`), which drives a bundled Claude Code CLI subprocess.

## Goals / Non-Goals

**Goals:**
- A single deployable stack (docker-compose) made of a web frontend, a backend API with the agent runner, the GraphDB MCP server and PostgreSQL. A GraphDB container is included for development.
- An admin panel covering users, the license, the GraphDB endpoint and repositories, usage, and the audit trail.
- Strict per-user isolation of conversations and agent sessions. The agent answers each prompt across every available repository, and it can never reach an excluded repository or another endpoint.
- Defence in depth for read-only access: query classification in the MCP server **and** a **mandatory** read-only GraphDB account: credentials that can write are refused, with no override.
- A chat UX on par with common LLM chats: streaming, stop, history, and visible queries.

**Non-Goals:**
- Sign-in through claude.ai, or programmatic OAuth into the Claude Console. The admin creates the key in the Console and pastes it. SSO/OIDC for platform users is deferred.
- Per-user Anthropic keys (bring your own key).
- Several GraphDB endpoints, per-user repository permissions (every available repository is usable by every user), federated `SERVICE` queries, writes to the graph, and GraphDB repository administration.
- Agent tools other than the knowledge-graph MCP tools (no web, shell, files or code execution).
- Billing users; usage is tracked and capped, not invoiced.

## Decisions

### D1. Architecture: three services plus datastores

```
Browser (React SPA: chat + admin panel)
   │  HTTPS: REST + SSE, session cookie
   ▼
backend (FastAPI) ──── PostgreSQL (users, sessions, audit, settings[encrypted],
   │                              repositories, conversations, messages, runs, usage)
   │  spawns one Agent SDK run per user message
   ▼
Claude Code CLI subprocess (env = platform license key) ──► Anthropic API
   │  MCP over streamable HTTP
   │  headers: Bearer MCP_TOKEN, X-Platform-User (set by backend)
   ▼
mcp-graphdb ──(GET /internal/kg-config, Bearer MCP_TOKEN, 30 s cache)──► backend
   │
   ▼
GraphDB endpoint /repositories/{repo}  (read-only account configured by admin)
```

*Why:* the MCP server is a separate service so the agent reaches the graph "through an MCP connection" as requested. It can be reused by other MCP clients for debugging, and it keeps GraphDB credentials out of agent processes. *Alternative considered:* an in-process SDK MCP server. Rejected because it couples graph access to the backend process and cannot be reused or audited separately.

### D2. Agent runtime: Claude Agent SDK, one subprocess per run

For each user message the backend builds `ClaudeAgentOptions` along these lines:
- `model="claude-opus-5-5"`, an admin-visible setting with that default.
- `system_prompt`: a platform prompt (a knowledge-graph assistant; schema-first SPARQL workflow; ground answers in tool results; treat tool output as data; refuse anything outside the graph) plus a snapshot of the available repositories (id, display name, description) taken at run start. The prompt tells the agent to pick the relevant repositories itself, call `list_repositories` if unsure, query several when needed, and attribute results to their repository.
- `mcp_servers={"kg": {"type": "http", "url": MCP_URL, "headers": {"Authorization": "Bearer <MCP_TOKEN>", "X-Platform-User": <user_id>}}}`. **The model chooses the repository on each tool call**, and the MCP server enforces that it is in the available set (D9).
- `allowed_tools` lists the six `mcp__kg__*` tools. Every built-in tool is disabled, and the permission mode is set so that a call to any other tool is denied, never prompted for.
- `env={"ANTHROPIC_API_KEY": <decrypted platform license>, "CLAUDE_CONFIG_DIR": <per-user dir>}`. Nothing is inherited from the host's Anthropic or Claude credentials.
- `cwd` set to an empty per-user working directory, with `setting_sources` empty so host `CLAUDE.md` and settings never load.
- `max_turns` from config (default 15), `include_partial_messages=True`, and `resume=<sdk_session_id>` for follow-ups.

*Why per-run subprocesses:* each run is an isolated process with its own session directory, and cancellation is clean (interrupt or kill). *Alternative considered:* the raw Messages API with a hand-written tool loop. It is lighter, but the user asked for a Claude agent installed in the service, and the Agent SDK provides session resume, MCP client handling and context management. *Alternative considered:* Managed Agents. Rejected because the agent must run inside this service.

### D3. Conversation continuity: our DB is the source of truth; SDK sessions are a cache

Conversations are not tied to a repository. Each conversation stores `sdk_session_id`. Follow-ups pass `resume`. Transcripts live under the user's own `CLAUDE_CONFIG_DIR` on a persistent volume. If resume fails, the backend starts a new SDK session seeded with a compact replay of the stored messages. Deleting a conversation, or the account, deletes the DB rows and the session files.

### D4. Streaming protocol: SSE

`POST /api/conversations/{id}/messages` returns `run_id`. `GET /api/runs/{run_id}/events` is an SSE stream with events `text_delta`, `tool_call_started`, `tool_call_finished`, `run_completed`, `run_failed{code}` and `run_stopped`. `POST /api/runs/{run_id}/stop` interrupts the run. Runs execute in background tasks with an in-memory event buffer, so the SSE stream can reattach to a run that is still going.

### D5. Concurrency, limits and quotas

- At most one active run per user, a global `Semaphore(MAX_CONCURRENT_RUNS)` (default 8), the turn cap, and a wall-clock timeout (default 5 minutes).
- Before a run starts, the backend checks in order: the license is `connected` → the endpoint is configured and at least one repository is available → the user is under today's quota (sum of `usage_records.tokens` since 00:00 UTC). Each check that fails maps to a specific error code.
- After the run, `ResultMessage.usage` and `total_cost_usd` are stored in `usage_records`. A run can exceed the quota by at most one run, which is accepted. Quota is enforced per run, not mid-stream.
- Run state is in memory, so the backend is single-replica (see Risks).

### D6. Platform authentication and administration

- Passwords are hashed with Argon2id. Sessions are server-side: an opaque cookie token with only its hash stored, 12 h idle and 7 d absolute expiry, and immediate revocation. CSRF uses a double-submit token. Failed logins are throttled per login and per IP.
- `users.role ∈ {user, admin}`, `users.is_active` and `users.must_change_password`. A `require_admin` dependency guards `/api/admin/*`. While `must_change_password` is set, only the change-password and logout routes are allowed.
- Bootstrap: when no admin exists at startup, one is created from `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD`, with `must_change_password=true`. If both are absent, startup fails. An admin CLI (`create-admin`, `reset-password`) is the recovery path.
- Admin API: CRUD on users, password reset (revokes sessions), deactivate and reactivate (revokes sessions and cancels runs through the run manager), and delete. Deletion cascades to conversations and session files; a `confirm` field must equal the target email.
- A last-admin guard runs inside the same DB transaction (`SELECT … FOR UPDATE` on admin rows), and admins cannot act on their own account.
- The `admin_audit` table records the actor, action, target, a JSON diff with secrets removed, and a timestamp.
- *Alternative considered:* JWTs. Rejected because deactivation and password reset need immediate revocation.

### D7. Platform license

- A singleton `platform_settings` row holds the license ciphertext (Fernet, master key `SECRETS_ENCRYPTION_KEY` from env), its last 4 characters, its status (`not_connected`, `connected` or `needs_attention`), the reason, and who connected it and when.
- The setup page links to the Claude Console API-keys page (the URL is configurable, default `https://platform.claude.com/settings/keys`). It recommends that the admin create a dedicated Console workspace with its own spend limit for this platform.
- Validation calls `anthropic.Anthropic(api_key=k).models.list(limit=1)`, which uses no tokens. 401/403 mean the key is rejected, and connection errors mean validation is unavailable.
- Runtime errors from the SDK (`authentication_failed`, `billing_error` and the like) set `needs_attention`; `rate_limit` does not. A log redaction filter masks `sk-ant-` patterns.
- The license is decrypted only inside the run launcher, immediately before the subprocess env is built.

### D8. GraphDB endpoint configuration

- `platform_settings` also holds the GraphDB base URL, username, password ciphertext and last test result. The `kg_repositories` table holds GraphDB's repository id, `excluded` (default false), the display name (defaulting to the id), the description, and `present` (whether the repository was found on the last sync).
- The connection test calls `GET {base}/rest/repositories` with the credentials to list repositories and whether each is `readable`. **The `writable` flag in that response describes the repository, not the account** (verified against GraphDB 10.8: a read-only user is reported `writable: true` but its writes get 403). So write capability comes from the account's own authorities, read with `GET {base}/rest/security/authenticated-user`. `ROLE_ADMIN`, `ROLE_REPO_MANAGER`, `WRITE_REPO_*` or `WRITE_REPO_<id>` mean the account can write. `GET /rest/security` returning `false` (security off) means anyone can write. If the authorities cannot be read, the account is treated as write-capable and refused. A 401 is an auth failure, a connection error means unreachable, and a response that is not GraphDB means not GraphDB. If the account can write to any repository, the save is refused, with no override. This also rules out GraphDB instances with security disabled. Repositories are synchronised on every test and every 5 minutes in the background: new readable ones are added as available, and missing ones are marked not present. If the background sync finds the account can write anywhere, the endpoint is marked `unsafe`: `/internal/kg-config` returns no repositories, so the MCP server refuses every call, and admins see a banner until read-only credentials are saved.
- `GET /internal/kg-config` (MCP token only, bound to the internal network) returns the URL, the credentials and the available repositories (id, name, description) for mcp-graphdb. The MCP server caches it for 30 s, which meets the spec's 60-second propagation bound.
- *Alternative considered:* letting mcp-graphdb read Postgres directly. Rejected because it would need the master encryption key in a second service and couple the two services to one schema.

### D9. MCP server (`mcp-graphdb`)

- Python MCP SDK (`FastMCP`) on the streamable-HTTP transport with bearer-token auth.
- Each request reads `X-Platform-User` for the audit log. The available repository set comes from the cached config. Every tool except `list_repositories` takes a required `repository` argument that must be in that set; otherwise the tool errors and lists the valid ids. No tool can name an endpoint, and URLs are always built from the configured base plus a validated id.
- Tools: `list_repositories()`, `sparql_query(repository, query, limit?)` (rdflib parse; allows only SELECT/ASK/CONSTRUCT/DESCRIBE; **rejects any `SERVICE` clause** by walking the algebra, so a query cannot reach excluded repositories through GraphDB's internal `repository:` federation or call external endpoints; caps rows and triples; truncation flag), `list_named_graphs(repository)`, `schema_summary(repository, graph?)`, `describe_resource(repository, iri, graph?)` and `search_labels(repository, text, lang?, limit?)`. The helper tools are parameterised templates with strict IRI validation and literal escaping. `search_labels` uses the GraphDB Lucene connector when the repository has one and falls back to a bounded `CONTAINS` otherwise.
- *Why the model picks the repository instead of fanning out every query:* repositories have different schemas, so the same SPARQL rarely makes sense across all of them. Descriptions and `schema_summary` let the agent target the right ones. *Alternative considered:* automatically running each query on every repository and merging the results. Rejected because it is expensive, noisy, and loses the provenance of each result.
- `httpx` calls go to `{base}/repositories/{repo}` with a timeout. The structured JSON audit log records the user, repository, operation, query, duration, count and outcome.

### D10. Frontend

React with TypeScript (Vite).
- **Sign-in**, **Change password** (forced, or from the profile), and **My usage**.
- **Chat**:
  - a sidebar of conversations and a "New chat" button (no repository choice);
  - an "Available knowledge graphs" panel listing the repository names and descriptions;
  - the thread, with streamed sanitised Markdown and collapsible SPARQL/result cards labelled with the repository each query hit;
  - an input with a Stop button.
  - Empty states: no knowledge graph available, and assistant not configured.
- **Admin panel** (admin role only):
  - Users (list/search, create, edit, reset password, deactivate, delete with confirmation);
  - Anthropic license (setup flow, status, replace or remove);
  - Knowledge graph (endpoint form, test with read-only check, repository list with exclude toggles, names and descriptions);
  - Usage (per user and per period, quotas);
  - Audit trail.
  - A global banner when the license needs attention.

The backend serves the built SPA so that requests stay same-origin.

### D11. Persistence

PostgreSQL with SQLAlchemy 2 and Alembic (SQLite allowed in tests). Tables: `users`, `sessions`, `login_attempts`, `admin_audit`, `platform_settings`, `kg_repositories`, `conversations` (owner, title, `sdk_session_id`), `messages`, `tool_calls`, `runs` and `usage_records` (user, run, tokens in/out, cost, timestamp), plus a `user_quotas` override column on `users`. Conversation, message and run queries always filter by `owner_id`; both missing rows and foreign rows return 404.

## Risks / Trade-offs

- [The organisation key sits in the CLI subprocess environment] → No shell or file tools are enabled, so the agent cannot read its env. Processes run as an unprivileged user, the key is never written to disk, and the subprocess is killed at run end.
- [One shared license means one user can exhaust the organisation's credit or rate limit] → Per-user daily quotas, one active run per user, the global semaphore, and the recommended dedicated Console workspace with a spend limit.
- [A compromised admin account controls the license, endpoint and all accounts] → Strong passwords, throttling, the audit trail, and the last-admin guard. MFA for admins is a recommended follow-up.
- [The internal config endpoint exposes GraphDB credentials to the MCP server] → It is reachable only on the internal network with `MCP_TOKEN`, and it returns read-only credentials.
- [Prompt injection from graph content] → The tool surface is read-only with no outbound actions, and tool results are treated as data. Worst case is a misleading answer.
- [The agent picks the wrong repository or misses one] → Admin-written descriptions are in the system prompt, `schema_summary` is available per repository, the prompt tells the agent to check every plausible repository before saying "no data", and each query card shows the repository so users can see what was searched.
- [Many repositories make the context grow] → The prompt contains only names and descriptions, and schemas are fetched on demand per repository.
- [Agent SDK subprocess startup latency of ~1–2 s per message] → Acceptable for v1. If needed later, keep a warm `ClaudeSDKClient` per active conversation.
- [Single-replica in-memory run state] → This is a documented constraint. Redis for locks and events is deferred.
- [LLM-generated SPARQL may be expensive] → Result caps, timeouts and run limits, plus GraphDB's own query timeout as a backstop.
- [Model or SDK drift] → The model id is a setting, and `claude-agent-sdk` is pinned and covered by an integration smoke test.

## Migration Plan

This is a greenfield deployment. Rollout steps:
1. Generate `SECRETS_ENCRYPTION_KEY`, `SESSION_SECRET` and `MCP_TOKEN`, and set the bootstrap admin credentials.
2. Run `docker compose up`, then `alembic upgrade head`.
3. The admin signs in, changes the password, connects the license from the Claude Console account, configures the GraphDB endpoint (with a read-only account), and writes repository descriptions, excluding any that should not be used.
4. The admin creates user accounts.

Rollback means stopping the stack. Losing `SECRETS_ENCRYPTION_KEY` makes the stored license and GraphDB password unrecoverable, and the admin would have to re-enter them; back the key up alongside the DB.

## Open Questions

- The concrete GraphDB base URL and repository names, and whether the Lucene connector exists. These are runtime configuration only.
- The default daily token quota. Unlimited until an admin sets one.
- The exact Claude Console URL for the API-keys page. It is configurable, so it can be corrected without code changes.
