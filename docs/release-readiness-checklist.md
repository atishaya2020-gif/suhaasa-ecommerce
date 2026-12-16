# SVAASA release-readiness checklist

Status meanings: **IMPLEMENTED** exists in the repository; **VERIFIED** was directly exercised with recorded evidence; **NOT VERIFIED** was not empirically exercised; **BLOCKED** prevents release until resolved; **REQUIRES EXTERNAL INFRASTRUCTURE** depends on systems outside this repository.

## Environment configuration

- [ ] **IMPLEMENTED** — Production environment validation exists for secrets, debug, hosts, origins, cookies, database engine, SSL mode, and timeout.
- [ ] **NOT VERIFIED** — Production secret manager injection has been exercised.
- [ ] **BLOCKED** — Actual production environment values are reviewed without exposing secrets.

## Database and migrations

- [ ] **IMPLEMENTED** — Migration inventory and release runbook exist.
- [ ] **IMPLEMENTED** — Read-only `check_release_readiness` command exists.
- [ ] **VERIFIED** — `makemigrations --check --dry-run` reports no model drift.
- [ ] **VERIFIED** — Full SQLite migration rehearsal completes in a disposable database.
- [ ] **NOT VERIFIED** — PostgreSQL migration rehearsal and lock behavior.
- [ ] **REQUIRES EXTERNAL INFRASTRUCTURE** — Verified backup and recovery point.

## Payment lifecycle

- [ ] **IMPLEMENTED** — Payment identity, amount, currency, and captured-state validation.
- [ ] **VERIFIED** — Existing backend payment regression tests pass.
- [ ] **NOT VERIFIED** — Real provider behavior and live credentials.

## Webhook lifecycle and replay safety

- [ ] **IMPLEMENTED** — Signature validation, event uniqueness, claim leases, claim tokens, terminal completion, and stale-handler protection.
- [ ] **VERIFIED** — Existing webhook regression tests pass.
- [ ] **NOT VERIFIED** — Provider-side replay and production alert routing.

## Refund reconciliation

- [ ] **IMPLEMENTED** — Refund idempotency, attempt ownership, terminal-state protection, and reconciliation paths.
- [ ] **VERIFIED** — Existing refund tests pass.
- [ ] **NOT VERIFIED** — Real provider timeout and reconciliation behavior.

## Inventory integrity

- [ ] **IMPLEMENTED** — Transactional reservation/release paths and read-only preflight checks.
- [ ] **VERIFIED** — Inventory and order tests pass.
- [ ] **NOT VERIFIED** — Production inventory invariant monitoring.

## Authentication and access control

- [ ] **IMPLEMENTED** — Endpoint-level authentication and admin authorization in inspected flows.
- [ ] **NOT VERIFIED** — Production admin MFA, throttling, token rotation, and revocation controls.
- [ ] **BLOCKED** — Security owner must approve the current browser token storage architecture before production.

## Health and readiness

- [ ] **IMPLEMENTED** — Independent liveness endpoint.
- [ ] **IMPLEMENTED** — Database-aware read-only readiness endpoint.
- [ ] **VERIFIED** — SQLite liveness/readiness tests pass.
- [ ] **NOT VERIFIED** — Readiness against PostgreSQL and real reverse-proxy probes.

## Static and media persistence

- [ ] **IMPLEMENTED** — Configurable static/media roots and collectstatic documentation.
- [ ] **REQUIRES EXTERNAL INFRASTRUCTURE** — Persistent media storage and backup.
- [ ] **NOT VERIFIED** — Multi-instance static/media serving.

## Backup and restore

- [ ] **BLOCKED** — Automated encrypted backups and retention are not represented in the repository.
- [ ] **BLOCKED** — Restore drill and measured RPO/RTO are not evidenced.
- [ ] **REQUIRES EXTERNAL INFRASTRUCTURE** — PITR/WAL archive and restore target.

## Monitoring and alerting

- [ ] **BLOCKED** — Centralized application logs, metrics, and alert routing are not configured.
- [ ] **NOT VERIFIED** — Alerts for database errors, stuck webhooks, refunds, expiry failures, and inventory anomalies.

## Pending-payment expiry scheduler

- [ ] **IMPLEMENTED** — Expiry management command and uncertainty protection exist.
- [ ] **NOT VERIFIED** — Scheduler execution, overlap policy, and failure alerts.
- [ ] **REQUIRES EXTERNAL INFRASTRUCTURE** — Production scheduler and secure runtime identity.

## HTTPS and trusted proxy

- [ ] **IMPLEMENTED** — HTTPS-related settings and trusted-proxy validation exist.
- [ ] **NOT VERIFIED** — Real TLS termination, proxy headers, HSTS, and certificate rotation.
- [ ] **REQUIRES EXTERNAL INFRASTRUCTURE** — HTTPS ingress and DNS.

## Frontend production build

- [ ] **IMPLEMENTED** — Vite production build and API URL validation exist.
- [ ] **VERIFIED** — Production build completed locally.
- [ ] **NOT VERIFIED** — Production CDN publication and cache invalidation.

## Browser regression tests

- [ ] **VERIFIED** — Disposable Playwright suite has a complete captured final summary for this release candidate.
- [ ] **NOT VERIFIED** — Assistive technology testing and production browser behavior.

## Rollback and incident ownership

- [ ] **IMPLEMENTED** — Migration release runbook distinguishes frontend, backend, migration, and restore rollback.
- [ ] **BLOCKED** — Named release approver, database owner, payment owner, and incident commander are not recorded in the repository.
- [ ] **NOT VERIFIED** — Staging rollback drill.

## Release decision

Production release must remain **BLOCKED** until external backups/restore, monitoring, scheduler, HTTPS, PostgreSQL rehearsal, security approval, and named operational ownership are evidenced.
