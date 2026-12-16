# SVAASA operational monitoring

## Structured logs

The backend emits dependency-free JSON logs to stdout/stderr. Each record includes a UTC timestamp, severity, logger, message, and correlation ID. Requests accept a safe `X-Request-ID` value or receive a generated ID; the response returns the same ID.

Application logs intentionally exclude passwords, JWTs, cookies, authorization headers, payment secrets, raw gateway payloads, and unnecessary customer details. Exception stack traces are retained in process logs for operators, not returned in API responses.

Relevant events include authentication throttling, payment gateway/reconciliation failures, refund gateway failures, webhook failure/completion, pending-payment expiry, uncertain payment outcomes, and expiry failures.

Configure `DJANGO_LOG_LEVEL` in the deployment environment. The process supervisor must capture and retain stdout/stderr using the host's approved log collection mechanism.

## Read-only status

Run from `backend`:

```powershell
python manage.py operational_status
```

The report distinguishes normal pending reservations, manual payment/refund/webhook review, and confirmed negative-inventory problems. It does not change any database records and is safe to repeat.

The existing read-only release preflight remains available:

```powershell
python manage.py check_release_readiness
```

The DB-independent liveness endpoint and DB-aware readiness endpoint remain unchanged:

```text
GET /api/health/
GET /api/ready/
```

Use `/api/ready/` for traffic routing and alert on HTTP 503. Use `/api/health/` only to determine whether the process can answer requests.

## Suggested alerts

Deployment operators should alert on:

- Any `ERROR` event for payment, refund, webhook, inventory, or expiry processing.
- Repeated `pending_payment_expiry_review` events.
- Non-zero manual payment, refund, or webhook counts from `operational_status`.
- Any negative-inventory count.
- `/api/ready/` HTTP 503 responses.
- Missing or delayed expiry command execution.

The repository does not provision a log platform, metrics service, Redis, Celery, or paid monitoring provider. Alert delivery and retention must be configured by the operator.
