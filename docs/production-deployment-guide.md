# SVAASA Production Deployment Guide

This document provides a comprehensive operational guide for deploying the SVAASA e-commerce platform (Django backend + Vite/React storefront and admin application) to a production environment.

## 1. Required Services & Architecture Recommendation

- **Frontend Hosting**: Static asset hosting (e.g., AWS S3 + CloudFront, Vercel, or Netlify). Serves the compiled Vite SPA bundle (`dist/`).
- **Backend Hosting**: Containerized Python/Django application server (e.g., AWS ECS, Render, Fly.io, or DigitalOcean App Platform) running Gunicorn with WSGI (`config.wsgi:application`).
- **Database**: Managed PostgreSQL 15+ instance (e.g., AWS RDS, Supabase, Neon, or DigitalOcean Managed Databases).
- **Static & Media Storage**: 
  - Static files (`staticfiles/`): Collected via `python manage.py collectstatic --noinput` and served via CDN/Reverse Proxy.
  - Media uploads (`media/`): Persistent block storage / object storage (e.g., AWS S3 bucket with secure access policies) configured via Django storage backends.

## 2. Environment Variables

Operators must configure environment variables securely through the hosting platform's secret manager or environment vault. **Never commit secrets to source control.**

### Backend Environment Variables (`backend/.env` or runtime environment)
- `DJANGO_ENV=production`
- `DJANGO_SECRET_KEY=<cryptographically-secure-random-string-at-least-50-chars>`
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS=shop.example.com,admin.shop.example.com`
- `CORS_ALLOWED_ORIGINS=https://shop.example.com`
- `CSRF_TRUSTED_ORIGINS=https://shop.example.com`
- `DB_ENGINE=postgresql`
- `DB_NAME=<database_name>`
- `DB_USER=<database_user>`
- `DB_PASSWORD=<database_password>`
- `DB_HOST=<database_host>`
- `DB_PORT=5432`
- `DB_SSLMODE=require` (or `verify-full` / `verify-ca`)
- `DJANGO_SECURE_COOKIES=True`
- `DJANGO_SECURE_SSL_REDIRECT=True`
- `DJANGO_TRUSTED_PROXY_SSL=True` (if TLS is terminated at a reverse proxy/load balancer)
- `DJANGO_SECURE_HSTS_SECONDS=31536000`
- `RAZORPAY_KEY_ID=<live_or_test_key_id>`
- `RAZORPAY_KEY_SECRET=<live_or_test_key_secret>`
- `RAZORPAY_WEBHOOK_SECRET=<webhook_secret>`
- `SVAASA_ADMIN_OWNER_USERNAME=<owner_username>` (optional bootstrap owner username)

### Frontend Environment Variables (`frontend/.env.production` or build-time env)
- `VITE_API_BASE_URL=https://api.shop.example.com/api`
- `VITE_SVAASA_DEMO_MODE=false`

## 3. Database Provisioning & Migrations

1. Provision PostgreSQL 15+ with SSL mode enabled.
2. Run release readiness check against the target database before applying migrations:
   ```bash
   python manage.py check_release_readiness
   ```
3. Apply database migrations:
   ```bash
   python manage.py migrate
   ```
4. Collect static files:
   ```bash
   python manage.py collectstatic --noinput
   ```

## 4. Owner Account Configuration

- Use `SVAASA_ADMIN_OWNER_USERNAME` to designate the administrative owner account during bootstrap or user provisioning.
- Do not hardcode or commit passwords. Use secure password resets or management commands for admin creation.

## 5. HTTPS, Domain, & Reverse Proxy Configuration

- Terminate TLS (HTTPS) at the load balancer or reverse proxy (e.g., Nginx, Cloudflare, AWS ALB).
- Configure proxy headers (`X-Forwarded-Proto`, `X-Forwarded-For`) and set `DJANGO_TRUSTED_PROXY_SSL=True`.

## 6. Payment Gateway Configuration

- Configure Razorpay API credentials (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`).
- Configure webhook endpoint in Razorpay Dashboard pointing to `https://api.shop.example.com/api/payments/webhook/` with signature verification (`RAZORPAY_WEBHOOK_SECRET`).

## 7. Backup, Recovery, & Periodic Tasks

- Configure automated daily PostgreSQL backups with point-in-time recovery (PITR).
- Configure systemd timer or cron job to run pending payment order expiration every 5 minutes:
  ```bash
  python manage.py expire_pending_payments
  ```

## 8. Smoke Testing & Health Checks

- Liveness probe: `GET /api/health/` (returns HTTP 200 without DB queries).
- Readiness probe: `GET /api/ready/` (returns HTTP 200 with DB status or HTTP 503 if DB is unreachable).
- Verify admin login and core customer storefront workflows.

## 9. Rollback Procedures

- If a deployment fails, revert to the previous container image / frontend bundle tag.
- Roll back database migrations only if explicitly supported by backward-compatible migration design:
  ```bash
  python manage.py migrate <app_name> <previous_migration_number>
  ```
