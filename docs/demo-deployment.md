# SVAASA temporary employer demo

This document prepares, but does not authorize or execute, a public deployment.

## Required separation

- Frontend and API must use separate approved services and HTTPS URLs.
- API environment: `DJANGO_ENV=demo`, `SVAASA_DEMO_MODE=True`.
- Frontend build environment: `VITE_API_BASE_URL=<approved HTTPS API URL>`, `VITE_SVAASA_DEMO_MODE=true`.
- Never use the normal development database, production database, Razorpay credentials, or production domain for the demo.
- Use a disposable PostgreSQL database, apply migrations, and load only clearly illustrative catalog data.
- Do not create Razorpay orders, payment rows, fake paid records, or refund records for demo orders.

## Provider combination to approve

Recommended free-tier shape for review: a static frontend host plus a Python web-service host and managed PostgreSQL on the same approved provider, if its current free-tier limits meet the expected demo duration. Render advertises free static sites, web services, and PostgreSQL, but current sleep, quota, storage, and retention limits must be checked at approval time. This is a recommendation only; no account, project, database, or deployment has been created.

Persistent product media must use an approved object-storage/CDN service or be excluded from the demo dataset. Do not rely on an ephemeral application filesystem for uploaded media.

## Approval gate

Before any deployment action, explicitly approve:

1. provider combination and region;
2. temporary demo hostname and DNS ownership;
3. disposable database and seed data;
4. environment values, CORS/CSRF origins, secure cookies, and HTTPS proxy settings;
5. deployment action and rollback/teardown owner.

After approval, run migrations and readiness checks against the demo services only. Do not contact Razorpay or enable payment processing as part of this demo.
