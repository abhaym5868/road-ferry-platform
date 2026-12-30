# Local Setup Guide

## Option A — Recommended: Docker Compose (Python 3.12 + Django 5.2 + MySQL 8)

### Prerequisites
- Docker Desktop or Docker Engine with Docker Compose v2/v5.
- Note: if your environment provides standalone `docker-compose` instead of `docker compose`, substitute `docker-compose` below.

### Steps

1. Enter the repository root:
   ```bash
   cd road-ferry-platform
   ```
2. Create your local environment file (never commit `.env`):
   ```bash
   cp .env.example .env
   ```
3. Build and start Django + MySQL 8:
   ```bash
   docker compose up --build -d
   ```
4. Check container health:
   ```bash
   docker compose ps
   curl http://localhost:8000/healthz/
   curl http://localhost:8000/readyz/
   ```
5. Create an Admin superuser:
   ```bash
   docker compose exec web python manage.py createsuperuser
   ```
6. Open `http://localhost:8000` in your browser.
   - Admin accounts can create employee accounts under **Employees → Create Employee Account**.
   - Local phone OTP codes are logged to the web container output (and shown in the UI when `DEBUG=True` and `OTP_DEBUG_SHOW_CODE=True`).

### Running Tests & Security Tools in Docker

```bash
docker compose exec web python manage.py test tests
```

Or in a local Python 3.12 virtual environment with `pip install -r requirements-dev.txt`:

```bash
ruff check .
ruff format --check .
bandit -c pyproject.toml -r apps config
pip-audit -r requirements.txt
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test tests
```

## Option B — Bare Python (Quick SQLite Unit Test Run)

If MySQL is not running locally, `config.settings.test` falls back to an isolated in-memory SQLite database when `DB_ENGINE` is not set to `django.db.backends.mysql`:

```bash
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py check
DJANGO_SETTINGS_MODULE=config.settings.test python manage.py test tests
```

> Always verify migrations and tests against **MySQL 8** (via Docker Compose or GitHub Actions CI) before merging.
