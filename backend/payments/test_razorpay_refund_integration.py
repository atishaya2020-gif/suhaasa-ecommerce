import json
from decimal import Decimal
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from orders.models import Order

from .models import Payment, Refund
from .refunds import create_refund_request, request_razorpay_refund, apply_refund_webhook, sync_razorpay_refund
import hmac
import hashlib
from django.conf import settings

User = get_user_model()


class RazorpayRefundIntegrationTests(TestCase):
    webhook_secret = "test-webhook-secret"

    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(username="owner", password="pw", is_staff=True, is_superuser=True)
        self.customer = User.objects.create_user(username="buyer", password="pw")
        self.order = Order.objects.create(
            user=self.customer, email="buyer@example.com", full_name="Buyer", phone="9999999999",
            address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", shipping_amount=Decimal("0"), subtotal=Decimal("4398.00"),
            total=Decimal("4398.00"), status="cancelled", payment_status="paid", stock_reserved=False,
        )
        self.payment = Payment.objects.create(
            order=self.order, gateway_order_id="order_test_refund", gateway_payment_id="pay_test_refund",
            status="captured", amount=Decimal("4398.00"), currency="INR",
        )
        self.refund = create_refund_request(order_id=self.order.id, requested_by=self.owner)

    @patch("payments.refunds.requests.post")
    def test_successful_razorpay_refund_marks_processed(self, post):
        post.return_value = Mock(
            status_code=200,
            json=lambda: {"id": "rfnd_test_123", "status": "processed", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"},
            text="",
        )
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertEqual(refund.status, "processed")
        self.assertEqual(refund.gateway_refund_id, "rfnd_test_123")
        self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.payment.status, "refunded")
        self.assertEqual(self.order.payment_status, "refunded")
        post.assert_called_once()
        self.assertIn("X-Refund-Idempotency", post.call_args.kwargs["headers"])

    @patch("payments.refunds.requests.post")
    def test_late_response_from_older_attempt_cannot_overwrite_new_attempt(self, post):
        def delayed_response(*args, **kwargs):
            Refund.objects.filter(pk=self.refund.pk).update(
                attempt_token="new-attempt", status="processing"
            )
            return Mock(
                status_code=200,
                json=lambda: {"id": "rfnd_old", "status": "processed", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"},
                text="",
            )
        post.side_effect = delayed_response
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertEqual(refund.status, "processing")
        self.assertEqual(refund.gateway_refund_id, "")
        self.assertEqual(refund.attempt_token, "new-attempt")

    @patch("payments.refunds.requests.post")
    def test_mismatched_success_response_does_not_process_refund(self, post):
        post.return_value = Mock(
            status_code=200,
            json=lambda: {"id": "rfnd_wrong", "status": "processed", "amount": 1, "currency": "USD", "payment_id": "pay_other"},
            text="",
        )
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertEqual(refund.status, "processing")
        self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.order.payment_status, "paid")

    @patch("payments.refunds.requests.post")
    def test_pending_gateway_response_stays_processing(self, post):
        post.return_value = Mock(
            status_code=200,
            json=lambda: {"id": "rfnd_test_pending", "status": "pending", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"},
            text="",
        )
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertEqual(refund.status, "processing")
        self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.order.payment_status, "paid")

    @patch("payments.refunds.requests.post")
    def test_gateway_timeout_keeps_same_idempotency_key(self, post):
        import requests
        post.side_effect = requests.Timeout("timed out")
        key = self.refund.idempotency_key
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        refund.refresh_from_db()
        self.assertEqual(refund.status, "processing")
        self.assertEqual(str(refund.idempotency_key), str(key))

    @patch("payments.refunds.requests.post")
    def test_definitive_gateway_4xx_marks_failed(self, post):
        post.return_value = Mock(status_code=400, json=lambda: {"error": {"code": "BAD_REQUEST_ERROR"}}, text="bad")
        refund = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertEqual(refund.status, "failed")
        self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.order.payment_status, "paid")

    @patch("payments.refunds.requests.post")
    def test_retry_after_definitive_failure_uses_new_key(self, post):
        post.return_value = Mock(status_code=400, json=lambda: {"error": {"code": "BAD_REQUEST_ERROR"}}, text="bad")
        first = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        first_key = first.idempotency_key
        post.return_value = Mock(status_code=200, json=lambda: {"id": "rfnd_retry", "status": "processed", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"}, text="")
        second = request_razorpay_refund(self.refund.id, changed_by=self.owner)
        self.assertNotEqual(second.idempotency_key, first_key)
        self.assertEqual(second.status, "processed")

    @patch("payments.refunds.requests.get")
    def test_refund_sync_confirms_matching_provider_refund(self, get):
        self.refund.gateway_refund_id = "rfnd_sync"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        get.return_value = Mock(
            status_code=200,
            json=lambda: {"id": "rfnd_sync", "status": "processed", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"},
            text="",
        )
        synced = sync_razorpay_refund(self.refund.id)
        self.assertEqual(synced.status, "processed")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "refunded")

    @patch("payments.refunds.requests.get")
    def test_refund_sync_timeout_is_retryable(self, get):
        import requests
        self.refund.gateway_refund_id = "rfnd_timeout"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        get.side_effect = requests.Timeout("timed out")
        with self.assertRaises(ValidationError):
            sync_razorpay_refund(self.refund.id)
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    @patch("payments.refunds.requests.get")
    def test_refund_sync_rejects_mismatched_provider_payment(self, get):
        self.refund.gateway_refund_id = "rfnd_mismatch"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        get.return_value = Mock(
            status_code=200,
            json=lambda: {"id": "rfnd_mismatch", "status": "processed", "amount": 439800, "currency": "INR", "payment_id": "pay_other"},
            text="",
        )
        with self.assertRaises(ValidationError):
            sync_razorpay_refund(self.refund.id)
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    def post_refund_webhook(self, event, entity, event_id="evt-refund"):
        payload = {
            "entity": "event",
            "event": event,
            "contains": ["refund", "payment"],
            "payload": {"refund": {"entity": entity}},
        }
        body = json.dumps(payload).encode()
        signature = hmac.new(self.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        with override_settings(RAZORPAY_WEBHOOK_SECRET=self.webhook_secret):
            return self.client.post(
                "/api/payments/webhook/",
                data=body,
                content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature,
                HTTP_X_RAZORPAY_EVENT_ID=event_id,
            )

    def test_signed_refund_processed_webhook_is_idempotent(self):
        self.refund.gateway_refund_id = "rfnd_http_webhook"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        entity = {
            "id": "rfnd_http_webhook", "status": "processed", "amount": 439800,
            "currency": "INR", "payment_id": "pay_test_refund",
        }
        first = self.post_refund_webhook("refund.processed", entity)
        second = self.post_refund_webhook("refund.processed", entity)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["status"], "duplicate")
        self.refund.refresh_from_db(); self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.refund.status, "processed")
        self.assertEqual(self.payment.status, "refunded")
        self.assertEqual(self.order.payment_status, "refunded")

    def test_signed_refund_speed_change_is_bookkeeping_only(self):
        self.refund.gateway_refund_id = "rfnd_speed"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        response = self.post_refund_webhook(
            "refund.speed_changed",
            {"id": "rfnd_speed", "status": "processed"},
            event_id="evt-refund-speed",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    def test_signed_refund_missing_financial_fields_is_rejected_without_transition(self):
        self.refund.gateway_refund_id = "rfnd-incomplete"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        response = self.post_refund_webhook(
            "refund.failed",
            {"id": "rfnd-incomplete", "status": "failed", "payment_id": "pay_test_refund"},
            event_id="evt-refund-incomplete",
        )
        self.assertEqual(response.status_code, 400)
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    def test_signed_refund_unknown_local_entity_is_acknowledged(self):
        response = self.post_refund_webhook(
            "refund.failed",
            {"id": "rfnd-unknown", "status": "failed", "amount": 439800, "currency": "INR", "payment_id": "pay_test_refund"},
            event_id="evt-refund-unknown",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ignored")

    def test_signed_refund_invalid_signature_is_rejected(self):
        payload = {"event": "refund.failed", "payload": {"refund": {"entity": {}}}}
        body = json.dumps(payload).encode()
        with override_settings(RAZORPAY_WEBHOOK_SECRET=self.webhook_secret):
            response = self.client.post(
                "/api/payments/webhook/", data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE="invalid", HTTP_X_RAZORPAY_EVENT_ID="evt-bad-refund-signature",
            )
        self.assertEqual(response.status_code, 400)

    def test_refund_processed_webhook_is_idempotent(self):
        self.refund.gateway_refund_id = "rfnd_webhook"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        payload = {"id": "rfnd_webhook", "status": "processed", "amount": 439800, "payment_id": "pay_test_refund"}
        apply_refund_webhook(event="refund.processed", refund_entity=payload)
        apply_refund_webhook(event="refund.processed", refund_entity=payload)
        self.refund.refresh_from_db(); self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.refund.status, "processed")
        self.assertEqual(self.payment.status, "refunded")
        self.assertEqual(self.order.payment_status, "refunded")

    def test_processed_refund_does_not_regress_to_processing_or_failed(self):
        self.refund.gateway_refund_id = "rfnd_terminal"
        self.refund.status = "processed"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        apply_refund_webhook(event="refund.created", refund_entity={"id": "rfnd_terminal", "status": "pending"})
        apply_refund_webhook(event="refund.failed", refund_entity={"id": "rfnd_terminal", "status": "failed"})
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processed")

    def test_failed_refund_does_not_regress_on_stale_processing_event(self):
        self.refund.gateway_refund_id = "rfnd_failed_terminal"
        self.refund.status = "failed"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        apply_refund_webhook(event="refund.created", refund_entity={"id": "rfnd_failed_terminal", "status": "pending"})
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "failed")

    def test_wrong_refund_payment_association_is_ignored(self):
        self.refund.gateway_refund_id = "rfnd_association"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        apply_refund_webhook(
            event="refund.failed",
            refund_entity={"id": "rfnd_association", "status": "failed", "payment_id": "pay-other"},
        )
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    def test_invalid_refund_amount_and_currency_are_ignored(self):
        self.refund.gateway_refund_id = "rfnd_invalid"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        apply_refund_webhook(
            event="refund.failed",
            refund_entity={"id": "rfnd_invalid", "status": "failed", "amount": 1, "currency": "USD"},
        )
        self.refund.refresh_from_db()
        self.assertEqual(self.refund.status, "processing")

    def test_failed_refund_webhook_does_not_mark_order_refunded(self):
        self.refund.gateway_refund_id = "rfnd_failed"
        self.refund.status = "processing"
        self.refund.save(update_fields=["gateway_refund_id", "status"])
        apply_refund_webhook(event="refund.failed", refund_entity={"id": "rfnd_failed", "status": "failed"})
        self.refund.refresh_from_db(); self.payment.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual(self.refund.status, "failed")
        self.assertEqual(self.payment.status, "captured")
        self.assertEqual(self.order.payment_status, "paid")
