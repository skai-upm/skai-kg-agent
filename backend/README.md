# Backend (FastAPI)

This is the platform's API. It handles sign-in and sessions, the administration of accounts, the owner's Claude subscription token and the GraphDB endpoint, and per-user usage. It also runs the knowledge-graph agent, a Claude Agent SDK subprocess per message, and streams each run to the browser. It serves the built frontend from `STATIC_DIR` (`/srv/static` in the image), so the browser only ever talks to one origin.

```
browser ──HTTPS──▶ backend ──(per run) Claude Code subprocess ──MCP/HTTP──▶ mcp-graphdb ──▶ GraphDB
                     │  ▲                                                     │
                     ▼  └──────────── GET /internal/kg-config (MCP_TOKEN) ────┘
                  Postgres
```

## Running

The stack runs from the repository root (see the root README for deployment):

```bash
cp .env.example .env        # fill in the secrets (root README, deployment step 1)
docker compose up -d --build                 # postgres, backend, mcp-graphdb (never a GraphDB)
```

Point the platform to your GraphDB in the admin panel. The only GraphDB defined in this repository is the end-to-end stack's throwaway one (`e2e/docker-compose.e2e.yml`), seeded with `scripts/seed_dev_graphdb.py`.

On start the container runs `alembic upgrade head` and then uvicorn on port 8000, published as `BACKEND_PORT`. To run the backend outside Docker for development:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e 'backend[dev]' -e 'mcp-graphdb[dev]'
cd backend && alembic upgrade head && uvicorn app.main:create_app --factory --reload
```

### Configuration

The backend reads environment variables, or `.env`. It refuses to start if a required secret is missing or malformed.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | *required* | SQLAlchemy URL, e.g. `postgresql+psycopg://user:pw@host/db`. |
| `SECRETS_ENCRYPTION_KEY` | *required* | Fernet key that encrypts the subscription token and the GraphDB password at rest. **Back it up with the database.** If it is lost, an admin must re-enter both. |
| `SESSION_SECRET` | *required* | At least 32 characters. |
| `MCP_TOKEN` | *required* | Shared bearer token between the backend and mcp-graphdb, at least 32 characters. |
| `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` | – | Create the first admin, who must change the password at first sign-in, when no admin exists. Startup fails if there is no admin and these are unset. |
| `AGENT_MODEL` | `claude-opus-5-5` | Model used by the agent. |
| `AGENT_MAX_TURNS` | `15` | Turn cap per run. |
| `MAX_CONCURRENT_RUNS` | `8` | Platform-wide concurrent runs. Further requests are refused, not queued. |
| `RUN_TIMEOUT_SECONDS` | `300` | Wall-clock limit per run. The run is killed when it is reached. |
| `MCP_URL` | `http://mcp-graphdb:8080/mcp` | Where the agent reaches the MCP server. |
| `DATA_DIR` | `./data` (`/data` in the image) | Per-user agent directories (`users/<id>/claude` and `users/<id>/work`). Keep it on a persistent volume. |
| `COOKIE_SECURE` | `true` | Set to `false` only for plain-HTTP local development. |
| `SESSION_IDLE_HOURS` / `SESSION_ABSOLUTE_DAYS` | `12` / `7` | Session lifetime. |
| `KG_RESYNC_INTERVAL_SECONDS` | `300` | Background repository sync and read-only re-check. `0` disables it. |
| `STATIC_DIR` | – | Directory of the built SPA to serve. |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | How users reach the server; prefixes the download links of generated files. Compose sets it from `BACKEND_PORT`. |
| `FILE_RETENTION_HOURS` | `48` | Generated files expire and are deleted this long after creation. |
| `FILE_MAX_BYTES` | `26214400` (25 MB) | Largest generated file. |
| `FILE_MAX_PER_USER` / `FILE_MAX_TOTAL_BYTES_PER_USER` | `100` / `524288000` (500 MB) | Live files per user, and their total size. |
| `FILE_CLEANUP_INTERVAL_SECONDS` | `900` | Cleanup of expired files (also runs at startup). `0` disables the periodic task. |

Admin CLI, the recovery path if every admin is locked out:

```bash
kg-admin create-admin --email ops@example.org --password-stdin < pw.txt
kg-admin reset-password --email someone@example.org --password-stdin < pw.txt
```

## The agent

Each chat message starts one **run**: a Claude Code subprocess driven by the Claude Agent SDK (`app/agent/`).

- **Options** (`app/agent/options.py`):
  - **Tools.** Built-in tools are disabled (`tools=[]`). `allowed_tools` lists only the `mcp__kg__*` tools: six read-only query tools plus `export_query` and `create_file`, and `permission_mode="dontAsk"` denies anything else without prompting.
  - **Config isolation.** `setting_sources=[]` and `strict_mcp_config=True` ensure no host `CLAUDE.md`, settings, hooks or other MCP servers are loaded.
  - **Per-user directories.** The working directory is an empty per-user directory, and `CLAUDE_CONFIG_DIR` is the user's own directory, which holds the session transcripts.
  - **Environment.** The subscription token is decrypted only when the run starts and passed as `CLAUDE_CODE_OAUTH_TOKEN`. Platform secrets and any `ANTHROPIC_*`, `CLAUDE_*` or cloud-credential variables inherited from the host are blanked. `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL` and the Bedrock, Vertex and Foundry switches are always set empty. A `.credentials.json` sign-in in the user's config dir is deleted before launch.
  - **Auth-source check.** With the OAuth token, the CLI's init message reports `apiKeySource: "none"`. Any other value means an API key would be used. The run is then stopped before its first request, stored as `auth_source_mismatch`, and shown to the user as `assistant_unavailable`.
  - **MCP server.** It is called with `Authorization: Bearer ${KG_MCP_TOKEN}` (the CLI expands it from the subprocess env, so the token is not in the process arguments) `X-Platform-User: <user id>` and `X-Platform-Conversation: <conversation id>` (which links generated files to the conversation). There is no repository binding: the model picks the repository on every tool call, and mcp-graphdb enforces that it is available.
- **System prompt** (`app/agent/prompt.py`, version `PROMPT_VERSION`):
  - It defines a knowledge-graph assistant with a schema-first workflow.
  - It tells the agent to check every plausible repository before saying "no data", to combine results across repositories and attribute them, to ground answers in tool results, and to treat tool output as data.
  - It refuses anything outside the graph.
  - It ends with a snapshot of the available repositories (id, name, description) taken when the run starts. Excluded repositories never appear in it.
- **Limits** (`app/agent/runs.py`):
  - Before a run: one active run per user (`409 run_in_progress`) and `MAX_CONCURRENT_RUNS` overall (`503 platform_busy`).
  - Then, in order: the license (`503 assistant_not_configured` or `assistant_unavailable`), at least one available repository (`503 no_knowledge_graph`), and the daily token quota (`429 quota_exceeded` with `resets_at`).
  - During a run: the turn cap and the wall-clock timeout.
- **Stop.** `POST /api/runs/{id}/stop` interrupts the run. If it has not ended after 5 s, the task is cancelled, which kills the subprocess. Text produced so far is kept and marked `stopped`. Deactivating or deleting an account, or deleting a conversation, stops its runs the same way.
- **Continuity.** Postgres is the source of truth. Follow-ups resume the SDK session (`resume=<sdk_session_id>`). If the transcript is gone or resuming fails, a new session starts, seeded with a compact replay of the stored messages.
- **Errors.** Anthropic errors are stored on the run with the SDK code (admin-facing) and shown to the user as a generic code:
  - `authentication_failed` or `billing_error` → `assistant_unavailable`, and the license becomes `needs_attention`. A run that started on an earlier token generation (`license_generation`) cannot change the status of a newer one;
  - a tool error starting with `Write refused:` (mcp-graphdb refused a SPARQL Update or a non-read request) → the run stops at once, with `write_refused` and "The assistant can only read the knowledge graph; it cannot change it." Text so far is kept, and the attempt is saved in `write_attempts`. Other query errors (`SERVICE`, syntax) do not stop the run;
  - `rate_limit` (including the subscription's usage limit) → `assistant_busy`. When the CLI sent a rejected `rate_limit_event`, the terminal event includes `resets_at` and the time is given in the message. The license status is unchanged;
  - anything else → `assistant_error` or `internal_error`.
  - Messages never include keys, paths or stack traces.
- **Usage.** `ResultMessage.usage` and `total_cost_usd` go to `usage_records`. A stopped run is charged the tokens reported so far.
  - Each record has a `cost_kind`: `subscription_estimate` for runs on the token (SDK estimate at API prices, not billed), or `console` for historical runs billed to a Console key.
  - Usage responses report `estimated_cost_usd` and `cost_usd` (Console) separately.
- **Generated files** (`app/services/files.py`, `app/routers/files.py`). mcp-graphdb builds the file and posts it to `POST /internal/files` (bearer `MCP_TOKEN`; headers `X-Platform-User`, `X-Platform-Conversation`, `X-File-Name`; raw body). The backend:
  - reduces the name to `[A-Za-z0-9._-]` with an allowed extension (`csv tsv json xlsx md txt ttl nt jsonld rdf rq sparql`; never HTML);
  - enforces `FILE_MAX_BYTES` (`413 file_too_large`) and the per-user limits (`429 file_quota`);
  - stores the bytes in `DATA_DIR/files/<id>` and a `generated_files` row holding only the **sha256** of the link token (`secrets.token_urlsafe(32)`);
  - returns `{url, filename, media_type, size_bytes, expires_at}`.

  `GET /files/{token}/{filename}` is **public** (no session). It looks the file up by token alone and returns 404 when the token is unknown or expired, even before cleanup. It serves the file as an attachment with `nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex` and `Cache-Control: private, no-store`. Cleanup runs at startup and every `FILE_CLEANUP_INTERVAL_SECONDS`: it deletes expired rows and bytes, and bytes whose row is gone (deleted conversation or user; DB cascades remove the rows at once).
- **Single replica.** Run state and the SSE event buffer are in memory, so run one backend replica. At startup, runs left `running` by a previous process are marked failed (`interrupted`).

## API

Every error has the shape `{"detail": {"code": "...", "message": "..."}}`. State-changing requests need the `X-CSRF-Token` header, whose value login returns in `csrf_token`; the session itself is the `kgp_session` cookie. A missing id and another user's id both return `404 not_found`.

### Auth and status
| Method | Path | Notes |
|---|---|---|
| POST | `/api/auth/login` | `{email, password}` → `{user, csrf_token}`. Throttled per login and per IP (`429 too_many_attempts`). |
| POST | `/api/auth/logout` | |
| GET | `/api/auth/me` | |
| POST | `/api/auth/change-password` | `{current_password, new_password}`. While `must_change_password` is set, this and logout are the only routes allowed (`403 password_change_required`). |
| GET | `/api/status` | Whether chat is possible (`can_chat`, `code`, `message` and `repositories_available`), plus an `admin` block for admins (license and endpoint status, `kg_write_accepted`, `kg_writable_repositories`). |
| GET | `/api/repositories` | Available knowledge graphs (`id`, `display_name`, `description`). |

### Chat
| Method | Path | Notes |
|---|---|---|
| POST | `/api/conversations` | `{title?}` → 201. Conversations are not tied to a repository. |
| GET | `/api/conversations` | Newest first. `active_run_id` is set while a run is in progress. |
| GET | `/api/conversations/{id}` | Full history: messages with `status` (`complete`, `running`, `stopped`, `failed`), `error_code`, `error_message`, and `tool_calls[]` (`tool`, `repository`, `input`, `status`, `is_error`, `result_preview`). |
| PATCH | `/api/conversations/{id}` | `{title}` |
| DELETE | `/api/conversations/{id}` | Stops a running answer and deletes the messages, tool calls, runs and SDK session files. Usage records are kept. |
| POST | `/api/conversations/{id}/messages` | `{content}` → 202 `{run_id, user_message, assistant_message}`. Empty content returns `400 empty_message`; the other refusals are listed under "Limits" above. |
| GET | `/api/runs/{id}/events` | SSE stream (see below). Reattach with `Last-Event-ID` or `?after=N`. |
| POST | `/api/runs/{id}/stop` | 202 |
| GET | `/api/me/usage` | `?from=&to=`: totals, per-day breakdown, and `quota.used_today`, `quota.daily_token_quota` and `quota.resets_at`. |

SSE events. Each has `id` equal to its `seq`, and its `data` is JSON with a `type` field:

| Event | Data |
|---|---|
| `run_started` | `run_id`, `message_id` |
| `text_delta` | `text` (append to the answer) |
| `tool_call_started` | `id`, `tool` (e.g. `sparql_query`), `repository`, `input` |
| `tool_call_finished` | `id`, `status` (`done` or `failed`), `is_error`, `preview` (parsed JSON with at most 50 rows, or text) |
| `run_completed` | Terminal. |
| `run_failed` | Terminal. `code` (`assistant_unavailable`, `assistant_busy`, `assistant_error`, `run_timeout`, `internal_error`, …) and `message`. |
| `run_stopped` | Terminal. `reason` (`user`, `turn_limit`, `account_deactivated`, `conversation_deleted`, …) and `message`. |

The buffer of a finished run is kept for 10 minutes. After that, the stream returns one terminal event rebuilt from the database.

### Administration (admin role)
| Method | Path | Notes |
|---|---|---|
| GET, POST | `/api/admin/users` | List and search (`?q=`, `?role=`, `?active=`); create with `{email, display_name, role, password}`. The new user must change the password at first sign-in. |
| GET, PATCH | `/api/admin/users/{id}` | Edit `{email?, display_name?, role?}`. |
| POST | `/api/admin/users/{id}/reset-password` | `{password}`. Revokes the user's sessions. |
| POST | `/api/admin/users/{id}/deactivate`, `/reactivate` | Deactivating revokes the user's sessions and stops their runs. |
| DELETE | `/api/admin/users/{id}` | Body `{confirm: "<their email>"}`. Deletes the user's conversations and agent files. Admins cannot act on their own account, and the last active admin cannot be demoted, deactivated or deleted. |
| GET | `/api/admin/audit` | Audit trail. Secrets are never recorded. |
| GET, PUT, DELETE | `/api/admin/license` | `PUT {token}` takes the subscription token from `claude setup-token` (`sk-ant-oat…`).<br>- A Console key is refused with `400 console_key_not_accepted`, and any other malformed value with `400 license_rejected`, before validation.<br>- Validation runs one minimal headless Claude Code turn (no tools, no MCP, scratch config dir, 60 s timeout), which uses a few plan tokens: `400 license_rejected` or `503 validation_unavailable`.<br>- A failed replacement keeps the current token.<br>- Responses only ever show `masked_token` (last 4 characters). |
| GET, PUT | `/api/admin/kg-endpoint` | `PUT {base_url, username, password?, accept_write_access?}`. The password can be omitted to keep the stored one.<br>- Credentials that can write (or GraphDB security off) are refused with `400 write_access_refused`, with `writable_repositories` and `can_accept: true`.<br>- Repeating the request with `accept_write_access: true` saves the endpoint. The acceptance is bound to the URL and username, audited as `kg.write_access_accepted`, and returned as `write_access {accepted_by, accepted_at, repositories}`.<br>- Re-saving the same URL and username keeps the acceptance. It is cleared once a test finds the account read-only. |
| GET | `/api/admin/write-attempts` | The latest 100 writes the query layer refused during answers (user, conversation, run, tool, repository, query), newest first. |
| POST | `/api/admin/kg-endpoint/test` | Tests the stored endpoint and syncs the repositories. |
| GET | `/api/admin/kg-repositories` | Every repository GraphDB reports, with `excluded`, `present` and `available`. |
| PATCH | `/api/admin/kg-repositories/{id}` | `{display_name?, description?, excluded?}`. Names and descriptions go into the agent prompt. Changes reach the MCP server within 30 s. |
| GET | `/api/admin/usage` | `?from=&to=&user_id=`: per-user tokens, runs and cost. |
| PUT | `/api/admin/quotas/default` | `{daily_token_quota: int or null}` (null means unlimited). |
| PUT | `/api/admin/users/{id}/quota` | `{mode: "default" or "custom", daily_token_quota}`. `default` follows the platform default; `custom` with `null` means unlimited. |

`GET /internal/kg-config` and `POST /internal/files` serve mcp-graphdb only. They require `Authorization: Bearer $MCP_TOKEN` and should be reachable only on the internal network.

## Walkthrough with curl

This walkthrough uses a local stack with `BACKEND_PORT=8010` and a test GraphDB seeded with `scripts/seed_dev_graphdb.py`, reached from the containers as `http://graphdb:7200` (as in the end-to-end stack). With your own GraphDB, replace that URL and the `reader` credentials. `jq` is required.

```bash
B=http://localhost:8010; J=/tmp/kgp-admin.jar; U=/tmp/kgp-user.jar

# 1. Admin sign-in. The bootstrap admin must change the password first.
CSRF=$(curl -s -c $J $B/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.org","password":"<bootstrap password>"}' | jq -r .csrf_token)
curl -s -b $J -c $J $B/api/auth/change-password -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
  -d '{"current_password":"<bootstrap password>","new_password":"<new admin password>"}'
CSRF=$(curl -s -c $J $B/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.org","password":"<new admin password>"}' | jq -r .csrf_token)
A=(-b $J -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json')

# 2. Subscription: the token printed by `claude setup-token` on your own computer (personal use only).
curl -s "${A[@]}" -X PUT $B/api/admin/license -d '{"token":"sk-ant-oat01-..."}' | jq '{status, masked_token}'

# 3. GraphDB endpoint, with a read-only account.
curl -s "${A[@]}" -X PUT $B/api/admin/kg-endpoint \
  -d '{"base_url":"http://graphdb:7200","username":"reader","password":"reader-dev-password"}' \
  | jq '{status, repositories: [.repositories[] | {id, available}]}'

# 4. Describe the repositories (this text goes into the agent's prompt) and exclude one.
curl -s "${A[@]}" -X PATCH $B/api/admin/kg-repositories/projects \
  -d '{"display_name":"Research projects","description":"Projects with funders, budgets, start dates and members (person IRIs)."}' | jq .
curl -s "${A[@]}" -X PATCH $B/api/admin/kg-repositories/hr -d '{"excluded":true}' | jq '{id, available}'

# 5. Create another account for yourself (every account must be the owner's). It must change the password at first sign-in.
curl -s "${A[@]}" $B/api/admin/users \
  -d '{"email":"ana@example.org","display_name":"Ana","password":"first-password-123"}' | jq '{id, email}'

# 6. The user signs in and changes the password.
UC=$(curl -s -c $U $B/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"ana@example.org","password":"first-password-123"}' | jq -r .csrf_token)
curl -s -b $U -c $U $B/api/auth/change-password -H "X-CSRF-Token: $UC" -H 'Content-Type: application/json' \
  -d '{"current_password":"first-password-123","new_password":"ana-own-password-456"}'
UC=$(curl -s -c $U $B/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"ana@example.org","password":"ana-own-password-456"}' | jq -r .csrf_token)
H=(-b $U -H "X-CSRF-Token: $UC" -H 'Content-Type: application/json')

# 7. Chat: create a conversation, send a message, stream the run.
CONV=$(curl -s "${H[@]}" $B/api/conversations -d '{}' | jq -r .id)
RUN=$(curl -s "${H[@]}" $B/api/conversations/$CONV/messages \
  -d '{"content":"Which projects does Alice Moreno work on, and who funds them?"}' | jq -r .run_id)
curl -sN -b $U $B/api/runs/$RUN/events      # text_delta, tool_call_started/finished, run_completed

# 8. The stored history, including each query's repository.
curl -s -b $U $B/api/conversations/$CONV | jq '.messages[] | {role, content, tools: [.tool_calls[] | {tool, repository}]}'
```

## Tests

```bash
cd backend && pytest                                              # unit and API tests (SQLite, fake SDK stream)
TEST_DATABASE_URL=postgresql+psycopg://test:test@localhost:55432/test pytest    # the same on Postgres
GRAPHDB_URL=http://localhost:7210 pytest tests/integration/test_graphdb_live.py  # read-only checks against a seeded test GraphDB (root README)
LIVE_SUBSCRIPTION_TOKEN=sk-ant-oat01-... LIVE_ADMIN_EMAIL=... LIVE_ADMIN_PASSWORD=... \
  pytest -s tests/integration/test_agent_live.py                  # live smoke test (uses plan allowance)
```

The agent tests (`tests/test_agent.py`) replace the SDK with a fake driver (`tests/agent_fakes.py`) that replays recorded SDK message sequences. The live smoke test drives the running stack end to end with your subscription token. `tests/test_migrations.py` runs the Alembic migrations, including the switch from a Console key, on a scratch SQLite file.
