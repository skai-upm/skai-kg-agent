#!/bin/sh
# With arguments, run them (e.g. `docker compose run --rm backend alembic upgrade head` or `kg-admin ...`).
# Without, apply migrations and start the API.
set -e
if [ "$#" -gt 0 ]; then
  exec "$@"
fi
alembic upgrade head
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers
