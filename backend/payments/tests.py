import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from django.utils.timezone import timedelta
from io import StringIO
from rest_framework.test import APIClient

from .views import (
    RazorpayWebhookAPIView,
    _claim_webhook_event,
    _complete_webhook_event,
    _fail_webhook_event,
)

from commerce.models import CartItem, GuestSession
from orders.models import Order, OrderItem
from orders.services import expire_pending_payment_orders
from products.models import Category, Product, ProductVariant

from .models import Payment, WebhookEvent


User = get_user_model()


class PaymentAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_payment_creation_requires_login(self):
        response = self.client.post("/api/payments/create/", {"order_number": "SH-TEST"}, format="json")
        self.assertIn(response.status_code, (401, 403))

    def test_payment_verification_requires_login(self):
        response = self.client.post("/api/payments/verify/", {"order_number": "SH-TEST"}, format="json")
        self.assertIn(response.status_code, (401, 403))


class PaymentStateTransitionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="payment-buyer", password="test-password")
        self.category = Category.objects.create(name="Payment Test", slug="payment-test")
        self.product = Product.objects.create(
            sku="PAYMENT-PRODUCT",
            name="Payment Test Product",
            slug="payment-test-product",
            category=self.category,
            description="Payment state-machine test product",
            price=Decimal("500.00"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name="Standard",
            sku="PAYMENT-V1",
            stock_quantity=0,
            is_active=True,
        )
        self.session = GuestSession.objects.create(user=self.user)
        self.order = Order.objects.create(
            user=self.user,
            session=self.session,
            email="buyer@example.com",
            full_name="Buyer",
            phone="9999999999",
            address_line1="Test address",
            city="Chandigarh",
            state="Punjab",
            pincode="160001",
            shipping_method="standard",
            shipping_amount=Decimal("99.00"),
            subtotal=Decimal("500.00"),
            total=Decimal("599.00"),
            status="pending_payment",
            payment_status="pending",
            stock_reserved=True,
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            variant=self.variant,
            product_name=self.product.name,
            product_sku=self.product.sku,
            variant_name=self.variant.name,
            unit_price=self.product.price,
            quantity=1,
            line_total=self.product.price,
        )
        self.payment = Payment.objects.create(
            order=self.order,
            gateway_order_id="order_test_123",
            amount=self.order.total,
            currency="INR",
            status="created",
        )

    def _post_webhook(self, event, payment_id="pay_test_123", order_id="order_test_123", amount=59900, currency="INR", event_id=None):
        event_status = {
            "payment.captured": "captured",
            "order.paid": "captured",
            "payment.failed": "failed",
            "payment.authorized": "authorized",
            "payment.pending": "pending",
        }.get(event, "captured")
        payload = {
            "entity": "event",
            "event": event,
            "contains": ["payment"],
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": amount,
                        "currency": currency,
                        "status": event_status,
                    }
                }
            },
        }
        event_id = event_id or f"evt-{event}"
        body = json.dumps(payload).encode()
        signature = hmac.new(
            b"test-webhook-secret",
            body,
            hashlib.sha256,
        ).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            return self.client.post(
                "/api/payments/webhook/",
                data=body,
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature,
                **({"HTTP_X_RAZORPAY_EVENT_ID": event_id} if event_id else {}),
            )

    def _assert_event_completed(self, event_id):
        event = WebhookEvent.objects.get(event_id=event_id)
        self.assertEqual(event.state, "processed")
        self.assertIsNotNone(event.processed_at)
        self.assertIsNone(event.lease_expires_at)
        return event

    def test_signed_order_paid_event_uses_capture_validation(self):
        response = self._post_webhook("order.paid", event_id="evt-order-paid")
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.payment.status, "captured")

    def test_signed_payment_authorized_event_is_bookkeeping_only(self):
        response = self._post_webhook("payment.authorized", event_id="evt-authorized")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.payment.status, "created")
        self._assert_event_completed("evt-authorized")

    def test_signed_payment_pending_event_is_bookkeeping_only(self):
        response = self._post_webhook("payment.pending", event_id="evt-pending")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.payment.status, "created")

    def test_signed_unknown_event_is_acknowledged_without_state_change(self):
        response = self._post_webhook("payment.unknown", event_id="evt-unknown-event")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.payment.status, "created")

    def test_payment_failed_requires_complete_financial_entity(self):
        event_id = "evt-incomplete-failure"
        response = self._post_webhook("payment.failed", amount=None, event_id=event_id)
        self.assertEqual(response.status_code, 400)
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.status, "pending_payment")
        self.assertEqual(self.payment.status, "created")

    def test_failure_followed_by_valid_capture_completes_order(self):
        failed = self._post_webhook("payment.failed", event_id="evt-failure-before-capture")
        captured = self._post_webhook("payment.captured", event_id="evt-capture-after-failure")
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(captured.status_code, 409)
        self.assertEqual(captured.data["status"], "reconciliation_required")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "failed")
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.payment.status, "captured")

    def test_payment_entity_must_be_an_object(self):
        payload = {"event": "payment.failed", "payload": {"payment": {"entity": []}}}
        body = json.dumps(payload).encode()
        signature = hmac.new(b"test-webhook-secret", body, hashlib.sha256).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            response = self.client.post(
                "/api/payments/webhook/", data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature, HTTP_X_RAZORPAY_EVENT_ID="evt-invalid-entity-type",
            )
        self.assertEqual(response.status_code, 400)
        self._assert_event_completed("evt-invalid-entity-type")

    def test_unknown_local_payment_is_intentionally_ignored_and_completed(self):
        event_id = "evt-unknown-local-payment"
        response = self._post_webhook(
            "payment.captured",
            order_id="order-not-local",
            event_id=event_id,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "created")
        self.assertEqual(self.order.status, "pending_payment")
        self.assertEqual(self.order.payment_status, "pending")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_capture_after_reservation_release_does_not_fulfil(self):
        self.order.stock_reserved = False
        self.order.status = "cancelled"
        self.order.payment_status = "failed"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])

        response = self._post_webhook("payment.captured")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "reconciliation_required")
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "failed")
        self.assertEqual(self.order.status, "cancelled")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.variant.refresh_from_db(), None)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_late_failure_after_paid_order_does_not_corrupt_order(self):
        self.order.stock_reserved = False
        self.order.status = "placed"
        self.order.payment_status = "paid"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])
        self.payment.status = "captured"
        self.payment.gateway_payment_id = "pay_test_123"
        self.payment.save(update_fields=["status", "gateway_payment_id"])

        response = self._post_webhook("payment.failed")

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_webhook_rejects_amount_mismatch(self):
        event_id = "evt-invalid-amount"
        response = self._post_webhook("payment.captured", amount=1, event_id=event_id)

        self.assertEqual(response.status_code, 400)
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "created")
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_webhook_rejects_currency_mismatch(self):
        event_id = "evt-invalid-currency"
        response = self._post_webhook("payment.captured", currency="USD", event_id=event_id)

        self.assertEqual(response.status_code, 400)
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "created")
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_webhook_rejects_payment_identity_mismatch(self):
        self.payment.gateway_payment_id = "pay_recorded"
        self.payment.save(update_fields=["gateway_payment_id"])
        event_id = "evt-invalid-payment-identity"
        response = self._post_webhook(
            "payment.captured", payment_id="pay_other_customer", event_id=event_id,
        )

        self.assertEqual(response.status_code, 400)
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "created")
        self.assertEqual(self.order.payment_status, "pending")
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_delayed_failed_webhook_after_expiry_is_idempotent(self):
        self.order.created_at = timezone.now() - timedelta(hours=2)
        self.order.save(update_fields=["created_at"])
        self.payment.status = "failed"
        self.payment.save(update_fields=["status"])
        result = expire_pending_payment_orders(now=timezone.now() + timedelta(hours=4))
        self.assertEqual(result["processed"], 1)
        self.variant.refresh_from_db()
        released_stock = self.variant.stock_quantity

        response = self._post_webhook("payment.failed")
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "expired")
        self.assertEqual(self.order.payment_status, "failed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "failed")
        self.assertEqual(self.variant.stock_quantity, released_stock)

        response = self._post_webhook("payment.failed")
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, released_stock)

    def test_duplicate_failed_webhook_releases_stock_only_once(self):
        response = self._post_webhook("payment.failed")
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        first_stock = self.variant.stock_quantity
        self.order.refresh_from_db()
        self.assertEqual(first_stock, 1)
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.order.status, "cancelled")

        response = self._post_webhook("payment.failed")
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, first_stock)
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.order.status, "cancelled")

    def test_valid_captured_payment_completes_event_and_fulfils_once(self):
        event_id = "evt-valid-capture"
        response = self._post_webhook("payment.captured", event_id=event_id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")
        self._assert_event_completed(event_id)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.order.status, "placed")
        self.assertEqual(self.order.payment_status, "paid")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_duplicate_capture_webhook_is_idempotent(self):
        event_id = "evt-duplicate-capture"
        response = self._post_webhook("payment.captured", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        first_stock = self.variant.stock_quantity
        self.order.refresh_from_db()
        self.payment.refresh_from_db()

        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "captured")

        response = self._post_webhook("payment.captured", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        self.order.refresh_from_db()
        self.payment.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, first_stock)
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "captured")

    def test_failed_webhook_after_cancel_does_not_resurrect_order(self):
        self.order.stock_reserved = False
        self.order.status = "cancelled"
        self.order.payment_status = "failed"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])

        response = self._post_webhook("payment.failed")

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.order.payment_status, "failed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_invalid_webhook_signature_rejected(self):
        payload = json.dumps({"event": "payment.captured", "payload": {}}).encode()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            response = self.client.post(
                "/api/payments/webhook/",
                data=payload,
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE="invalid",
            )
        self.assertEqual(response.status_code, 400)

    def test_missing_event_id_is_rejected_without_state_change(self):
        payload = {
            "event": "payment.failed",
            "payload": {"payment": {"entity": {"id": "pay_test_123", "order_id": self.payment.gateway_order_id}}},
        }
        body = json.dumps(payload).encode()
        signature = hmac.new(b"test-webhook-secret", body, hashlib.sha256).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            response = self.client.post(
                "/api/payments/webhook/", data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature,
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(WebhookEvent.objects.exists())
        self.payment.refresh_from_db(); self.order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.payment.status, "created")
        self.assertEqual(self.order.payment_status, "pending")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_production_requires_event_id_header(self):
        payload = {
            "entity": "event",
            "event": "payment.captured",
            "payload": {"payment": {"entity": {
                "id": "pay_test_123", "order_id": "order_test_123",
                "amount": 59900, "currency": "INR", "status": "captured",
            }}},
        }
        body = json.dumps(payload).encode()
        signature = hmac.new(b"test-webhook-secret", body, hashlib.sha256).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret", DEPLOYMENT_ENV="production"):
            response = self.client.post(
                "/api/payments/webhook/", data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature,
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_malformed_payload_is_rejected_without_event_record(self):
        body = b"not-json"
        signature = hmac.new(b"test-webhook-secret", body, hashlib.sha256).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            response = self.client.post(
                "/api/payments/webhook/", data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature,
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_crash_after_business_commit_is_reclaimed_without_duplicate_effects(self):
        event_id = "evt-crash-after-commit"
        with patch("payments.views._complete_webhook_event", side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                self._post_webhook("payment.captured", event_id=event_id)
        event = WebhookEvent.objects.get(event_id=event_id)
        self.assertEqual(event.state, "processing")
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "placed")
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.variant.stock_quantity, 0)
        event.lease_expires_at = timezone.now() - timedelta(seconds=1)
        event.save(update_fields=["lease_expires_at"])
        response = self._post_webhook("payment.captured", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        event.refresh_from_db(); self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(event.state, "processed")
        self.assertEqual(self.order.status, "placed")
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_unexpected_webhook_exception_marks_event_failed_and_retry_succeeds(self):
        event_id = "evt-retryable"
        with patch("payments.views.RazorpayWebhookAPIView._process_claimed_event", side_effect=RuntimeError("unexpected")):
            with self.assertRaises(RuntimeError):
                self._post_webhook("payment.failed", event_id=event_id)
        event = WebhookEvent.objects.get(event_id=event_id)
        self.assertEqual(event.state, "failed")
        response = self._post_webhook("payment.failed", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.state, "processed")

    def test_claim_token_prevents_old_handler_from_completing_new_claim(self):
        event_id = "evt-claim-generation"
        first_token = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertTrue(first_token)
        event = WebhookEvent.objects.get(event_id=event_id)
        event.lease_expires_at = timezone.now() - timedelta(seconds=1)
        event.save(update_fields=["lease_expires_at"])
        second_token = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertTrue(second_token)
        self.assertNotEqual(first_token, second_token)
        self.assertEqual(_complete_webhook_event(event_id, first_token), 0)
        self.assertEqual(_fail_webhook_event(event_id, first_token), 0)
        self.assertEqual(_complete_webhook_event(event_id, second_token), 1)
        event.refresh_from_db()
        self.assertEqual(event.state, "processed")

    def test_active_lease_blocks_duplicate_and_expired_lease_is_reclaimable(self):
        event_id = "evt-lease"
        WebhookEvent.objects.create(
            event_id=event_id, event="payment.failed", state="processing",
            lease_expires_at=timezone.now() + timedelta(minutes=2), claim_token="active-claim",
        )
        response = self._post_webhook("payment.failed", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "duplicate")
        event = WebhookEvent.objects.get(event_id=event_id)
        event.lease_expires_at = timezone.now() - timedelta(seconds=1)
        event.save(update_fields=["lease_expires_at"])
        response = self._post_webhook("payment.failed", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.state, "processed")

    def test_crash_after_business_commit_is_reclaimed_without_duplicate_effects(self):
        event_id = "evt-crash-window"
        with patch("payments.views._complete_webhook_event", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self._post_webhook("payment.failed", event_id=event_id)

        event = WebhookEvent.objects.get(event_id=event_id)
        self.assertEqual(event.state, "processing")
        self.assertIsNone(event.processed_at)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.order.payment_status, "failed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "failed")
        self.assertEqual(self.variant.stock_quantity, 1)

        event.lease_expires_at = timezone.now() - timedelta(seconds=1)
        event.save(update_fields=["lease_expires_at"])
        response = self._post_webhook("payment.failed", event_id=event_id)
        self.assertEqual(response.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.state, "processed")
        self.assertIsNotNone(event.processed_at)
        self.order.refresh_from_db(); self.payment.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.order.payment_status, "failed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "failed")
        self.assertEqual(self.variant.stock_quantity, 1)

    def test_old_webhook_handler_cannot_complete_or_fail_new_claim(self):
        from payments.views import _claim_webhook_event, _complete_webhook_event, _fail_webhook_event
        event_id = "evt-claim-generation"
        first = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        event = WebhookEvent.objects.get(event_id=event_id)
        event.lease_expires_at = timezone.now() - timedelta(seconds=1)
        event.save(update_fields=["lease_expires_at"])
        second = _claim_webhook_event(event_id, "payment.failed", now=timezone.now())
        self.assertNotEqual(first, second)
        self.assertEqual(_complete_webhook_event(event_id, first), 0)
        self.assertEqual(_fail_webhook_event(event_id, first), 0)
        event.refresh_from_db()
        self.assertEqual(event.state, "processing")
        self.assertEqual(_complete_webhook_event(event_id, second), 1)
        event.refresh_from_db()
        self.assertEqual(event.state, "processed")

    def test_missing_webhook_signature_rejected(self):
        payload = json.dumps({"event": "payment.captured", "payload": {}}).encode()
        with override_settings(RAZORPAY_WEBHOOK_SECRET="test-webhook-secret"):
            response = self.client.post(
                "/api/payments/webhook/",
                data=payload,
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)


class PaymentEndpointStateTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="verify-buyer", password="test-password")
        self.category = Category.objects.create(name="Verify Test", slug="verify-test")
        self.product = Product.objects.create(
            sku="VERIFY-PRODUCT",
            name="Verify Test Product",
            slug="verify-test-product",
            category=self.category,
            description="Verification test product",
            price=Decimal("500.00"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name="Standard",
            sku="VERIFY-V1",
            stock_quantity=0,
            is_active=True,
        )
        self.session = GuestSession.objects.create(user=self.user)
        self.order = Order.objects.create(
            user=self.user,
            session=self.session,
            email="verify@example.com",
            full_name="Verify Buyer",
            phone="9999999999",
            address_line1="Test address",
            city="Chandigarh",
            state="Punjab",
            pincode="160001",
            shipping_method="standard",
            shipping_amount=Decimal("99.00"),
            subtotal=Decimal("500.00"),
            total=Decimal("599.00"),
            status="pending_payment",
            payment_status="pending",
            stock_reserved=True,
        )
        self.payment = Payment.objects.create(
            order=self.order,
            gateway_order_id="order_verify_123",
            amount=self.order.total,
            currency="INR",
            status="created",
        )
        self.client.force_authenticate(self.user)

    @patch("payments.reconciliation.client")
    def test_reconcile_captured_payment_is_idempotent(self, client_mock):
        from .reconciliation import reconcile_payment
        gateway = MagicMock()
        captured = {
            "id": "pay-reconcile", "order_id": self.payment.gateway_order_id,
            "status": "captured", "amount": 59900, "currency": "INR",
        }
        gateway.order.payments.return_value = {"items": [captured]}
        gateway.payment.fetch.return_value = captured
        client_mock.return_value = gateway
        first = reconcile_payment(self.payment.pk)
        second = reconcile_payment(self.payment.pk)
        self.assertEqual(first["state"], "captured")
        self.assertEqual(second["state"], "captured")
        self.variant.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)
        self.assertEqual(self.order.payment_status, "paid")

    @patch("payments.reconciliation.client")
    def test_reconcile_authorized_payment_remains_uncertain(self, client_mock):
        from .reconciliation import reconcile_payment
        gateway = MagicMock()
        gateway.order.payments.return_value = {"items": [{
            "id": "pay-authorized", "order_id": self.payment.gateway_order_id,
            "status": "authorized", "amount": 59900, "currency": "INR",
        }]}
        client_mock.return_value = gateway
        result = reconcile_payment(self.payment.pk)
        self.assertEqual(result["state"], "authorized")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")
        self.assertTrue(self.order.stock_reserved)

    @patch("payments.reconciliation.client")
    def test_reconcile_provider_timeout_keeps_payment_uncertain(self, client_mock):
        from .reconciliation import reconcile_payment
        gateway = MagicMock()
        gateway.order.payments.side_effect = TimeoutError("provider timeout")
        client_mock.return_value = gateway
        result = reconcile_payment(self.payment.pk)
        self.assertEqual(result["state"], "uncertain")
        self.order.refresh_from_db(); self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")
        self.assertTrue(self.order.stock_reserved)

    @patch("payments.reconciliation.client")
    def test_reconcile_mismatched_payment_is_rejected(self, client_mock):
        from .reconciliation import reconcile_payment
        gateway = MagicMock()
        gateway.order.payments.return_value = {"items": [{
            "id": "pay-other", "order_id": "order-other",
            "status": "captured", "amount": 59900, "currency": "INR",
        }]}
        client_mock.return_value = gateway
        result = reconcile_payment(self.payment.pk)
        self.assertEqual(result["state"], "uncertain")
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")

    def _gateway(self):
        gateway = MagicMock()
        gateway.utility.verify_payment_signature.return_value = None
        gateway.payment.fetch.return_value = {
            "id": "pay_verify_123",
            "order_id": self.payment.gateway_order_id,
            "status": "captured",
            "amount": 59900,
            "currency": "INR",
        }
        return gateway

    @patch("payments.views.client")
    def test_create_razorpay_order_uses_local_order_total_without_real_gateway_call(self, client_mock):
        self.payment.delete()
        gateway = MagicMock()
        gateway.order.all.return_value = {"items": []}
        gateway.order.create.return_value = {
            "id": "order_created_from_test",
            "receipt": self.order.order_number,
            "amount": 59900,
            "currency": "INR",
            "status": "created",
            "notes": {"suhaasa_order_number": self.order.order_number},
        }
        gateway.order.payments.return_value = {"items": []}
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post(
                "/api/payments/create/",
                {"order_number": self.order.order_number},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        gateway.order.create.assert_called_once_with(
            {
                "amount": 59900,
                "currency": "INR",
                "receipt": self.order.order_number,
                "notes": {"suhaasa_order_number": self.order.order_number},
            },
            timeout=(3.0, 10.0),
        )
        self.assertEqual(response.data["amount"], 59900)
        self.assertEqual(response.data["gateway_order_id"], "order_created_from_test")

    @patch("payments.views.client")
    def test_repeated_payment_initiation_reuses_existing_gateway_order(self, client_mock):
        gateway = MagicMock()
        gateway.order.all.return_value = {"items": []}
        gateway.order.payments.return_value = {"items": []}
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            first = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")
            second = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["gateway_order_id"], self.payment.gateway_order_id)
        self.assertEqual(second.data["gateway_order_id"], self.payment.gateway_order_id)
        gateway.order.create.assert_not_called()
        self.assertEqual(Payment.objects.filter(order=self.order).count(), 1)

    def _remote_order(self, **overrides):
        remote = {
            "id": "order_recovered_123",
            "receipt": self.order.order_number,
            "amount": 59900,
            "currency": "INR",
            "status": "created",
            "notes": {"suhaasa_order_number": self.order.order_number},
        }
        remote.update(overrides)
        return remote

    def _recovery_gateway(self, remote_items=None, payment_items=None):
        gateway = MagicMock()
        gateway.order.all.return_value = {"items": remote_items or []}
        gateway.order.payments.return_value = {"items": payment_items or []}
        return gateway

    @patch("payments.views.client")
    def test_recovers_remote_order_after_create_timeout(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([])
        gateway.order.all.side_effect = [{"items": []}, {"items": [self._remote_order()]}]
        gateway.order.create.side_effect = TimeoutError()
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gateway_order_id"], "order_recovered_123")
        self.assertEqual(Payment.objects.get(order=self.order).gateway_order_id, "order_recovered_123")
        self.assertEqual(gateway.order.all.call_count, 2)

    @patch("payments.views.client")
    def test_duplicate_receipt_error_recovers_remote_order(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order()])
        gateway.order.create.side_effect = Exception("duplicate receipt")
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gateway_order_id"], "order_recovered_123")

    @patch("payments.views.client")
    def test_multiple_remote_orders_require_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(), self._remote_order(id="order_recovered_456")])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "reconciliation_required")
        gateway.order.create.assert_not_called()
        self.assertFalse(Payment.objects.filter(order=self.order).exists())

    @patch("payments.views.client")
    def test_wrong_currency_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(currency="USD")])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_wrong_receipt_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(receipt="SH-WRONG")])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_wrong_notes_association_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(notes={"suhaasa_order_number": "SH-WRONG"})])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_attempted_payment_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(status="attempted")], [{"id": "pay_attempted", "status": "authorized"}])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_unknown_payment_status_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order()], [{"id": "pay_unknown", "status": "pending_review"}])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_refunded_payment_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order()], [{"id": "pay_refunded", "status": "refunded"}])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_unknown_remote_order_status_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(status="pending_review")])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_remote_order_already_paid_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(status="paid")])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_malformed_pagination_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([])
        gateway.order.all.return_value = {"items": [], "count": "invalid"}
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_payment_attempt_lookup_failure_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order()])
        gateway.order.payments.side_effect = RuntimeError("unreadable")
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_multipage_lookup_recovers_later_page_order(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([])
        gateway.order.all.side_effect = [
            {"items": [{"id": "unrelated"}], "count": 2},
            {"items": [self._remote_order()], "count": 2},
        ]
        gateway.order.payments.return_value = {"items": [], "count": 0}
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gateway_order_id"], "order_recovered_123")
        self.assertEqual(gateway.order.all.call_count, 2)

    @patch("payments.views.client")
    def test_mismatched_remote_order_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order(amount=60000)])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "reconciliation_required")
        gateway.order.create.assert_not_called()

    @patch("payments.views.client")
    def test_remote_order_with_captured_payment_requires_reconciliation(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([self._remote_order()], [{"id": "pay_captured", "status": "captured"}])
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "reconciliation_required")
        gateway.order.create.assert_not_called()

    @patch("payments.views.persist_remote_payment", side_effect=RuntimeError("database failure"))
    @patch("payments.views.client")
    def test_recovered_order_local_persistence_failure_requires_reconciliation(self, client_mock, _persist_mock):
        self.payment.delete()
        client_mock.return_value = self._recovery_gateway([self._remote_order()])

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["status"], "reconciliation_required")

    @patch("payments.views.client")
    def test_timeout_without_remote_match_does_not_create_again(self, client_mock):
        self.payment.delete()
        gateway = self._recovery_gateway([])
        gateway.order.create.side_effect = TimeoutError()
        client_mock.return_value = gateway

        with override_settings(RAZORPAY_KEY_ID="test-key", RAZORPAY_KEY_SECRET="test-secret"):
            response = self.client.post("/api/payments/create/", {"order_number": self.order.order_number}, format="json")

        self.assertEqual(response.status_code, 502)
        gateway.order.create.assert_called_once()
        self.assertFalse(Payment.objects.filter(order=self.order).exists())

    @patch("payments.views.client")
    def test_verify_requires_matching_gateway_order_id(self, client_mock):
        gateway = self._gateway()
        client_mock.return_value = gateway

        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": "different_gateway_order",
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        gateway.utility.verify_payment_signature.assert_not_called()
        gateway.payment.fetch.assert_not_called()

    @patch("payments.views.client")
    def test_verify_requires_captured_gateway_status(self, client_mock):
        gateway = self._gateway()
        gateway.payment.fetch.return_value = {
            "order_id": self.payment.gateway_order_id,
            "status": "authorized",
        }
        client_mock.return_value = gateway

        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": self.payment.gateway_order_id,
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")

    @patch("payments.views.client")
    def test_verify_rejects_gateway_amount_mismatch(self, client_mock):
        gateway = self._gateway()
        gateway.payment.fetch.return_value = {
            "order_id": self.payment.gateway_order_id,
            "status": "captured",
            "amount": 1,
            "currency": "INR",
        }
        client_mock.return_value = gateway

        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": self.payment.gateway_order_id,
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")

    @patch("payments.views.client")
    def test_verify_rejects_gateway_currency_mismatch(self, client_mock):
        gateway = self._gateway()
        gateway.payment.fetch.return_value = {
            "order_id": self.payment.gateway_order_id,
            "status": "captured",
            "amount": 59900,
            "currency": "USD",
        }
        client_mock.return_value = gateway

        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": self.payment.gateway_order_id,
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "pending")

    @patch("payments.views.client")
    def test_verify_after_reservation_release_is_rejected(self, client_mock):
        self.order.stock_reserved = False
        self.order.status = "cancelled"
        self.order.payment_status = "failed"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])

        client_mock.return_value = self._gateway()
        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": self.payment.gateway_order_id,
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "failed")
        self.assertEqual(self.order.status, "cancelled")
        self.assertFalse(self.order.stock_reserved)

    @patch("payments.views.client")
    def test_verify_already_paid_order_is_idempotent(self, client_mock):
        self.order.stock_reserved = False
        self.order.status = "placed"
        self.order.payment_status = "paid"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])
        self.payment.status = "captured"
        self.payment.gateway_payment_id = "pay_verify_123"
        self.payment.save(update_fields=["status", "gateway_payment_id"])

        client_mock.return_value = self._gateway()
        response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": self.order.order_number,
                "razorpay_payment_id": "pay_verify_123",
                "razorpay_order_id": self.payment.gateway_order_id,
                "razorpay_signature": "valid",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.payment.status, "captured")

    @patch("payments.views.client")
    def test_create_gateway_order_rejects_released_reservation(self, client_mock):
        self.order.stock_reserved = False
        self.order.status = "cancelled"
        self.order.payment_status = "failed"
        self.order.save(update_fields=["stock_reserved", "status", "payment_status"])

        gateway = self._gateway()
        client_mock.return_value = gateway
        response = self.client.post(
            "/api/payments/create/",
            {"order_number": self.order.order_number},
            format="json",
        )

        self.assertEqual(response.status_code, 409)
        gateway.order.create.assert_not_called()
