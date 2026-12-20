from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from orders.models import Order
from orders.services import _transition_locked_order

from .models import Payment, Refund
from django.conf import settings

from .payloads import sanitize_payment_payload
from .views import _paged_items, amount_in_paise, client


UNCERTAIN_PAYMENT_STATUSES = {"created", "authorized", "pending", "unknown"}


def _payment_attempt(gateway, payment):
    if payment.gateway_payment_id:
        return gateway.payment.fetch(payment.gateway_payment_id, timeout=settings.RAZORPAY_REQUEST_TIMEOUT)
    items = _paged_items(lambda skip: gateway.order.payments(
        payment.gateway_order_id, {"count": 100, "skip": skip}, timeout=settings.RAZORPAY_REQUEST_TIMEOUT
    ))
    matching = [
        item for item in items
        if isinstance(item, dict) and item.get("order_id") == payment.gateway_order_id
    ]
    if len(matching) != 1:
        return None
    return matching[0]


def _validate_payment_result(payment, remote):
    if not isinstance(remote, dict):
        return None, "Provider payment response is invalid."
    remote_order_id = str(remote.get("order_id", "")).strip()
    remote_payment_id = str(remote.get("id", "")).strip()
    if remote_order_id != payment.gateway_order_id:
        return None, "Provider payment belongs to a different gateway order."
    if not remote_payment_id:
        return None, "Provider payment identifier is missing."
    if remote.get("currency") != payment.currency:
        return None, "Provider payment currency does not match."
    try:
        if int(remote.get("amount")) != amount_in_paise(payment.amount):
            return None, "Provider payment amount does not match."
    except (TypeError, ValueError, InvalidOperation):
        return None, "Provider payment amount is invalid."
    if payment.gateway_payment_id and payment.gateway_payment_id != remote_payment_id:
        return None, "Provider payment identifier does not match the local payment."
    return remote, None


def _apply_payment_result(payment_id, remote):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related("order").get(pk=payment_id)
        if payment.order.is_demo_order:
            return {"state": "ignored", "detail": "Demonstration orders do not enter payment reconciliation."}
        remote, error = _validate_payment_result(payment, remote)
        if error:
            return {"state": "reconciliation_required", "detail": error}
        remote_status = str(remote.get("status", "")).lower()
        order = Order.objects.select_for_update().get(pk=payment.order_id)

        # A response fetched before a newer webhook or verification result must
        # not regress a terminal local state. Only another confirmed capture is
        # safe to apply idempotently once the order is paid.
        if (order.payment_status == "paid" or payment.status in {"captured", "refunded"}) and remote_status != "captured":
            return {"state": "stale", "provider_status": remote_status or "unknown"}

        payment.gateway_payment_id = str(remote["id"])
        payment.raw_response = sanitize_payment_payload(remote, event="reconciliation")

        if remote_status in {"created", "pending", "unknown"}:
            payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])
            return {"state": "uncertain", "provider_status": remote_status}
        if remote_status == "authorized":
            payment.status = "authorized"
            payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])
            return {"state": "authorized", "provider_status": remote_status}
        if remote_status == "failed":
            if order.payment_status == "paid" or payment.status in {"captured", "refunded"}:
                payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])
                return {"state": "stale", "provider_status": remote_status}
            payment.status = "failed"
            if order.status not in {"cancelled", "expired"}:
                _transition_locked_order(order, "cancelled", note="Payment failure confirmed during reconciliation.")
            payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])
            return {"state": "failed", "provider_status": remote_status}
        if remote_status != "captured":
            payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])
            return {"state": "uncertain", "provider_status": remote_status or "unknown"}

        if order.payment_status == "paid" and payment.status == "captured":
            payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])
            return {"state": "captured", "idempotent": True}
        if not order.stock_reserved:
            return {"state": "reconciliation_required", "detail": "Captured payment has no active inventory reservation."}
        payment.status = "captured"
        payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])
        _transition_locked_order(order, "placed", note="Payment capture confirmed during reconciliation.")
        order.payment_status = "paid"
        order.stock_reserved = False
        order.save(update_fields=["payment_status", "stock_reserved", "updated_at"])
        if order.session_id:
            order.session.cart_items.all().delete()
        return {"state": "captured", "idempotent": False}


def reconcile_payment(payment_id):
    payment = Payment.objects.select_related("order").get(pk=payment_id)
    gateway = client()
    if not gateway:
        raise ValidationError("Razorpay is not configured.")
    try:
        remote = _payment_attempt(gateway, payment)
    except Exception as exc:
        return {"state": "uncertain", "detail": "Provider payment status could not be established."}
    if remote is None:
        return {"state": "uncertain", "detail": "No unique provider payment attempt could be identified."}
    return _apply_payment_result(payment_id, remote)


def reconcile_refund(refund_id):
    from .refunds import sync_razorpay_refund
    return sync_razorpay_refund(refund_id)
