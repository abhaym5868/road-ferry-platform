#!/usr/bin/env bash
set -euo pipefail

if [[ "${WAIT_FOR_DB:-false}" == "true" ]]; then
  echo "Waiting for MySQL database at ${DB_HOST:-db}:${DB_PORT:-3306}..."
  python - <<'PY'
import os, socket, sys, time
host = os.environ.get("DB_HOST", "db")
port = int(os.environ.get("DB_PORT", "3306"))
deadline = time.time() + int(os.environ.get("DB_WAIT_TIMEOUT", "60"))
while True:
    try:
        with socket.create_connection((host, port), timeout=2):
            print("Database port is reachable.")
            break
    except OSError:
        if time.time() > deadline:
            print("Timed out waiting for database.", file=sys.stderr)
            sys.exit(1)
        time.sleep(1)
PY
fi

if [[ "${RUN_MIGRATIONS:-false}" == "true" ]]; then
  echo "Applying database migrations..."
  python manage.py migrate --noinput
fi

if [[ "${RUN_COLLECTSTATIC:-false}" == "true" ]]; then
  echo "Collecting static files..."
  python manage.py collectstatic --noinput
fi

exec "$@"
