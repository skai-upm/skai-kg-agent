#!/usr/bin/env bash
# Run the Playwright end-to-end suite against a throwaway compose stack (project "kgp-e2e").
#   scripts/e2e.sh            build, start, seed, test, tear down
#   KEEP_STACK=1 scripts/e2e.sh   leave the stack running afterwards
#   E2E_CHANNEL=chrome scripts/e2e.sh   use an installed Google Chrome instead of Playwright's Chromium
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME=kgp-e2e
export BACKEND_PORT=${E2E_BACKEND_PORT:-8020}
export GRAPHDB_PORT=${E2E_GRAPHDB_PORT:-7210}
export POSTGRES_PASSWORD=e2e-postgres
export SESSION_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
export MCP_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
export SECRETS_ENCRYPTION_KEY=$(python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())")
COMPOSE=(docker compose --profile dev -f docker-compose.yml -f e2e/docker-compose.e2e.yml)

# docker-compose.yml declares env_file: .env; give compose an empty one if there is none (CI).
[ -f .env ] || touch .env

cleanup() {
  if [ -z "${KEEP_STACK:-}" ]; then "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT

"${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
"${COMPOSE[@]}" up -d --build --wait
# The seed script needs httpx: use the project virtualenv if there is one (CI installs httpx itself).
PY=${PYTHON:-python3}
[ -x .venv/bin/python ] && [ -z "${PYTHON:-}" ] && PY=.venv/bin/python
"$PY" -c "import httpx" 2>/dev/null || { echo "httpx is required: pip install httpx (or set PYTHON)" >&2; exit 1; }
"$PY" scripts/seed_dev_graphdb.py --url "http://localhost:${GRAPHDB_PORT}" --only projects,people

cd e2e
[ -d node_modules/@playwright/test ] || npm ci
[ -n "${E2E_CHANNEL:-}" ] || npx playwright install chromium
E2E_BASE_URL="http://localhost:${BACKEND_PORT}" npx playwright test "$@"
