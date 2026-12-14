# Tasks

## 1. Take GraphDB out of the deployment stack and give it to the E2E stack

- [x] 1.1 Remove the `graphdb` service, the `graphdbdata` volume and the `--profile dev` header comment from `docker-compose.yml`. Verify that `docker compose config --services` and `docker compose --profile '*' config --services` both list only postgres, backend and mcp-graphdb.
- [x] 1.2 Add a `graphdb` service to `e2e/docker-compose.e2e.yml` (same image, `egress` network, port `${GRAPHDB_PORT:-7210}:7200`, no named volume) and update its header comment. Verify that `docker compose -f docker-compose.yml -f e2e/docker-compose.e2e.yml config --services` lists graphdb.
- [x] 1.3 Drop `--profile dev` from `scripts/e2e.sh`. Verify that `E2E_CHANNEL=chrome scripts/e2e.sh` passes the full journey (16/16) and leaves no `kgp-e2e` containers behind.

## 2. Configuration and documentation

- [x] 2.1 Update `.env.example`. Verify that a Fernet key generated with the documented command passes the backend's settings validation.
  - Use the same stdlib generation commands as the README, including `POSTGRES_PASSWORD`.
  - Point to the README for what each value does.
  - Remove `GRAPHDB_PORT`.
- [x] 2.2 README deployment step 1: add a table with each `.env` value: purpose, how to generate it, and what happens if it changes or is lost. Cover the secrets, `BOOTSTRAP_ADMIN_*`, `COOKIE_SECURE`, `PUBLIC_BASE_URL` and `BACKEND_PORT`. Then state:
  - the owner generates the values on the server, separately from development;
  - the Claude token and the GraphDB credentials go in the admin panel, encrypted, never in `.env`.
- [x] 2.3 README deployment step 2: state that there is no default administrator password, that sign-in uses the bootstrap values, and document `kg-admin reset-password`. Check the command's arguments against `backend/app/cli.py`.
- [x] 2.4 README "Local development", "Upgrading" and tests notes:
  - development points to a real GraphDB, and there is no dev profile any more;
  - removing the orphaned `graphdb` container and volume;
  - running the live tests against the E2E stack's GraphDB (`KEEP_STACK=1`, seed `--url http://localhost:7210`).
- [x] 2.5 Remove every `--profile dev` reference from `backend/README.md`, the docstring of `scripts/seed_dev_graphdb.py`, and the docstrings of `backend/tests/integration/test_agent_live.py`, `backend/tests/integration/test_graphdb_live.py` and `mcp-graphdb/tests/integration/test_write_barrier_live.py`. Verify that `grep -rn "profile dev"` outside `openspec/` returns nothing.

## 3. Integration checks

- [x] 3.1 Verify that the backend (`pytest -q`), the MCP server (`pytest -q`) and the frontend (`npm test`) suites still pass, and that `openspec validate document-deployment-secrets-and-drop-app-graphdb --strict` passes.
