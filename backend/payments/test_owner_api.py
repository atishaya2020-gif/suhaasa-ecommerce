from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from orders.models import Order
from .models import Payment, Refund


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class OwnerPaymentApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = get_user_model().objects.create_user(
            username="owner", password="pass", is_staff=True, is_superuser=True
        )
        self.client.force_authenticate(self.owner)
        self.order = Order.objects.create(
            email="buyer@example.com", full_name="Buyer", phone="1", address_line1="A",
            city="C", state="S", pincode="1", shipping_method="standard",
            subtotal=Decimal("100.00"), total=Decimal("100.00"), payment_status="paid",
        )
        self.payment = Payment.objects.create(
            order=self.order, gateway_order_id="order_1", gateway_payment_id="pay_1",
            amount=Decimal("100.00"), status="captured",
            raw_response={"method": "upi"},
        )
        self.refund = Refund.objects.create(
            order=self.order, amount=Decimal("100.00"), status="processed",
            gateway_refund_id="rfnd_1",
        )

    def test_payment_list_filters_method_and_inclusive_date_range(self):
        response = self.client.get("/api/payments/owner/payments/", {
            "payment_method": "UPI", "date_from": "2026-01-01", "date_to": "2026-01-01",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)  # fixture was created today, not a fabricated date

        today = timezone.localdate().isoformat()
        response = self.client.get("/api/payments/owner/payments/", {
            "payment_method": "upi", "date_from": today, "date_to": today,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["payment_method"], "upi")

    def test_payment_detail_includes_refund_history(self):
        response = self.client.get(f"/api/payments/owner/payments/{self.payment.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gateway_payment_id"], "pay_1")
        self.assertEqual(len(response.data["refunds"]), 1)
        self.assertEqual(response.data["refunds"][0]["gateway_refund_id"], "rfnd_1")

    def test_refund_history_supports_date_filter_and_invalid_dates_are_rejected(self):
        today = timezone.localdate().isoformat()
        response = self.client.get("/api/payments/owner/refunds/", {"date_from": today, "date_to": today})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        response = self.client.get("/api/payments/owner/refunds/", {"date_from": "2026-02-31"})
        self.assertEqual(response.status_code, 400)

    def test_owner_payment_endpoints_require_designated_owner(self):
        other = get_user_model().objects.create_user(username="staff", password="pass", is_staff=True)
        self.client.force_authenticate(other)
        response = self.client.get("/api/payments/owner/payments/")
        self.assertIn(response.status_code, (401, 403))
