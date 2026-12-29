# Architecture — Road Ferry Platform

Road Ferry is a **single-organization** operations platform (not multi-tenant SaaS).

## System Architecture

```text
Users (Admin Desktop / Rider Mobile Browser)
                    │
                 HTTPS (443)
                    ▼
          Nginx Reverse Proxy (EC2)
      [TLS, HSTS, blocks /private-media/]
                    │
              HTTP (127.0.0.1:8000)
                    ▼
      Gunicorn + Django 5.2 / DRF Container
      [Non-root appuser, multi-stage Python 3.12]
         ├──► Amazon RDS MySQL 8 (TLS required)
         ├──► Amazon S3 (private bucket, signed URLs)
         └──► Amazon CloudWatch Logs (JSON stdout + Nginx logs)
```

## Django App Boundaries

| App | Responsibility |
|---|---|
| `apps.core` | `TimeStampedModel`, RBAC decorators/DRF permissions, JSON logger, CSP/security middleware, rate limiter, health endpoints, `/api/v1/` root router |
| `apps.accounts` | Custom `User` (`email` login, `ADMIN`/`RIDER` role), `RiderProfile`, hashed `PhoneVerificationOTP`, `OrganizationSettings`, login/logout (auto-stops GPS), password reset |
| `apps.clients` | Existing & prospective transportation customer directory with rider ownership scoping |
| `apps.leads` | `Lead`, `LeadNote`, `TransportEnquiry`, `TransportJob`, lead scoping & Won-to-Job conversion |
| `apps.tracking` | `RiderSession`, normalized `RiderLocation` (structured lat/lng/accuracy/timestamp — **no JSON GPS blobs**), Haversine distance & noise filter, live map & route playback APIs |
| `apps.visits` | `Visit`, private `SelfieEvidence` (magic-byte validation, SHA-256 hash), authorized media endpoint, Admin approval |
| `apps.followups` | `FollowUp` scheduling, overdue detection, `send_overdue_reminders` management command |
| `apps.audit` | `AuditEvent` trail and `Notification` center |
| `apps.dashboard` | Role-aware home dashboards (Admin KPIs vs Rider mobile workspace) and Admin reports |

## GPS Tracking Safeguards & Privacy

1. **No Passive Tracking:** `POST /api/v1/tracking/ping/` returns `409 Conflict` unless the rider has an `ACTIVE` `RiderSession` with `consent_granted=True`.
2. **Automatic Stop:** Logging out or going offline immediately marks the active session `COMPLETED`, clears client queued pings, and calls `geolocation.clearWatch()`.
3. **Noise & Data Quality:**
   - **Idempotency:** Unique constraint `(session, client_ping_id)` rejects duplicate pings cleanly.
   - **Accuracy Gate:** Rejects points above `GPS_MAX_ACCURACY_METERS` (default `150m`).
   - **Stale Gate:** Rejects timestamps older than `GPS_STALE_THRESHOLD_SECONDS` (default `120s`) or out-of-order.
   - **Jitter & Teleport Gate:** Rejects tiny jitter (`< 5m`) and unrealistic jumps (`> 160 km/h` or `> 10 km` single hop) from distance accumulation.
4. **Authorization:** Live rider map API is Admin-only; historical route playback permits Admins (all) and Riders (own sessions only).
