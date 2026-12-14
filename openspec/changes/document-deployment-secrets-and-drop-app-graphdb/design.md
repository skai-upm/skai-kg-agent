# Design

## Context

**Compose stack today**
- `docker-compose.yml` defines `postgres`, `backend` and `mcp-graphdb`.
- It also defines a `graphdb` service (`ontotext/graphdb:10.8.14`, `profiles: [dev]`, volume `graphdbdata`, port `${GRAPHDB_PORT:-7200}`, network `egress`).

**End-to-end setup today**
- `scripts/e2e.sh` runs `docker compose --profile dev -f docker-compose.yml -f e2e/docker-compose.e2e.yml` as project `kgp-e2e`.
- It publishes the GraphDB on `GRAPHDB_PORT=7210` and seeds it with `scripts/seed_dev_graphdb.py --only projects,people`.
- The journey configures the endpoint as `http://graphdb:7200`, the service name on the `egress` network.
- CI only runs `scripts/e2e.sh`.

**Configuration**
- The backend validates its secrets at start (`app/config.py`):
  - `SECRETS_ENCRYPTION_KEY` must be a Fernet key;
  - `SESSION_SECRET` and `MCP_TOKEN` must be at least 32 characters.
- `ensure_superuser` creates the bootstrap admin with `must_change_password` only when there is no admin.
- `kg-admin create-admin` and `kg-admin reset-password` exist.

## Goals / Non-Goals

**Goals:**
- The deployment compose file cannot start a GraphDB, under any profile.
- The E2E suite and CI behave exactly as before: same journey, same seeded data, same endpoint URL.
- An owner can fill `.env` from the README alone and knows where the Claude token and GraphDB credentials go.

**Non-Goals:**
- Changing the application code, the secret validation rules or the bootstrap behaviour.
- A replacement local GraphDB for interactive development. Development points to a real GraphDB, as the owner chose.
- Removing the sample data (`dev-data/`) or the seed script, which the E2E stack and the live tests still use.

## Decisions

1. **Move the `graphdb` service into `e2e/docker-compose.e2e.yml` unchanged.**
   - It keeps the same image, the same service name `graphdb` and the `egress` network, so the journey's `http://graphdb:7200` still resolves from `mcp-graphdb`.
   - It has no named volume. The E2E stack is torn down with `down -v`, and an anonymous container filesystem is enough.
   - Port: `${GRAPHDB_PORT:-7210}:7200`, so the seed script can reach it from the host.
   - *Alternative considered:* a separate `e2e/graphdb.yml` file. Rejected: it is one more `-f` for no benefit.
2. **Drop `--profile dev` from `scripts/e2e.sh` and from the documented teardown commands.**
   - The flag would be harmless once no service has the profile, but it would suggest that a dev profile still exists.
3. **Delete the `profiles` mechanism from `docker-compose.yml` entirely**, along with the header comment that advertises `--profile dev`.
   - `GRAPHDB_PORT` leaves `.env.example`. `scripts/e2e.sh` still sets it, as `E2E_GRAPHDB_PORT`, default 7210.
4. **Live integration tests target any seeded test GraphDB.** The documented route reuses the E2E stack:
   1. `KEEP_STACK=1 scripts/e2e.sh`;
   2. `python scripts/seed_dev_graphdb.py --url http://localhost:7210`, which adds `hr` (the seed is idempotent);
   3. `GRAPHDB_URL=http://localhost:7210`.

   This avoids re-introducing a GraphDB anywhere near the deployment files.
5. **README: one secrets table plus short paragraphs** in deployment step 1. The table has these columns: value, what it is for, how to generate it, and whether it may change later.
   - `.env.example` switches to the stdlib `base64.urlsafe_b64encode(os.urandom(32))` command. It produces a valid Fernet key without the `cryptography` package installed on the host.
   - It keeps one comment line per secret pointing to the README.
6. **Bootstrap admin and password reset** are documented in step 2 (first sign-in), using `docker compose exec backend kg-admin reset-password --email …`.
   - The command prompts for the new password unless `--password-stdin` is given. Check this against `app/cli.py` before documenting it.

## Risks / Trade-offs

- [An existing dev stack keeps an orphaned `graphdb` container and `graphdbdata` volume] → The README upgrade note says to run `docker compose up -d --remove-orphans` and, if wanted, `docker volume rm kg-platform_graphdbdata`. The owner's real endpoint is elsewhere, so only sample data is lost.
- [Developers lose a one-command local GraphDB] → Accepted by the owner. The E2E stack with `KEEP_STACK=1` gives a seeded GraphDB on :7210 when one is needed for tests.
- [The E2E override now carries a full service, not only overrides] → It is still named and used only by `scripts/e2e.sh`. The file's header comment says it adds a test GraphDB.

## Migration Plan

1. Deploy as usual (`git pull && docker compose up -d --build --remove-orphans`). Nothing changes for a server that never used the dev profile.
2. Rollback: revert the commit. The old `--profile dev` works again.
