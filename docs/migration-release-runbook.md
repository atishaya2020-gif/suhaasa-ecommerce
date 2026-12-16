# SVAASA migration release runbook

This runbook is for controlled staging and production release preparation. It does not authorize applying migrations to a production or normal development database.

## Pre-migration gate

- [ ] Confirm a recent verified backup and recovery point. **REQUIRES EXTERNAL INFRASTRUCTURE**
- [ ] Record the application release version and Git revision.
- [ ] Inspect the migration graph and confirm there are no conflicts or missing dependencies.
- [ ] Run `python manage.py makemigrations --check --dry-run`.
- [ ] Run `python manage.py check_release_readiness` against the target database.
- [ ] Review all `RunPython`, index, constraint, and large-table operations.
- [ ] Confirm the staging database uses the intended PostgreSQL version and settings.
- [ ] Confirm an approved maintenance/release window and rollback owner.

A non-zero readiness result is a release blocker until reviewed. Warnings caused by pending migrations must be understood rather than silenced.

## Staging rehearsal

1. Create a fresh disposable database or isolated database instance.
2. Keep the normal development database untouched.
3. Apply the complete migration graph only to the disposable database:

   ```powershell
   python manage.py migrate
   ```

4. Confirm `python manage.py showmigrations` reports every application migration applied.
5. Run `python manage.py check` and `python manage.py makemigrations --check --dry-run`.
6. Run the focused migration/readiness tests and relevant order, payment, refund, webhook, and inventory tests.
7. Verify the resulting schema contains the checkout idempotency constraint, non-empty refund identifier constraint, webhook event table, claim fields, refund attempt fields, and reconciled inventory indexes.
8. Exercise application startup and `/api/health/` plus `/api/ready/` against the disposable database.
9. Record migration duration, lock observations, warnings, and any PostgreSQL-specific differences.
10. Destroy the disposable database only after evidence is captured.

SQLite rehearsal validates migration graph mechanics only. It does not establish PostgreSQL lock, index, transaction, or concurrency compatibility.

## Production release

Production requires explicit approval. Before applying anything:

- Confirm the verified backup and recovery point.
- Confirm the exact release artifact and migration plan.
- Confirm readiness output has no unresolved blockers.
- Confirm monitoring and alert routing are active.
- Run migrations as a controlled one-time release step, not concurrently from every application worker.
- Observe migration duration, database locks, errors, and connection health.
- Start or route traffic to an application version compatible with the resulting schema.
- Verify liveness and database readiness.
- Smoke-test non-destructive order/payment/webhook/refund paths using approved test procedures.
- Monitor payment state transitions, webhook processing age, refunds, inventory, HTTP 5xx, and database errors.

## Rollback strategy

### Frontend rollback

Frontend artifacts can normally be rolled back independently by restoring the previous static artifact and cache version, provided the API contract remains compatible.

### Backend code rollback

Roll back application code only when the current database schema remains compatible with the previous code. Expand/contract changes should preserve this compatibility during the transition.

### Reversible migration

A reversible migration may be reversed only after reviewing its reverse operation, data impact, lock behavior, and whether newer code has written data that depends on it. Execute reversal as an explicitly approved database change.

### Irreversible or data-affecting migration

Do not blindly reverse migrations containing destructive, data-transforming, or irreversible operations. Stop traffic or isolate the affected operation, preserve evidence, and use the incident decision process.

### Restoration from backup

If schema rollback is unsafe, restore a tested backup/PITR point into an isolated database first. Validate migration state, orders, payments, refunds, webhooks, inventory, and provider reconciliation before any promotion. Restoration can lose transactions after the recovery point and must be approved by the incident owner.

## Expand/contract principle

For changes that must coexist with old and new application versions:

1. Expand: add nullable/additive schema elements and deploy code that can read both forms.
2. Backfill or migrate data in a controlled, observable operation.
3. Switch reads/writes after compatibility is demonstrated.
4. Contract: remove old fields or constraints only after older code is retired and recovery evidence exists.

Never combine an incompatible schema removal with an uncoordinated rolling application deployment.

## Current migration-specific notes

- `orders.0006_order_checkout_idempotency_key` adds a field and a conditional unique constraint. Preflight duplicate checks are required; constraint creation may lock the orders table.
- `orders.0007_alter_order_status` changes the status field definition and depends on `0006`; review existing status values before release.
- `payments.0003_webhookevent` creates the webhook event table and unique provider event identifier.
- `payments.0004_refund_attempt_token` and `0005_refund_attempt_version` are additive refund ownership fields.
- `products.0003_reconcile_inventory_indexes` contains backend-specific index reconciliation. Rehearse it on disposable PostgreSQL; its SQLite branch drops and recreates indexes.
- `payments.0003_refund_idempotency_key` contains a data migration that populates keys before enforcing uniqueness.

## Evidence boundary

A successful SQLite rehearsal, Django check, or test suite does not certify PostgreSQL production readiness, backup recovery, deployment safety, or provider behavior.
