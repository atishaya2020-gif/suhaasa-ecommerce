# SVAASA Payment Recovery Runbook

This procedure is for an administrator or developer using mocked/test environments or the authorized Razorpay dashboard. Never paste secrets, raw payloads, or customer payment data into tickets or logs.

## Identify uncertain records

Start with the read-only operational report:

```powershell
python manage.py operational_status
```

This distinguishes normal pending reservations from records requiring manual investigation. It never changes orders, payments, refunds, webhooks, or inventory.

- Payments: inspect local `Payment` records with status `created` or `authorized`, and orders still `pending_payment` with `stock_reserved=True`.
- Refunds: inspect `Refund` records in `processing` or `failed`; a refund without a provider refund ID is not safe to treat as completed.
- Webhooks: inspect `WebhookEvent` records with state `processing` whose `lease_expires_at` is in the past, or state `failed`.

The repository currently provides explicit reconciliation functions for a payment or refund ID. No scheduler or background worker exists. Invoke reconciliation only through an approved administrative/developer procedure using mocked responses in tests before production use.

## Verify with Razorpay

Match all available identifiers before changing local state:

- Local order number and Razorpay order ID
- Razorpay payment ID, when present
- Razorpay refund ID, when present
- Amount in the expected currency
- Refund payment ID against the local payment ID

Interpret provider states as follows:

- `created` or `pending`: outcome is uncertain; keep the reservation.
- `authorized`: payment is authorized but not captured; do not mark the order paid or capture automatically.
- `captured`: only a validated provider response with matching order, payment ID, amount, and currency may place the order.
- `failed`: only a validated provider failure may move an unpaid order through the existing failure path.
- `refunded` / processed refund: require the matching provider refund ID and payment relationship.

If the dashboard cannot establish a unique, matching outcome, stop and retain the local uncertain state.

## Safe recovery

1. Record the operator, timestamp, local IDs, provider IDs, dashboard evidence, and exact provider status.
2. Reconcile the payment or refund using the approved explicit operation.
3. Repeat reconciliation only when necessary; it is designed to be idempotent.
4. For a webhook in expired `processing` or `failed`, resend the same signed event through the normal webhook path or use the approved retry procedure. Do not edit business state directly.
5. Verify order status, payment status, refund status, inventory reservation, and inventory adjustment history after recovery.

Inventory may be released only after a validated failed payment and the existing terminal transition releases it. Never release inventory merely because a payment is old, a browser reported failure, or a provider result is unavailable.

## Escalation

- Administrator: identify the record, gather dashboard evidence, and stop ambiguous operations.
- Developer: run or authorize reconciliation, inspect transaction results, and recover failed webhook processing.
- Provider support: investigate mismatched, duplicated, or ambiguous provider outcomes.

## Never do manually

- Never mark an order paid from a browser response alone.
- Never mark a refund processed without provider confirmation and matching identifiers.
- Never issue a second refund after a timeout without resolving the first request.
- Never release reserved inventory while payment outcome is uncertain.
- Never change `Payment`, `Refund`, `Order`, or `WebhookEvent` rows directly in production to bypass verification.
- Never expose Razorpay credentials, signatures, raw payloads, or personal payment information.
