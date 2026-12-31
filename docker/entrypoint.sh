#!/usr/bin/env bash
set -euo pipefail

if [[ "${WAIT_FOR_DB:-false}" == "true" ]]; then
  echo "Waiting for the configured database..."
  python - <<'PY'
import os, socket, sys, time
host = os.environ.get("DB_HOST", "db")
default_port = "5432" if os.environ.get("DB_ENGINE") == "django.db.backends.postgresql" else "3306"
port = int(os.environ.get("DB_PORT", default_port))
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

if [[ "${BOOTSTRAP_SUPERUSER:-false}" == "true" ]]; then
  echo "Checking bootstrap superuser configuration..."
  python - <<'PY'
import os
import django

django.setup()
from django.contrib.auth import get_user_model

email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip().lower()
password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
full_name = os.environ.get("DJANGO_SUPERUSER_FULL_NAME", "Preview Admin").strip() or "Preview Admin"
phone = os.environ.get("DJANGO_SUPERUSER_PHONE", "+919900000000").strip() or "+919900000000"

if not email or not password:
    print("Skipping bootstrap superuser: DJANGO_SUPERUSER_EMAIL or DJANGO_SUPERUSER_PASSWORD not set.")
else:
    User = get_user_model()
    if User.objects.filter(email=email).exists():
        print(f"Bootstrap superuser already exists for {email}; skipping.")
    else:
        User.objects.create_superuser(
            email=email,
            password=password,
            full_name=full_name,
            phone=phone,
        )
        print(f"Created bootstrap superuser for {email}.")
PY
fi

exec "$@"
