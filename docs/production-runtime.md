# SVAASA production runtime foundation

This document describes the repository-supported runtime configuration. It does not provision hosting, databases, storage, schedulers, backups, or monitoring.

## Local development

From `backend`:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```

SQLite remains the default local database. The development `runserver` workflow is unchanged.

## Production dependencies and startup

Install the pinned backend requirements in the production runtime. The requirements include the PostgreSQL driver (`psycopg[binary]`) and Gunicorn.

From `backend`, after the environment and database are configured:

```powershell
gunicorn config.wsgi:application --bind ${GUNICORN_BIND} --workers ${GUNICORN_WORKERS} --timeout ${GUNICORN_TIMEOUT} --graceful-timeout 30
```

The process manager or platform must send termination signals, allow graceful shutdown, restart unhealthy processes, and capture stdout/stderr. Structured JSON logs are emitted to stdout/stderr; configure host log collection and retention separately. See `docs/operational-monitoring.md`.

## Production environment contract

Set `DJANGO_ENV=production`, `DJANGO_DEBUG=False`, a unique `DJANGO_SECRET_KEY`, exact `DJANGO_ALLOWED_HOSTS`, exact credentialed `CORS_ALLOWED_ORIGINS`, and exact `CSRF_TRUSTED_ORIGINS`. Set `DJANGO_SECURE_COOKIES=True`. If TLS is terminated by a trusted proxy, configure the proxy assumption explicitly before enabling `DJANGO_SECURE_SSL_REDIRECT`.

Administrative sessions use HttpOnly, SameSite=Lax cookies. The default session age is 14 days; operators may set `DJANGO_SESSION_COOKIE_AGE` and may enable `DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE=True` for stricter administrative session handling. Use HTTPS and do not expose admin credentials in task arguments, logs, or source files. Admin POST login attempts are bounded by the cache-backed application throttle; coordinated limits across workers require a shared protected cache.

For credential rotation and suspected compromise procedures, see `docs/authentication-security.md`. The application does not perform automatic secret rotation or dual-key JWT rollover.

Production PostgreSQL requires `DB_ENGINE=postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` supplied through a secret manager or protected environment, `DB_HOST`, `DB_PORT`, `DB_CONNECT_TIMEOUT`, and an approved `DB_SSLMODE`.

The application validates required PostgreSQL fields and safe port, SSL mode, and timeout values at startup. It does not print credentials.

## Liveness and readiness

- `GET /api/health/` is DB-independent liveness. It confirms Django can answer and does not query the database.
- `GET /api/ready/` is DB-aware readiness. It performs a read-only `SELECT 1`, returning HTTP 200 when the database is reachable and HTTP 503 with a safe dependency status otherwise.

Neither endpoint runs migrations or writes data. A deployment platform should use readiness before routing traffic and alert on readiness failures.

## Pending-payment expiry scheduling

No scheduler is configured by this repository. The deployment owner must install
and monitor an approved scheduler on the same host/environment that runs the
application. The management command remains the source of truth:

```text
python manage.py expire_pending_payments
```

Run it every 5 minutes, or at another reviewed interval shorter than the reservation policy. With the default `PENDING_PAYMENT_RESERVATION_SECONDS=1800`, this bounds normal expiry detection to roughly 35 minutes after order creation (the 30-minute reservation plus the five-minute schedule interval). It reports expired, skipped, uncertain, and failed counts. Uncertain gateway outcomes are retained for reconciliation and are never silently expired.

The command is safe to repeat: each candidate is rechecked under a database transaction and row lock, and already transitioned or released orders are skipped. Do not manually release stock or mark payment state after a failed run. Review the command output and structured logs, resolve infrastructure or reconciliation failures, then retry the same command.

### Linux systemd timer

Create a dedicated service and timer using the deployment's approved user and paths:

```ini
# /etc/systemd/system/svaasa-expire-pending.service
[Unit]
Description=SVAASA pending-payment expiry

[Service]
Type=oneshot
User=svaasa
WorkingDirectory=/srv/svaasa/backend
ExecStart=/srv/svaasa/venv/bin/python manage.py expire_pending_payments
```

```ini
# /etc/systemd/system/svaasa-expire-pending.timer
[Unit]
Description=Run SVAASA pending-payment expiry regularly

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
Unit=svaasa-expire-pending.service
Persistent=true

[Install]
WantedBy=timers.target
```

Enable with the operator-approved change process:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now svaasa-expire-pending.timer
systemctl list-timers svaasa-expire-pending.timer
journalctl -u svaasa-expire-pending.service
```

systemd does not start another instance of a currently running oneshot service. Confirm the service user can access the same environment and database as the web process.

### Windows Task Scheduler

Create one task running every 5 minutes:

```text
Program: C:\path\to\venv\Scripts\python.exe
Arguments: manage.py expire_pending_payments
Start in: C:\path\to\SVAASA\backend
```

Use a service account with access to the protected environment and database. Configure “Do not start a new instance” for overlap handling, capture stdout/stderr through the approved wrapper or task history, and review the task's Last Run Result and output. Do not place secrets in task arguments.

### Failure handling

A non-zero command failure, `failed > 0`, or `uncertain > 0` requires review and alerting by the deployment owner. Confirm the task ran with the same protected environment and database settings as the web process. Use `python manage.py operational_status` and the payment recovery runbook. Never release inventory or mark payment state manually because a scheduled run was delayed.

To verify a successful release after an expired reservation, correlate the command's `expired` count and structured log event with the order's status/payment state and the corresponding inventory adjustment. Use the read-only `operational_status` and `check_release_readiness` commands for broader checks. A missed or failed schedule is an operational incident; it is not evidence that uncertain gateway payments are safe to expire.

## Operational checks

```powershell
python manage.py operational_status
python manage.py check_release_readiness
```

Both commands are read-only. The operational report separates normal pending states, manual reconciliation queues, and confirmed negative inventory. The release readiness command remains the broader preflight check.

## Static and media files

Run `python manage.py collectstatic --noinput` as part of the release artifact process. Static files and mutable media require separate storage and backup policies.

## Deployment prerequisites not provisioned here

Provision and test PostgreSQL backups/PITR, HTTPS, persistent media, static artifact publication, process supervision, log collection, the expiry scheduler, alert delivery, migration/rollback procedures, and approved Razorpay credentials/webhook registration.

Actual PostgreSQL connectivity, scheduler execution on deployment hosts, and production alert delivery remain unverified until authorized infrastructure is available.
