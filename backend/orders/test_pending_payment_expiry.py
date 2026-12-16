from datetime import timedelta
from decimal import Decimal

from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from commerce.models import GuestSession
from orders.models import Order, OrderItem
from payments.models import Payment
from orders.services import expire_pending_payment_orders
from products.models import Category, Product, ProductVariant


class PendingPaymentExpiryTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name="Expiry Test", slug="expiry-test")
        product = Product.objects.create(
            sku="EXPIRY-PRODUCT", name="Expiry Product", slug="expiry-product",
            category=category, description="Expiry test", price=Decimal("100.00"), is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=product, name="Standard", sku="EXPIRY-V1", stock_quantity=0, is_active=True,
        )
        self.user = __import__("django.contrib.auth", fromlist=["get_user_model"]).get_user_model().objects.create_user(
            username="expiry-user", password="test-password"
        )
        session = GuestSession.objects.create(user=self.user)
        self.order = Order.objects.create(
            user=self.user, session=session, email="expiry@example.com", full_name="Expiry Buyer",
            phone="9999999999", address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", shipping_amount=Decimal("99.00"), subtotal=Decimal("100.00"),
            total=Decimal("199.00"), status="pending_payment", payment_status="pending", stock_reserved=True,
            created_at=timezone.now() - timedelta(hours=2),
        )
        self.order.created_at = timezone.now() - timedelta(hours=2)
        self.order.save(update_fields=["created_at"])
        OrderItem.objects.create(
            order=self.order, product=product, variant=self.variant, product_name=product.name,
            product_sku=product.sku, variant_name=self.variant.name, unit_price=product.price,
            quantity=1, line_total=product.price,
        )

    @override_settings(PENDING_PAYMENT_RESERVATION_SECONDS=1800)
    def test_expired_pending_payment_releases_stock_once(self):
        self.assertEqual(expire_pending_payment_orders()["processed"], 1)
        self.order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "expired")
        self.assertEqual(self.order.payment_status, "failed")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 1)
        self.assertEqual(expire_pending_payment_orders()["processed"], 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 1)

    @override_settings(PENDING_PAYMENT_RESERVATION_SECONDS=24 * 60 * 60)
    def test_non_expired_order_retains_stock(self):
        self.assertEqual(expire_pending_payment_orders()["processed"], 0)
        self.order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_paid_order_is_not_expired(self):
        self.order.status = "placed"
        self.order.payment_status = "paid"
        self.order.save(update_fields=["status", "payment_status"])
        self.assertEqual(expire_pending_payment_orders()["processed"], 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_already_released_order_is_not_expired_again(self):
        self.order.stock_reserved = False
        self.order.save(update_fields=["stock_reserved"])
        self.assertEqual(expire_pending_payment_orders()["processed"], 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_created_payment_is_uncertain_and_keeps_reservation(self):
        Payment.objects.create(
            order=self.order, gateway_order_id="expiry-payment-created", amount=self.order.total,
            currency="INR", status="created",
        )
        result = expire_pending_payment_orders()
        self.assertEqual(result["processed"], 0)
        self.assertEqual(result["uncertain"], 1)
        self.order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 0)

    def test_authorized_payment_is_uncertain_and_keeps_reservation(self):
        Payment.objects.create(
            order=self.order, gateway_order_id="expiry-payment-authorized", amount=self.order.total,
            currency="INR", status="authorized",
        )
        result = expire_pending_payment_orders()
        self.assertEqual(result["uncertain"], 1)
        self.order.refresh_from_db()
        self.assertTrue(self.order.stock_reserved)

    def test_captured_payment_is_uncertain_and_keeps_reservation(self):
        Payment.objects.create(
            order=self.order, gateway_order_id="expiry-payment-captured", amount=self.order.total,
            currency="INR", status="captured",
        )
        result = expire_pending_payment_orders()
        self.assertEqual(result["uncertain"], 1)
        self.order.refresh_from_db()
        self.assertTrue(self.order.stock_reserved)

    def test_failed_payment_expires_and_releases_reservation(self):
        Payment.objects.create(
            order=self.order, gateway_order_id="expiry-payment-failed", amount=self.order.total,
            currency="INR", status="failed",
        )
        result = expire_pending_payment_orders()
        self.assertEqual(result["processed"], 1)
        self.order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "expired")
        self.assertFalse(self.order.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 1)

    def test_expiry_limit_zero_processes_nothing(self):
        result = expire_pending_payment_orders(limit=0)
        self.assertEqual(result, {"processed": 0, "skipped": 0, "uncertain": 0, "failed": 0})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending_payment")

    def test_negative_expiry_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            expire_pending_payment_orders(limit=-1)

    def test_expiry_command_rejects_negative_limit(self):
        with self.assertRaises(CommandError):
            call_command("expire_pending_payments", limit=-1)

    def test_expiry_command_reports_structured_counts(self):
        output = StringIO()
        with patch("orders.management.commands.expire_pending_payments.expire_pending_payment_orders", return_value={"processed": 2, "skipped": 1, "uncertain": 0, "failed": 1}):
            call_command("expire_pending_payments", stdout=output, limit=4)
        self.assertIn("expired=2 skipped=1 uncertain=0 failed=1", output.getvalue())

    def test_one_failed_candidate_does_not_abort_later_candidate(self):
        from orders.models import OrderStatusHistory
        second = Order.objects.create(
            user=self.user, session=self.order.session, email="expiry2@example.com", full_name="Expiry Buyer 2",
            phone="9999999999", address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", shipping_amount=Decimal("99.00"), subtotal=Decimal("100.00"),
            total=Decimal("199.00"), status="pending_payment", payment_status="pending", stock_reserved=True,
            created_at=timezone.now() - timedelta(hours=3),
        )
        OrderItem.objects.create(
            order=second, product=self.order.items.first().product, variant=self.variant,
            product_name="Expiry Product 2", product_sku="EXPIRY-PRODUCT-2", variant_name="Standard",
            unit_price=Decimal("100.00"), quantity=1, line_total=Decimal("100.00"),
        )
        from orders import services
        original = services._transition_locked_order
        calls = {"count": 0}
        def fail_once(order, new_status, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("deliberate candidate failure")
            return original(order, new_status, **kwargs)

        with patch("orders.services._transition_locked_order", side_effect=fail_once):
            result = expire_pending_payment_orders(now=timezone.now() + timedelta(hours=4))

        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["failed"], 1)
        self.order.refresh_from_db(); second.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "pending_payment")
        self.assertTrue(self.order.stock_reserved)
        self.assertEqual(second.status, "expired")
        self.assertFalse(second.stock_reserved)
        self.assertEqual(self.variant.stock_quantity, 1)
        self.assertEqual(OrderStatusHistory.objects.filter(new_status="expired").count(), 1)
