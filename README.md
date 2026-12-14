# bea-graphrag: SKAI Knowledge Graph Agent

A web platform where signed-in users ask questions in a chat. Each message is the input for a **Claude agent hosted by the platform**, which answers by querying an Ontotext **GraphDB** knowledge graph through a read-only MCP server.

- **Accounts.** You sign in with accounts created by the administrator (email and password). All accounts belong to the same person: the owner.
- **Runs on the owner's Claude subscription.** The owner creates a token with `claude setup-token` from their own Claude account and pastes it in the admin panel. Every account's questions run on it, the same way Claude Code does when you sign in locally.
- **Personal use only.** A Claude subscription may be used only by its holder. Do not give anyone else an account. If others need access, the platform must go back to a Claude Console API key (see [Rollback](#rollback-to-a-console-api-key)).
- **One GraphDB endpoint with several repositories.** Every question can use any repository the administrator has not excluded. The agent picks the relevant ones and attributes its results to them.
- **The agent never changes the graph.**
  - The MCP server accepts only SELECT, ASK, CONSTRUCT and DESCRIBE queries, without `SERVICE`.
  - Its HTTP client can send GraphDB nothing but read requests: no `/statements`, no REST API and no `update` parameter.
  - Any write attempt, whether prompted by a user or by text in the graph, stops the answer and is listed for admins.
  - Apart from two file tools (below), the agent has no other tools: no shell, filesystem, web or code execution.
  - A read-only GraphDB account is recommended, as an extra layer. An admin can explicitly accept a write-capable account, for example when GraphDB security is off.
- **Files on request.** When you ask for a file (an Excel or CSV of a query, an RDF dump, a Markdown report), the agent creates it and answers with a download link.
  - `export_query` writes the whole query result straight to the file (up to 100,000 rows or 500,000 triples, 25 MB), so exports can be far larger than chat answers. `create_file` saves text the agent wrote.
  - **The links are public:** anyone who has a link can download the file without signing in. Links carry a random 256-bit token and cannot be guessed or listed.
  - Files are deleted automatically **48 hours** after they are created; the link then returns "not found". Deleting a conversation or an account deletes its files.
  - Files are always downloaded, never opened in the browser, and are never HTML.
- **Interface.** The app is SKAI Knowledge Graph Agent. Its logo, an "A" made of a knowledge graph with a yellow agent node at its centre, is drawn after the SKAI Research Group logo. A footer credits the SKAI Research Group (ETSI Sistemas Informáticos, UPM), whose palette the interface uses. Both side panels of the chat (conversations and knowledge graphs) can be hidden, and the browser remembers the choice.

| Directory | What it is |
|---|---|
| [backend/](backend/) | FastAPI API, agent runner (Claude Agent SDK) and admin panel API. It also serves the built frontend. See [backend/README.md](backend/README.md). |
| [mcp-graphdb/](mcp-graphdb/) | MCP server exposing six read-only knowledge-graph tools and two file tools. See [mcp-graphdb/README.md](mcp-graphdb/README.md). |
| [frontend/](frontend/) | React + TypeScript single-page app: chat and admin panel. |
| [e2e/](e2e/) | Playwright end-to-end journey (scripted agent runs). |
| [openspec/](openspec/) | Specification and design of the platform. |

## Deployment guide

The platform runs as three containers: `backend`, `mcp-graphdb` and `postgres` (`docker-compose.yml`). You need Docker with Compose v2, a GraphDB instance the backend can reach, a Claude subscription (Pro or Max), and Claude Code installed on your own computer to create the token.

### 1. Generate secrets and choose the first administrator

```bash
cp .env.example .env && chmod 600 .env
python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"   # SECRETS_ENCRYPTION_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(48))"                               # SESSION_SECRET
python3 -c "import secrets; print(secrets.token_urlsafe(48))"                               # MCP_TOKEN
python3 -c "import secrets; print(secrets.token_urlsafe(24))"                               # POSTGRES_PASSWORD
```

Put these values in `.env`, then set the first administrator:

- `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` create the administrator when the database has none. They must change this password at first sign-in. Afterwards the variables are ignored, and you can remove the password from `.env`.
- `COOKIE_SECURE=true` (the default) requires HTTPS. Put the backend behind a TLS-terminating reverse proxy. Set it to `false` only for plain-HTTP local use.
- `BACKEND_PORT` is the host port of the web app (default 8000).

The backend refuses to start if a secret is missing or malformed, or if there is no administrator and no bootstrap credentials.

### 2. Start the stack and run the migrations

```bash
docker compose up -d --build
docker compose ps                       # backend, mcp-graphdb and postgres should be healthy
curl -s http://localhost:${BACKEND_PORT:-8000}/healthz
```

The backend container runs `alembic upgrade head` on every start, so migrations are applied automatically, including after an upgrade. To run them by hand:

```bash
docker compose run --rm backend alembic upgrade head
```

Open `http://localhost:<BACKEND_PORT>/` and sign in as the bootstrap administrator. You will be asked to choose a new password.

### 3. Connect your Claude subscription token

1. On your own computer, run `claude setup-token` and sign in with your Claude account. It prints a long-lived token that starts with `sk-ant-oat01-`.
2. In the admin panel, open **Subscription** and paste the token.
   - The platform checks it with one very short agent request, which uses a few tokens from your plan.
   - It then encrypts the token and only ever shows its last four characters.
   - A Claude Console API key (`sk-ant-api…`) is refused.
3. Treat the token like a password. Anyone who has it can use your subscription.

Every agent run uses only this token. The backend removes any other Anthropic, Bedrock, Vertex or Foundry credential from the agent's environment, and stops a run before its first request if the agent reports any other credential. Usage counts against your plan's limits, which are shared with your other Claude use. When a limit is reached, answers fail with "busy, try again later" and the reset time. The per-account daily quotas under **Usage** apply on top. Costs shown under **Usage** are SDK estimates at API prices; your plan is not billed per use.

**Renewing the token.** The token lasts about a year, and you can revoke it earlier. Once it expires or is revoked, the subscription status becomes **Needs attention**. Chat then shows "assistant unavailable", and admins see a banner. Run `claude setup-token` again and paste the new token with **Replace token**. If a new token fails the check, the current one stays in use.

### 4. Set up the GraphDB account (read-only recommended)

By default, the platform refuses GraphDB credentials that can write to any repository. The recommended setup is GraphDB security enabled and a dedicated user with only read authorities. Your other users and applications keep writing with their own accounts:

```bash
G=https://graphdb.example.org   # your GraphDB base URL; run as a GraphDB administrator
curl -u admin:<admin-password> -X POST "$G/rest/security/users/kg-reader" -H 'Content-Type: application/json' \
  -d '{"password":"<strong password>","grantedAuthorities":["ROLE_USER","READ_REPO_projects","READ_REPO_people"]}'
```

- Grant `READ_REPO_<id>` for each repository the assistant may use (or `READ_REPO_*`).
- Never grant `WRITE_REPO_*`, `ROLE_REPO_MANAGER` or `ROLE_ADMIN`.
- With GraphDB security off, anyone can write, so no account is read-only and the endpoint is refused unless you accept write access (below).

In the admin panel, open **Knowledge graph** and enter the base URL as the backend container reaches it, plus the reader's credentials. Then **Test and save**. Every readable repository is listed and available by default. Give each one a name and a description, which the agent reads to decide where to look, and exclude any the assistant must not use. The platform re-checks the account every 5 minutes. If it ever gains write access, every query is blocked and a banner asks for read-only credentials, or for an explicit acceptance.

**If the account must be able to write** (for example, GraphDB security is off and cannot be enabled yet):
1. **Test and save** is refused and lists the writable repositories.
2. Tick the confirmation and click **Accept and save**.
   - The acceptance is recorded in the audit log, with your name and the writable repositories.
   - It is tied to that URL and username: changing either requires accepting again.
   - An orange banner stays visible to admins while it is active.
   - It clears automatically once the account is read-only.

The assistant still never changes the graph. Only the platform enforces this, though, so GraphDB will not stop a write:
- **Query check.** Every query is parsed, and any SPARQL Update is refused before it is sent.
- **Request allowlist.** The MCP server's HTTP client can only send a read query to `/repositories/{id}` or list its named graphs. Anything else is blocked inside the process.
- **Write attempts.** An attempt stops the answer with "The assistant can only read the knowledge graph; it cannot change it." It is listed under **Knowledge graph → Write attempts**, with the user and the refused query.

The remaining risk is a bug in these checks or a leak of the stored GraphDB credentials. With security off, anyone who can reach GraphDB can already write without credentials. Enabling security and using a read-only account removes that risk.

### 5. Create accounts (for yourself only)

Under **Users**, create accounts with an initial password, for example to keep separate projects apart. Each account must change its password at first sign-in. Every account must be yours, because they all run on your subscription. Under **Usage**, you can set a default daily token quota and per-account overrides.

### 6. Back up the encryption key with the database

`SECRETS_ENCRYPTION_KEY` encrypts the subscription token and the GraphDB password stored in Postgres.

- **Back it up together with the database** (`docker compose exec postgres pg_dump -U kgplatform kgplatform`).
- Without it, the stored token and GraphDB password cannot be decrypted. An administrator would have to enter both again, but accounts, conversations and usage history are unaffected.
- Changing the key has the same effect.

Also back up the `agentdata` volume (`/data`): it holds each user's agent session transcripts, which let follow-up questions resume the agent's context. If the volume is lost, conversations still continue: the stored history is replayed to a new agent session.

### 7. Set the public address for download links

The agent's download links start with `PUBLIC_BASE_URL` (by default `http://localhost:<BACKEND_PORT>`). If you reach the platform through another address, for example behind a reverse proxy with HTTPS, set it in `.env` (`PUBLIC_BASE_URL=https://kg.example.org`) and restart the backend. Retention and limits are `FILE_RETENTION_HOURS` (48), `FILE_MAX_BYTES` (25 MB), `FILE_MAX_PER_USER` (100) and `FILE_MAX_TOTAL_BYTES_PER_USER` (500 MB). The files live in the `agentdata` volume under `/data/files`.

### 8. Run one backend replica

Active agent runs, their stop handles and the live event streams are held **in the backend process's memory**. Run exactly **one** backend replica: do not scale the `backend` service or put several instances behind a load balancer. If the backend restarts, any answer in progress is marked as interrupted, and users can simply ask again. To scale beyond one replica, run state would have to move to a shared store such as Redis; that is not implemented. The single replica caps throughput with `MAX_CONCURRENT_RUNS` (default 8) and one active answer per user.

### Upgrading

```bash
git pull && docker compose up -d --build   # the backend applies new migrations on start
```


### Moving from a Claude Console API key

Earlier versions ran on a Claude Console API key. Upgrading switches to the subscription token:

1. Wait until no answer is in progress, then stop the backend (`docker compose stop backend`).
2. Start the new version. Its migration removes the stored Console key and leaves the subscription **Not connected**. Accounts, conversations and usage history are kept, and past Console costs stay labelled as Console costs.
3. Connect your token as in step 3.

### Rollback to a Console API key

If other people need access, or you want to go back to per-use billing:

1. With the current image, stop the backend and run `docker compose run --rm backend alembic downgrade 0001`. This clears the stored token and removes the columns the previous version does not know.
2. Deploy the previous version and connect a Console API key on its License page.

## Local development

```bash
cp .env.example .env            # fill in the secrets; COOKIE_SECURE=false; BACKEND_PORT if 8000 is taken
docker compose --profile dev up -d --build         # also starts GraphDB 10.8 (free edition) on :7200
python3 -m venv .venv && . .venv/bin/activate
pip install -e 'backend[dev]' -e 'mcp-graphdb[dev]'
python scripts/seed_dev_graphdb.py                 # sample repositories projects, people, hr; users reader and writer
```

In the admin panel, use the endpoint `http://graphdb:7200` with `reader` / `reader-dev-password`. The `writer` account exists to show the read-only refusal. For frontend work, run `cd frontend && npm install && npm run dev`; Vite proxies `/api` to `BACKEND_URL` (default `http://localhost:8010`).

Tests:

```bash
cd backend && pytest                 # API, agent runner (fake SDK stream), migrations; TEST_DATABASE_URL for Postgres
cd mcp-graphdb && pytest             # read-only SPARQL guard, tools, transport
cd frontend && npm test              # component tests
scripts/e2e.sh                       # Playwright journey on a throwaway stack (E2E_CHANNEL=chrome on macOS 13)
```

`backend/tests/integration/` holds opt-in tests against the live dev GraphDB (`GRAPHDB_URL`) and a live agent smoke test that needs your subscription token (`LIVE_SUBSCRIPTION_TOKEN`). The smoke test uses part of your plan's allowance.
