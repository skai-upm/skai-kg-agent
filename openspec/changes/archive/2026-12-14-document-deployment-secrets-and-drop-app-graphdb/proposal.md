# Proposal

## Why

While deploying the platform on a server, the owner found two things that got in the way:
- **The GraphDB in `docker-compose.yml`.** It ships with the deployment stack under the `dev` profile, so it is not clear what it is for, and a deployment could start it by mistake.
- **The deployment guide.** It lists the commands that generate the secrets in `.env`, but not what each value does, who creates it, or which credentials go in the admin panel instead. The bootstrap administrator password was also not obvious.

## What Changes

- **BREAKING (development only).** The `graphdb` service and the `graphdbdata` volume are removed from `docker-compose.yml`, along with the `dev` profile. `docker compose --profile dev up` no longer starts a local GraphDB, and `GRAPHDB_PORT` leaves `.env.example`. Local development points to a real GraphDB.
- **End-to-end stack.** The E2E compose override (`e2e/docker-compose.e2e.yml`) now declares its own throwaway GraphDB. `scripts/e2e.sh` and CI keep working without the `dev` profile.
- **Live integration tests.** The opt-in live tests (`GRAPHDB_URL=…`) are documented as running against any test GraphDB, for example the E2E stack's GraphDB (`KEEP_STACK=1`) or a one-off `docker run` of GraphDB seeded with `scripts/seed_dev_graphdb.py`.
- **README deployment guide.** A table explains every `.env` value:
  - what it is for, how to generate it, and whether it may change after the first start;
  - that the owner generates the values on the server, separately from development;
  - that the Claude subscription token and the GraphDB credentials are not in `.env`: they are entered in the admin panel and stored encrypted;
  - how the bootstrap administrator works (there is no default password) and how to reset an administrator password with `kg-admin reset-password`.
- **`.env.example`.** Its generation commands become the same stdlib commands as the README, and it no longer mentions a local GraphDB.
- **Developer docs.** `backend/README.md`, the seed script's docstring and the live-test docstrings no longer refer to `docker compose --profile dev`.

## Capabilities

### New Capabilities
- `platform-deployment`: what the deployment stack contains and starts, and what the deployment documentation must explain about its configuration and secrets.

### Modified Capabilities
(none)

## Impact

- `docker-compose.yml`, `e2e/docker-compose.e2e.yml`, `scripts/e2e.sh`, `.env.example`
- `README.md`, `backend/README.md`, `scripts/seed_dev_graphdb.py` (docstring)
- `backend/tests/integration/test_agent_live.py`, `backend/tests/integration/test_graphdb_live.py` and `mcp-graphdb/tests/integration/test_write_barrier_live.py` (docstrings only)
- CI is unchanged: it runs `scripts/e2e.sh`, which brings its own GraphDB.
- The `graphdb` container of an existing dev stack becomes orphaned. `docker compose up --remove-orphans` removes it, and the `graphdbdata` volume, which holds only sample data, can be deleted by hand.
