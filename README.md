# Road Ferry Field Operations

Single-organization employee field-work platform built with **Python 3.12**, **Django 5.2 LTS**, **Django REST Framework**, **MySQL 8**, **Bootstrap 5**, and **MapLibre / OpenStreetMap**.

## Core Capabilities

- **Roles & Access Control:** `Admin` (organization-wide assignment, employee, and tracking visibility) and `Employee` (restricted field-work workspace).
- **Organization & Assignment Management:** Maintain organization profiles and contacts; create field assignments with a scheduled date, owner, priority, status, and notes; employees see only records they are allowed to access.
- **Employee Accounts:** Admin-managed employee records with unique IDs, login credentials, and active/inactive controls.
- **Active-Session GPS Tracking:** Employees explicitly consent before going live; tracking stops on offline or logout. The server enforces active sessions, idempotent pings, GPS accuracy/stale/speed safeguards, and route playback. Admins can view live employee locations and history.
- **Field Visits & Location Evidence:** Record marketing, industry, and follow-up visits with notes and optional GPS evidence. Admin review screens display the exact visit marker and provide a Google Maps handoff.
- **Audit & Retention:** User actions are auditable. GPS route and audit data are not automatically purged by the application and remain available for at least 30 days unless an authorized operator deletes them.

The responsive employee web app is installable on iOS and Android from the browser. Background GPS is limited by mobile browsers; a native client is needed if tracking must continue while the app is backgrounded or the phone is locked.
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

Open `http://localhost:8000` (health probes: `/healthz/` and `/readyz/`). The responsive web app can be used from mobile browsers.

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
