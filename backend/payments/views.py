import hmac
import hashlib
import json
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import uuid

import razorpay
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

import logging

from orders.models import Order
from orders.services import _transition_locked_order
from .models import Payment, WebhookEvent
from .payloads import sanitize_payment_payload


logger = logging.getLogger(__name__)


def client():
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        return None
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def owned_order(request, order_number):
    if not request.user.is_authenticated:
        return None
    return Order.objects.filter(order_number=order_number, user=request.user).first()


def amount_in_paise(amount):
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def gateway_payment_matches(payment, remote_payment, *, expected_payment_id=None):
    if expected_payment_id and remote_payment.get("id") != expected_payment_id:
        return False
    if remote_payment.get("order_id") != payment.gateway_order_id:
        return False
    if str(remote_payment.get("status", "")).lower() != "captured":
        return False
    if remote_payment.get("currency") != payment.currency:
        return False
    try:
        return int(remote_payment.get("amount")) == amount_in_paise(payment.amount)
    except (TypeError, ValueError, InvalidOperation):
        return False


def payment_response(payment, order):
    return {
        "key_id": settings.RAZORPAY_KEY_ID,
        "gateway_order_id": payment.gateway_order_id,
        "amount": amount_in_paise(payment.amount),
        "currency": payment.currency,
        "order_number": order.order_number,
        "name": order.full_name,
        "email": order.email,
        "phone": order.phone,
    }


WEBHOOK_LEASE_SECONDS = 120

PAYMENT_FINANCIAL_EVENTS = frozenset({
    "payment.captured",
    "order.paid",
    "payment.failed",
})
PAYMENT_BOOKKEEPING_EVENTS = frozenset({
    "payment.authorized",
    "payment.pending",
})
REFUND_FINANCIAL_EVENTS = frozenset({
    "refund.created",
    "refund.processed",
    "refund.failed",
})
REFUND_BOOKKEEPING_EVENTS = frozenset({
    "refund.speed_changed",
})


def _webhook_entity(payload, resource):
    payload_data = payload.get("payload")
    if not isinstance(payload_data, dict):
        return None
    resource_data = payload_data.get(resource)
    if not isinstance(resource_data, dict):
        return None
    entity = resource_data.get("entity")
    return entity if isinstance(entity, dict) else None


def _payment_webhook_validation_error(event, entity):
    if entity is None:
        return "Payment webhook entity is missing or invalid."
    required = ("id", "order_id", "amount", "currency", "status")
    if any(entity.get(field) in (None, "") for field in required):
        return "Payment webhook entity is incomplete."
    expected_status = "failed" if event == "payment.failed" else "captured"
    if str(entity.get("status", "")).lower() != expected_status:
        return "Payment webhook status does not match the event."
    return None


def _refund_webhook_validation_error(event, entity):
    if entity is None:
        return "Refund webhook entity is missing or invalid."
    required = ("id", "payment_id", "amount", "currency", "status")
    if any(entity.get(field) in (None, "") for field in required):
        return "Refund webhook entity is incomplete."
    expected_statuses = {
        "refund.created": {"created", "pending", "processed"},
        "refund.processed": {"processed"},
        "refund.failed": {"failed"},
    }
    if str(entity.get("status", "")).lower() not in expected_statuses[event]:
        return "Refund webhook status does not match the event."
    return None


def _claim_webhook_event(event_id, event, *, now=None):
    """Claim and return a generation token; None means duplicate."""
    now = now or timezone.now()
    lease_expires_at = now + timedelta(seconds=WEBHOOK_LEASE_SECONDS)
    claim_token = uuid.uuid4().hex
    with transaction.atomic():
        webhook_event, created = WebhookEvent.objects.get_or_create(
            event_id=event_id,
            defaults={
                "event": event,
                "state": "processing",
                "lease_expires_at": lease_expires_at,
                "claim_token": claim_token,
            },
        )
        if created:
            return claim_token
        webhook_event = WebhookEvent.objects.select_for_update().get(pk=webhook_event.pk)
        if webhook_event.processed_at:
            return False
        if webhook_event.state == "processing" and webhook_event.lease_expires_at and webhook_event.lease_expires_at > now:
            return None
        webhook_event.state = "processing"
        webhook_event.event = event
        webhook_event.lease_expires_at = lease_expires_at
        webhook_event.claim_token = claim_token
        webhook_event.save(update_fields=["state", "event", "lease_expires_at", "claim_token", "updated_at"])
        return claim_token


def _fail_webhook_event(event_id, claim_token):
    updated = WebhookEvent.objects.filter(
        event_id=event_id, claim_token=claim_token, processed_at__isnull=True, state="processing"
    ).update(state="failed", lease_expires_at=None, updated_at=timezone.now())
    if updated:
        logger.error("Webhook processing failed", extra={"event": "webhook_failed", "webhook_state": "failed"})
    return updated


def _complete_webhook_event(event_id, claim_token):
    updated = WebhookEvent.objects.filter(
        event_id=event_id, claim_token=claim_token, processed_at__isnull=True, state="processing"
    ).update(
        processed_at=timezone.now(), state="processed", lease_expires_at=None, updated_at=timezone.now()
    )
    if updated:
        logger.info("Webhook processing completed", extra={"event": "webhook_processed", "webhook_state": "processed"})
    return updated


def reconciliation_response(detail="Payment order requires reconciliation."):
    return Response(
        {"detail": detail, "status": "reconciliation_required"},
        status=status.HTTP_409_CONFLICT,
    )


def _paged_items(fetch_page):
    items = []
    skip = 0
    while True:
        response = fetch_page(skip)
        if not isinstance(response, dict) or not isinstance(response.get("items", []), list):
            raise ValueError("Invalid gateway collection response")
        page = response["items"]
        items.extend(page)
        count = response.get("count")
        if count is None:
            return items
        try:
            total = int(count)
        except (TypeError, ValueError):
            raise ValueError("Invalid gateway collection count")
        if not page or len(items) >= total:
            return items
        skip += len(page)


def remote_order_payments(gateway, remote_order_id):
    return _paged_items(lambda skip: gateway.order.payments(
        remote_order_id, {"count": 100, "skip": skip}, timeout=settings.RAZORPAY_REQUEST_TIMEOUT
    ))


def validate_remote_order(gateway, remote, order, expected_amount_paise):
    if not isinstance(remote, dict):
        return None, "Invalid gateway order response."
    remote_id = str(remote.get("id", "")).strip()
    notes = remote.get("notes") or {}
    if not remote_id or remote.get("receipt") != order.order_number:
        return None, "Gateway order receipt does not match the local order."
    if notes.get("suhaasa_order_number") != order.order_number:
        return None, "Gateway order association does not match the local order."
    try:
        remote_amount = int(remote.get("amount"))
    except (TypeError, ValueError):
        return None, "Gateway order amount is invalid."
    if remote_amount != expected_amount_paise or remote.get("currency") != "INR":
        return None, "Gateway order amount or currency does not match the local order."
    remote_status = str(remote.get("status", "")).lower()
    if remote_status not in {"created", "attempted"}:
        return None, "Gateway order status requires reconciliation."
    try:
        payments = remote_order_payments(gateway, remote_id)
    except Exception:
        return None, "Gateway payment attempts could not be reconciled."
    attempt_statuses = [str(item.get("status", "")).lower() for item in payments]
    if any(item not in {"failed"} for item in attempt_statuses):
        return None, "Gateway order has an associated payment attempt requiring reconciliation."
    if remote_status == "attempted" and not payments:
        return None, "Gateway order attempt history is incomplete."
    return remote, None


def find_remote_order(gateway, order):
    items = _paged_items(lambda skip: gateway.order.all(
        {"receipt": order.order_number, "count": 100, "skip": skip},
        timeout=settings.RAZORPAY_REQUEST_TIMEOUT,
    ))
    matching_items = [item for item in items if isinstance(item, dict) and item.get("receipt") == order.order_number]
    if len(matching_items) > 1:
        return None, "Multiple gateway orders matched the local receipt."
    if len(matching_items) == 1:
        return validate_remote_order(gateway, matching_items[0], order, amount_in_paise(order.total))
    if items:
        return None, "Gateway order receipt does not match the local order."
    return None, None


def persist_remote_payment(remote, order):
    return Payment.objects.create(
        order=order,
        gateway_order_id=remote["id"],
        amount=order.total,
        currency="INR",
        status="created",
        raw_response=sanitize_payment_payload(remote, event="order.created"),
    )


class CreateRazorpayOrderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        order_number = str(request.data.get("order_number", "")).strip()
        if not order_number:
            return Response({"detail": "Order number is required."}, status=status.HTTP_400_BAD_REQUEST)

        gateway = client()
        if not gateway:
            return Response(
                {"detail": "Razorpay is not configured. Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to backend/.env."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        with transaction.atomic():
            order = (
                Order.objects.select_for_update()
                .filter(order_number=order_number, user=request.user)
                .first()
            )

            if not order:
                return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

            if order.is_demo_order:
                return Response({"detail": "Demonstration orders do not support payment processing."}, status=status.HTTP_409_CONFLICT)

            if order.payment_status == "paid":
                return Response({"detail": "Order is already paid."}, status=status.HTTP_409_CONFLICT)

            if order.status != "pending_payment" or not order.stock_reserved:
                return Response(
                    {"detail": "Order is no longer available for payment."},
                    status=status.HTTP_409_CONFLICT,
                )

            existing_payment = Payment.objects.filter(order=order).first()
            if existing_payment:
                if existing_payment.status == "captured":
                    return reconciliation_response("Local payment state requires reconciliation before payment can continue.")
                return Response(payment_response(existing_payment, order))

            amount_paise = amount_in_paise(order.total)

            try:
                remote, recovery_error = find_remote_order(gateway, order)
            except Exception:
                logger.exception("Gateway order lookup failed", extra={"event": "payment_gateway_lookup_failed", "order_number": order.order_number})
                remote, recovery_error = None, "Gateway order lookup failed."
            if recovery_error:
                return reconciliation_response(recovery_error)

            if remote is None:
                try:
                    remote = gateway.order.create({
                        "amount": amount_paise,
                        "currency": "INR",
                        "receipt": order.order_number,
                        "notes": {"suhaasa_order_number": order.order_number},
                    }, timeout=settings.RAZORPAY_REQUEST_TIMEOUT)
                except Exception:
                    logger.exception("Gateway payment-order creation failed", extra={"event": "payment_order_create_failed", "order_number": order.order_number})
                    try:
                        remote, recovery_error = find_remote_order(gateway, order)
                    except Exception:
                        remote, recovery_error = None, "Gateway order could not be reconciled after an ambiguous failure."
                    if recovery_error:
                        return reconciliation_response(recovery_error)
                    if remote is None:
                        return Response(
                            {"detail": "Unable to create payment order. Please retry shortly."},
                            status=status.HTTP_502_BAD_GATEWAY,
                        )
                remote, validation_error = validate_remote_order(gateway, remote, order, amount_paise)
                if validation_error:
                    return reconciliation_response(validation_error)

            try:
                payment = persist_remote_payment(remote, order)
            except Exception:
                logger.exception("Local payment reconciliation failed", extra={"event": "payment_reconciliation_failed", "order_number": order.order_number})
                return reconciliation_response("Payment order was found, but local reconciliation failed.")

        return Response(payment_response(payment, order))


class VerifyRazorpayPaymentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        order_number = str(request.data.get("order_number", "")).strip()
        payment_id = str(request.data.get("razorpay_payment_id", "")).strip()
        gateway_order_id = str(request.data.get("razorpay_order_id", "")).strip()
        signature = str(request.data.get("razorpay_signature", "")).strip()

        order = owned_order(request, order_number)
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

        if order.is_demo_order:
            return Response({"detail": "Demonstration orders do not support payment processing."}, status=status.HTTP_409_CONFLICT)

        payment = Payment.objects.filter(order=order, gateway_order_id=gateway_order_id).first()
        if not payment or not payment_id or not signature:
            return Response(
                {"detail": "Payment verification data is incomplete."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        gateway = client()
        if not gateway:
            return Response({"detail": "Razorpay is not configured."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        try:
            gateway.utility.verify_payment_signature({
                "razorpay_order_id": payment.gateway_order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            })
            remote_payment = gateway.payment.fetch(payment_id, timeout=settings.RAZORPAY_REQUEST_TIMEOUT)

            if not gateway_payment_matches(payment, remote_payment, expected_payment_id=payment_id):
                return Response(
                    {"detail": "Payment has not been captured."},
                    status=status.HTTP_409_CONFLICT,
                )
        except Exception:
            logger.exception("Payment verification failed", extra={"event": "payment_verification_failed", "order_number": order_number})
            return Response({"detail": "Payment verification failed."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)
            payment = Payment.objects.select_for_update().get(pk=payment.pk)

            if order.payment_status == "paid" and payment.status == "captured":
                from orders.serializers import OrderSerializer
                return Response(OrderSerializer(order).data)

            if not order.stock_reserved:
                return Response(
                    {
                        "detail": "Payment was captured, but the order's inventory reservation has already been released. Contact support.",
                        "status": "reconciliation_required",
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            payment.gateway_payment_id = payment_id
            payment.status = "captured"
            payment.raw_response = {
                "provider": sanitize_payment_payload(remote_payment, event="client.verify"),
                "verification": {"source": "client_verify", "signature_verified": True},
            }
            payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])

            _transition_locked_order(
                order,
                "placed",
                changed_by=None,
                note="Payment captured and order placed.",
            )

            order.payment_status = "paid"
            order.stock_reserved = False
            order.save(update_fields=["payment_status", "stock_reserved", "updated_at"])

            from marketing.services import confirm_promotion_redemption
            confirm_promotion_redemption(order)

            if order.session_id:
                order.session.cart_items.all().delete()

        from orders.serializers import OrderSerializer
        return Response(OrderSerializer(order).data)


class RazorpayWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        signature = request.META.get("HTTP_X_RAZORPAY_SIGNATURE", "")

        if not secret or not signature:
            return Response(
                {"detail": "Webhook signature configuration missing."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()

        if not hmac.compare_digest(expected, signature):
            return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return Response({"detail": "Invalid webhook payload."}, status=status.HTTP_400_BAD_REQUEST)
        if not isinstance(payload, dict):
            return Response({"detail": "Invalid webhook payload."}, status=status.HTTP_400_BAD_REQUEST)

        event = payload.get("event", "")
        if not isinstance(event, str) or not event:
            return Response({"detail": "Webhook event identifier is required."}, status=status.HTTP_400_BAD_REQUEST)

        header_event_id = request.META.get("HTTP_X_RAZORPAY_EVENT_ID", "").strip()
        # Razorpay documents the header as the stable identity across retries.
        # Keep the payload fallback only for non-production compatibility; it is
        # deliberately not treated as equivalent in production.
        if settings.DEPLOYMENT_ENV == "production" and not header_event_id:
            return Response({"detail": "Webhook event identifier header is required."}, status=status.HTTP_400_BAD_REQUEST)
        event_id = header_event_id or str(payload.get("event_id") or "").strip()
        if not event_id:
            return Response({"detail": "Webhook event identifier is required."}, status=status.HTTP_400_BAD_REQUEST)

        claim_token = _claim_webhook_event(event_id, event)
        if not claim_token:
            return Response({"status": "duplicate"})

        try:
            return self._process_claimed_event(request, payload, event, event_id, claim_token)
        except Exception:
            _fail_webhook_event(event_id, claim_token)
            raise

    def _process_claimed_event(self, request, payload, event, event_id, claim_token):

        if event in REFUND_FINANCIAL_EVENTS:
            from .refunds import apply_refund_webhook

            refund_entity = _webhook_entity(payload, "refund")
            validation_error = _refund_webhook_validation_error(event, refund_entity)
            if validation_error:
                _complete_webhook_event(event_id, claim_token)
                return Response({"detail": validation_error, "status": "ignored"}, status=status.HTTP_400_BAD_REQUEST)
            refund = apply_refund_webhook(event=event, refund_entity=refund_entity)
            _complete_webhook_event(event_id, claim_token)
            return Response({"status": "ok" if refund else "ignored"})

        if event in REFUND_BOOKKEEPING_EVENTS:
            refund_entity = _webhook_entity(payload, "refund")
            if refund_entity is None or not str(refund_entity.get("id", "")).strip():
                _complete_webhook_event(event_id, claim_token)
                return Response({"detail": "Refund webhook entity is missing or invalid.", "status": "ignored"}, status=status.HTTP_400_BAD_REQUEST)
            _complete_webhook_event(event_id, claim_token)
            return Response({"status": "ignored"})

        if event not in PAYMENT_FINANCIAL_EVENTS and event not in PAYMENT_BOOKKEEPING_EVENTS:
            _complete_webhook_event(event_id, claim_token)
            return Response({"status": "ignored"})

        entity = _webhook_entity(payload, "payment")
        if event in PAYMENT_FINANCIAL_EVENTS:
            validation_error = _payment_webhook_validation_error(event, entity)
            if validation_error:
                _complete_webhook_event(event_id, claim_token)
                return Response({"detail": validation_error, "status": "ignored"}, status=status.HTTP_400_BAD_REQUEST)
        elif entity is None or not str(entity.get("id", "")).strip() or not str(entity.get("order_id", "")).strip():
            _complete_webhook_event(event_id, claim_token)
            return Response({"detail": "Payment webhook entity is missing or invalid.", "status": "ignored"}, status=status.HTTP_400_BAD_REQUEST)

        if event in PAYMENT_BOOKKEEPING_EVENTS:
            _complete_webhook_event(event_id, claim_token)
            return Response({"status": "ignored"})

        gateway_payment_id = str(entity.get("id", "")).strip()
        gateway_order_id = str(entity.get("order_id", "")).strip()

        payment = (
            Payment.objects
            .filter(gateway_order_id=gateway_order_id)
            .select_related("order")
            .first()
        )

        if not payment:
            # The event is validly authenticated but does not map to a local
            # payment. It is intentionally ignored, so close this claim rather
            # than leaving it processing until the lease expires.
            _complete_webhook_event(event_id, claim_token)
            return Response({"status": "ignored"})

        reconciliation_required = False

        with transaction.atomic():
            # Keep the shared Order → Payment lock order used by payment
            # verification and order transitions. The initial payment lookup
            # above is deliberately non-locking; the critical re-read starts
            # with the order row.
            order = Order.objects.select_for_update().get(pk=payment.order_id)
            payment = Payment.objects.select_for_update().get(pk=payment.pk)

            if event in {"payment.captured", "order.paid"}:
                if not gateway_payment_id or gateway_order_id != payment.gateway_order_id:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Invalid payment identity."}, status=status.HTTP_400_BAD_REQUEST)
                if entity.get("currency") != payment.currency:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment currency does not match the local payment."}, status=status.HTTP_400_BAD_REQUEST)
                try:
                    amount_matches = int(entity.get("amount")) == amount_in_paise(payment.amount)
                except (TypeError, ValueError, InvalidOperation):
                    amount_matches = False
                if not amount_matches:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment amount does not match the local payment."}, status=status.HTTP_400_BAD_REQUEST)

                if payment.gateway_payment_id and payment.gateway_payment_id != gateway_payment_id:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment identity does not match the recorded payment."}, status=status.HTTP_400_BAD_REQUEST)
                payment.gateway_payment_id = gateway_payment_id

                if order.payment_status == "paid" and payment.status == "captured":
                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])

                elif not order.stock_reserved:
                    payment.status = "captured"
                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])
                    reconciliation_required = True

                else:
                    payment.status = "captured"
                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])

                    _transition_locked_order(
                        order,
                        "placed",
                        changed_by=None,
                        note="Payment captured via Razorpay webhook.",
                    )

                    order.payment_status = "paid"
                    order.stock_reserved = False
                    order.save(update_fields=["payment_status", "stock_reserved", "updated_at"])

                    from marketing.services import confirm_promotion_redemption
                    confirm_promotion_redemption(order)

                    if order.session_id:
                        order.session.cart_items.all().delete()

            elif event == "payment.failed":
                if gateway_order_id != payment.gateway_order_id:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Invalid payment identity."}, status=status.HTTP_400_BAD_REQUEST)
                if entity.get("currency") != payment.currency:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment currency does not match the local payment."}, status=status.HTTP_400_BAD_REQUEST)
                try:
                    amount_matches = int(entity.get("amount")) == amount_in_paise(payment.amount)
                except (TypeError, ValueError, InvalidOperation):
                    amount_matches = False
                if not amount_matches:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment amount does not match the local payment."}, status=status.HTTP_400_BAD_REQUEST)
                if payment.gateway_payment_id and payment.gateway_payment_id != gateway_payment_id:
                    _complete_webhook_event(event_id, claim_token)
                    return Response({"detail": "Payment identity does not match the recorded payment."}, status=status.HTTP_400_BAD_REQUEST)
                payment.gateway_payment_id = gateway_payment_id

                if order.payment_status == "paid":
                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])

                elif order.status in {"cancelled", "expired"}:
                    # A delayed failure is terminal bookkeeping only after a
                    # reservation has already been released. Never attempt a
                    # second order transition or inventory release.
                    payment.status = "failed"
                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])

                else:
                    payment.status = "failed"

                    _transition_locked_order(
                        order,
                        "cancelled",
                        changed_by=None,
                        note="Payment failed; order cancelled and reserved stock released.",
                    )

                    payment.raw_response = sanitize_payment_payload(payload, event=event)
                    payment.save(update_fields=["gateway_payment_id", "status", "raw_response", "updated_at"])

            else:
                payment.raw_response = sanitize_payment_payload(payload, event=event)
                payment.save(update_fields=["gateway_payment_id", "raw_response", "updated_at"])

        _complete_webhook_event(event_id, claim_token)

        if reconciliation_required:
            return Response(
                {"status": "reconciliation_required"},
                status=status.HTTP_409_CONFLICT,
            )

        return Response({"status": "ok"})
