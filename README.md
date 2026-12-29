# Road Ferry Platform

Single-organization transportation operations web application built with **Python 3.12**, **Django 5.2 LTS**, **Django REST Framework**, **MySQL 8**, **Bootstrap 5**, and **Leaflet / OpenStreetMap**.

## Core Capabilities

- **Roles & Access Control:** `Admin` (organization-wide visibility and operations) and `Rider` (field operations with restricted record visibility).
- **Authentication & Security:** Email/password sign-in, rate-limited login & OTP requests, hashed phone verification OTPs, password reset, CSRF protection, secure cookie/HTTPS settings, private media streaming, and immutable-by-convention audit logs.
- **Clients, Leads, Enquiries & Jobs:** Existing/prospective client directory, lead creation by **both** Admin and Rider, structured transport enquiries (pickup, destination, goods, vehicle, load quantity, requested date, recurring rules, special instructions), notes, and Admin conversion of Won leads into Transport Jobs.
- **Active-Session-Only GPS Tracking:** Explicit consent required before going online; GPS collection stops immediately on offline or logout; server-side active-session enforcement, duplicate-ping idempotency (`client_ping_id`), accuracy/stale/speed-jump noise safeguards, Haversine distance estimation, Admin live rider map, and historical route playback.
- **Field Visits & Selfie Evidence:** Upload/capture selfies validated by magic bytes, MIME type, size, and SHA-256 hash; optional GPS tag; private storage (S3 pre-signed URLs in production, authorized view streaming locally); Admin approve/reject workflow with notifications.
- **Follow-ups & KPIs:** Scheduled follow-ups, overdue reminder command (`send_overdue_reminders`), Admin dashboard, reports, and audit trail.

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Local Setup Guide](docs/setup.md)
- [AWS Deployment, Rollback & Backup Guide](docs/deployment.md)

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Edit .env with local development values (never commit .env)
docker compose up --build
```

Then in another terminal:

```bash
docker compose exec web python manage.py createsuperuser
```

Open `http://localhost:8000` (health probes: `/healthz/` and `/readyz/`).

## Branch Workflow

- `main` — production-ready releases (protected, requires PR + passing CI + manual approval for deploy).
- `develop` — active integration branch (deploys to staging).
- `feature/<name>` — short-lived branches opened via PR into `develop`.

## Running Checks & Tests

```bash
ruff check .
ruff format --check .
bandit -c pyproject.toml -r apps config
pip-audit -r requirements.txt
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test tests
```
