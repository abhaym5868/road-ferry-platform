# Deployment, Rollback & Backup Guide (AWS)

> **Important:** No AWS resources are provisioned automatically by this repository. Provision infrastructure explicitly after approval and never commit real credentials, keys, or `.env` files.

## Target Production Topology

- **Compute:** AWS EC2 (Ubuntu 22.04/24.04 LTS) running Docker Engine + Nginx (TLS) + Gunicorn container.
- **Database:** Amazon RDS for MySQL 8.0 (private subnet, automated backups enabled, TLS enforced via `DB_SSL_MODE=REQUIRED`).
- **Private Media:** Amazon S3 bucket with **Block Public Access ON**, server-side encryption (SSE-S3 or KMS), and lifecycle/backup policy.
- **Container Registry:** GitHub Container Registry (`ghcr.io/<owner>/road-ferry-platform`).
- **Deployment Mechanism:** GitHub Actions → AWS IAM OIDC Role → **AWS Systems Manager (`ssm:SendCommand`)**. No SSH port exposed to `0.0.0.0/0` and no static AWS keys stored in GitHub.
- **Observability:** Structured JSON app logs via Docker `awslogs` driver (`/road-ferry/application`) + Nginx logs via CloudWatch Agent (`/road-ferry/nginx`).

## One-Time Environment Setup Checklist

1. **GitHub Environments:**
   - Create `staging` environment with `AWS_DEPLOY_ROLE_ARN`, `EC2_INSTANCE_ID` (secrets) and `AWS_REGION`, `STAGING_APP_URL` (vars).
   - Create `production` environment with the same scoped values plus **Required Reviewers** enabled so every production deploy requires manual approval.
2. **EC2 Host:**
   - Install Docker, Nginx, Certbot, and the Amazon CloudWatch Agent (`deploy/cloudwatch/amazon-cloudwatch-agent.json`).
   - Place repo deployment files (`docker/docker-compose.prod.yml` and `deploy/scripts/deploy_ec2.sh`) at `/opt/road-ferry/`.
   - Create `/etc/road-ferry/staging.env` and `/etc/road-ferry/production.env` (`chmod 600`), populated from AWS Secrets Manager or SSM Parameter Store. Set `STORAGE_BACKEND=s3`, `DJANGO_SETTINGS_MODULE=config.settings.production`, `DJANGO_SECRET_KEY`, `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `AWS_STORAGE_BUCKET_NAME`, `DJANGO_ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS`.
   - Copy `deploy/nginx/road-ferry.conf` to `/etc/nginx/sites-available/`, update `server_name`, obtain TLS cert via Certbot, and reload Nginx.
   - Authenticate EC2 instance to GHCR with a read-only token (`read:packages`) stored securely on host / Secrets Manager.
3. **S3 Bucket Security:**
   - Enable Block Public Access (all 4 settings).
   - Grant the EC2 instance IAM role minimal `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on `arn:aws:s3:::<bucket>/private/*`.
4. **Overdue Follow-up Reminders Schedule:**
   - Configure a cron / systemd timer (or EventBridge → SSM) on EC2 to run hourly:
     ```bash
     docker compose -f /opt/road-ferry/docker/docker-compose.prod.yml exec -T web python manage.py send_overdue_reminders
     ```

## Deploying

1. Merge PR into `develop` → CI runs → GHCR publishes tagged image (`sha-<short>`, `develop`).
2. Run **Deploy Staging** workflow (`workflow_dispatch`) with the verified `sha-<short>` tag.
3. Verify staging smoke checks (`/healthz/`, `/readyz/`, login, lead creation, GPS start/stop, selfie upload).
4. Merge/promote to `main` and tag release `vX.Y.Z`.
5. Run **Deploy Production** workflow with that exact tag → **Approve** in GitHub Environment gate → SSM deploys, migrates, and verifies `/readyz/`.

## Rollback Procedure

1. **Application Rollback (Fast):**
   - Trigger **Deploy Production** workflow with the previous known-good GHCR tag (e.g., `sha-prev123`), **or** run on EC2 via SSM Session Manager:
     ```bash
     cat /var/lib/road-ferry/production_last_good_image
     bash /opt/road-ferry/deploy/scripts/deploy_ec2.sh production ghcr.io/<owner>/road-ferry-platform:<previous-tag>
     ```
   - Verify `curl -fsS http://127.0.0.1:8000/readyz/`.
2. **Database Migration Rollback (Only if breaking schema change occurred):**
   - Prefer forward-compatible migrations. If rollback is unavoidable:
     - Restore from the pre-deploy RDS snapshot (see below), **or** roll back a specific reversible migration using `python manage.py migrate <app> <prev_migration>`.

## Backup & Restore Procedures

### Amazon RDS MySQL 8
- **Automated Backups:** Enable 14–35 day retention window with Multi-AZ in production.
- **Pre-Deploy Snapshot:** Take a manual snapshot before risky migrations:
  ```bash
  aws rds create-db-snapshot --db-instance-identifier road-ferry-prod --db-snapshot-identifier rf-predeploy-$(date +%Y%m%d-%H%M)
  ```
- **Logical Dump (optional off-RDS copy, store encrypted):**
  ```bash
  mysqldump --single-transaction --routines --triggers --ssl-mode=REQUIRED -h <rds-host> -u <user> -p road_ferry | gzip > backup.sql.gz
  ```
- **Restore Test (Quarterly):** Restore latest snapshot to a temporary RDS instance in a private subnet, verify row counts across `rf_users`, `rf_leads`, `rf_rider_sessions`, `rf_rider_locations`, `rf_visits`, then delete the temporary instance.

### Amazon S3 Private Media
- Enable **S3 Versioning** on the private evidence bucket so accidental overwrites or deletes can be recovered.
- Configure a lifecycle rule to expire old non-current versions after your compliance retention window (e.g., 180–365 days).
