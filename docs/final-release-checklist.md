# SVASSA Final Release Checklist

This document outlines the final requirements for deploying the SVASSA platform into a production environment. 

## 1. Engineering Verification
- [x] Security Audit (M4.0.4.14) passed.
- [x] Production Readiness Preparation (M4.0.4.15) passed.
- [x] Full backend regression suite (351+ tests) passed.
- [x] Django `check --deploy` verified (W021/HSTS preload advisory accepted as intentional).

## 2. Infrastructure Requirements
- [ ] **PostgreSQL 15+**: Provisioned and accessible to the backend.
- [ ] **S3-compatible Object Storage**: Configured for static and media files.
- [ ] **Reverse Proxy**: Nginx, ALB, or equivalent (HTTPS termination, SSL redirect, forwarded header handling).
- [ ] **Process Manager**: Systemd or container orchestrator (e.g., Kubernetes, ECS) to manage Gunicorn processes, stdout/stderr logging, and automatic restarts.

## 3. Production Environment Configuration
Required variables must be supplied securely:

| Variable | Description |
| :--- | :--- |
| `DJANGO_ENV` | `production` |
| `DJANGO_SECRET_KEY` | Random high-entropy string (≥50 chars) |
| `DJANGO_DEBUG` | `False` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated production domain(s) |
| `CORS_ALLOWED_ORIGINS` | Comma-separated HTTPS production origin(s) |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS production origin(s) |
| `DB_*` | PostgreSQL connection credentials (host, user, password, db, sslmode) |
| `RAZORPAY_*` | Production credentials (Key ID, Secret, Webhook Secret) |

## 4. Deployment Procedures
1. **Provision Database**: Create PostgreSQL instance and credentials.
2. **Configure Storage**: Ensure static/media bucket accessibility.
3. **Set Environment**: Apply variables in the production secret manager/environment.
4. **Run Migrations**: `python manage.py migrate --noinput`.
5. **Collect Static**: `python manage.py collectstatic --noinput`.
6. **Initialize Owner**: Manually initialize the admin owner account if required (see `SVAASA_ADMIN_OWNER_USERNAME`).
7. **Start Application**: Run Gunicorn with appropriate workers/timeout.

## 5. Pre-launch Smoke Tests
- [ ] `GET /api/health/` returns `200 OK`.
- [ ] `GET /api/ready/` returns `200 OK` (database reachable).
- [ ] `python manage.py check_release_readiness` returns no blockers.

## 6. Maintenance & Operational
- **Backups**: Daily PostgreSQL snapshots, S3 bucket versioning.
- **Pending Payments**: Configure a systemd timer (or cron) to run `python manage.py expire_pending_payments` every 5 minutes.
- **Monitoring**: Alert on `HTTP 503` readiness failures and log error spikes.

## 7. Rollback Plan
1. Revert to the last known-good migration version if necessary.
2. Restore database from pre-migration snapshot.
3. Roll back application code deployment.
