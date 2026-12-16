# SVAASA authentication security

## Current architecture

The API uses Django REST Framework with SimpleJWT. Customer login and registration previously returned both access and refresh JWTs in JSON, while the frontend persisted both in `localStorage`. Customer requests used the access token in an `Authorization` header. Guest-cart identity remains a separate local-storage token and is intentionally preserved across authentication transitions.

The current implementation does not provide a password-reset workflow. Account recovery must therefore be handled through an approved support procedure; staff must never request or record a customer's password.

## Current implementation

- Access JWT lifetime is configurable through `JWT_ACCESS_MINUTES`, defaulting to 10 minutes.
- Refresh JWT lifetime is configurable through `JWT_REFRESH_DAYS`, defaulting to 7 days.
- Refresh tokens rotate and are blacklisted after rotation.
- Login and registration set the refresh token in an HttpOnly cookie scoped to `/api/auth/`; the refresh token is no longer returned in the JSON body.
- The frontend keeps the short-lived access token in memory only.
- The frontend uses one shared refresh promise so concurrent 401 responses do not create uncontrolled refresh storms.
- Invalid refresh sessions clear the in-memory access token and leave the guest-cart token untouched.
- Logout calls the API, blacklists the presented refresh token when valid, clears the refresh cookie, and clears the in-memory access token.
- Login, registration, and refresh use configurable DRF anonymous throttles.
- Registration applies Django's configured password validators, including minimum length, common-password, numeric-password, and user-attribute similarity checks.
- Login returns the same generic authentication error for unknown, invalid, and inactive accounts.
- Administrative POST login attempts are bounded by the cache-backed `AdminLoginThrottleMiddleware` (10 attempts per source address per 60 seconds by default).
- Administrative session cookies use HttpOnly, SameSite=Lax cookies with a configurable session age; operators may set `DJANGO_SESSION_COOKIE_AGE` and `DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE`.

## CSRF and cookies

Cookie-authenticated state-changing authentication endpoints are protected by Django CSRF middleware. The frontend obtains the CSRF cookie through the existing analytics CSRF bootstrap endpoint and sends `X-CSRFToken` for login, registration, refresh, and logout.

Refresh cookies use HttpOnly, SameSite=Lax, and the configured secure-cookie setting. Production must enable secure cookies and use exact CORS/CSRF origins.

## Credential rotation and compromise recovery

Never rotate credentials by editing tracked files or by printing secret values. Use the deployment secret manager or protected environment configuration.

### Django `SECRET_KEY`

1. Prepare a new high-entropy key in the deployment secret manager.
2. Schedule a controlled maintenance window because Django signing values and session signatures depend on this key.
3. Change the value in the deployment environment and restart all application workers.
4. Expect existing Django sessions and signed values to become invalid; require administrative users to sign in again.
5. Confirm `/api/health/`, `/api/ready/`, admin login, and the application error logs after rotation.

The repository does not implement dual-key validation. Do not rotate the key casually, and do not invalidate it as part of this batch.

### JWT signing keys

SimpleJWT currently derives signing from Django configuration and uses the configured `SECRET_KEY` unless a separate signing key is explicitly introduced. A future independent JWT-key rotation requires a planned overlap period, key identifier/version handling, and coordinated invalidation policy. Do not change `SIMPLE_JWT["SIGNING_KEY"]` without an explicit migration and session-impact plan.

### Razorpay credentials

1. Create replacement credentials through the authorized Razorpay operator workflow.
2. Update protected deployment environment values, never source files or command-line arguments.
3. Restart the application workers through the approved deployment process.
4. Confirm webhook signature configuration and payment recovery procedures using mocked or provider-approved validation only.
5. Revoke the old credentials only after the replacement is confirmed and the incident/change record is complete.

### Suspected compromise

Immediately restrict access to the affected secret manager entry, preserve security logs, notify the incident owner, and rotate the affected Django, JWT, or Razorpay credential according to the procedures above. Review active sessions and provider activity. Do not paste tokens, cookies, passwords, authorization headers, or raw payment payloads into tickets or logs.

## Custom Orders Admin safeguards

The SVAASA Orders Admin remains Django Admin-based with the custom Orders interface preserved. State-changing order actions use POST plus Django CSRF protection, require staff change permission, validate the expected current status, enforce allowed lifecycle transitions, and record the acting user in `OrderStatusHistory`. Payment status remains read-only in the order form. Django's admin session and logout handling remain in use; the deployment should use HTTPS, secure cookies, exact hosts/origins, and an approved shared cache when multiple workers require coordinated login throttling.

## Limitations

The access token is still sent as a bearer token and is held in JavaScript memory while the page is open. This reduces persistent token exposure but does not eliminate XSS risk during an active page session.

DRF throttling uses the configured Django cache. The local default cache is not sufficient for coordinated limits across multiple production workers or instances. Production requires a shared, protected cache or an equivalent external rate-limit control; Redis/Celery were not added by this batch.

Real browser multi-tab behavior, production proxy cookie behavior, distributed throttling, and provider infrastructure remain NOT VERIFIED.
