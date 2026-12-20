from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from datetime import timedelta
from rest_framework.test import APIClient

from commerce.models import CartItem, GuestSession
from marketing.models import OrderDiscountSnapshot, Promotion, PromotionRedemption
from orders.models import Order
from products.models import Category, Product, ProductVariant
from payments.models import Payment


User = get_user_model()


class CheckoutMarketingIntegrationTests(TestCase):
    """API-level checkout tests; payment gateway calls are mocked below."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="coupon-buyer", password="password")
        self.category = Category.objects.create(name="Integration", slug="integration")
        self.product = Product.objects.create(
            sku="INTEGRATION-PRODUCT", name="Integration Product", slug="integration-product",
            category=self.category, description="Test product", price=Decimal("99.99"), is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product, name="One size", sku="INTEGRATION-V1", stock_quantity=20, is_active=True,
        )
        self.session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)
        self.client.force_authenticate(self.user)
        self.payload = {
            "name": "Coupon Buyer", "email": "buyer@example.com", "phone": "9999999999",
            "address": "1 Test Street", "city": "Chandigarh", "state": "Punjab",
            "pincode": "160001", "shipping_method": "standard",
        }

    def checkout(self, *, coupon=None, key="integration-key", **changes):
        payload = {**self.payload, **changes}
        if coupon is not None:
            payload["coupon_code"] = coupon
        return self.client.post(
            "/api/orders/create/", payload, format="json", HTTP_IDEMPOTENCY_KEY=key,
        )

    def promotion(self, code="SAVE", **kwargs):
        defaults = {"discount_type": Promotion.PERCENT, "value": Decimal("10.00")}
        defaults.update(kwargs)
        return Promotion.objects.create(code=code, **defaults)

    def test_fixed_and_percent_discounts_are_snapshotted_and_totals_include_shipping(self):
        fixed = self.promotion(code="FIXED", discount_type=Promotion.FIXED, value=Decimal("10.00"))
        response = self.checkout(coupon=fixed.code, key="fixed-key")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["subtotal"], "99.99")
        self.assertEqual(response.data["shipping_amount"], "99.00")
        self.assertEqual(response.data["total"], "188.99")
        snapshot = OrderDiscountSnapshot.objects.get(order__order_number=response.data["order_number"])
        self.assertEqual(snapshot.discount_amount, Decimal("10.00"))

        # A separate cart/order makes the percent case independent of idempotency.
        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=2)
        percent = self.promotion(code="PERCENT", value=10)
        response = self.checkout(coupon=percent.code, key="percent-key", shipping_method="express")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["subtotal"], "199.98")
        self.assertEqual(response.data["shipping_amount"], "149.00")
        self.assertEqual(response.data["total"], "328.99")  # 19.99 discount, rounded down

    def test_coupon_minimum_expiry_inactive_and_usage_limits_are_rejected(self):
        cases = [
            (self.promotion(code="MIN", minimum_subtotal=Decimal("100.00")), "A minimum subtotal"),
            (self.promotion(code="EXPIRED", expires_at=timezone.now() - timedelta(seconds=1)), "not currently available"),
            (self.promotion(code="INACTIVE", active=False), "not currently available"),
            (self.promotion(code="LIMIT", usage_limit=1, usage_count=1), "usage limit"),
        ]
        for index, (promotion, message) in enumerate(cases):
            response = self.checkout(coupon=promotion.code, key=f"rejected-{index}")
            self.assertEqual(response.status_code, 400)
            self.assertIn(message, response.data["detail"])
            self.assertEqual(Order.objects.count(), 0)

    def test_percent_rounding_is_server_side_and_fixed_discount_is_capped(self):
        percent = self.promotion(code="ROUND", value=Decimal("33.333"))
        response = self.checkout(coupon=percent.code, key="round-key")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["total"], "165.67")  # 33.32 + 99.99 + 99.00

        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)
        large = self.promotion(code="CAP", discount_type=Promotion.FIXED, value=Decimal("999.99"))
        response = self.checkout(coupon=large.code, key="cap-key")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["total"], "99.00")  # subtotal is capped at zero, shipping remains

    def test_free_shipping_threshold_and_express_shipping_totals(self):
        self.product.price = Decimal("1500.00")
        self.product.save(update_fields=["price"])
        standard = self.checkout(key="free-standard")
        self.assertEqual(standard.status_code, 201)
        self.assertEqual(standard.data["shipping_amount"], "0.00")
        self.assertEqual(standard.data["total"], "1500.00")

        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)
        express = self.checkout(key="paid-express", shipping_method="express")
        self.assertEqual(express.status_code, 201)
        self.assertEqual(express.data["shipping_amount"], "149.00")
        self.assertEqual(express.data["total"], "1649.00")

    def test_same_idempotency_key_returns_same_order_without_second_redemption(self):
        promotion = self.promotion(code="ONCE", value=10)
        first = self.checkout(coupon=promotion.code, key="same-key")
        second = self.checkout(coupon=promotion.code, key="same-key")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["order_number"], first.data["order_number"])
        self.assertEqual(Order.objects.count(), 1)
        promotion.refresh_from_db()
        self.assertEqual(promotion.usage_count, 0)  # consumed only after payment capture
        self.assertEqual(PromotionRedemption.objects.filter(promotion=promotion, order__isnull=False).count(), 1)

    def test_same_key_with_changed_coupon_is_rejected(self):
        self.promotion(code="FIRST", value=10)
        self.promotion(code="SECOND", value=20)
        first = self.checkout(coupon="FIRST", key="coupon-conflict")
        second = self.checkout(coupon="SECOND", key="coupon-conflict")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertIn("Idempotency-Key", second.data["detail"])

    def test_same_key_with_changed_cart_is_rejected(self):
        first = self.checkout(key="cart-conflict")
        second_product = Product.objects.create(
            sku="INTEGRATION-PRODUCT-2", name="Second Product", slug="integration-product-2",
            category=self.category, description="Second test product", price=Decimal("50.00"), is_active=True,
        )
        second_variant = ProductVariant.objects.create(
            product=second_product, name="One size", sku="INTEGRATION-V2", stock_quantity=2, is_active=True,
        )
        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=second_variant, quantity=1)
        second = self.checkout(key="cart-conflict")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertIn("Idempotency-Key", second.data["detail"])


@override_settings(RAZORPAY_KEY_ID="rzp_test_key", RAZORPAY_KEY_SECRET="test_secret")
class MockedPaymentLifecycleIntegrationTests(CheckoutMarketingIntegrationTests):
    def test_checkout_payment_creation_and_verification_lifecycle(self):
        checkout = self.checkout(key="payment-lifecycle")
        self.assertEqual(checkout.status_code, 201)
        order_number = checkout.data["order_number"]
        remote = {
            "id": "order_mock_123", "amount": 19899, "currency": "INR",
            "receipt": order_number, "status": "created",
            "notes": {"suhaasa_order_number": order_number},
        }
        gateway = MagicMock()
        gateway.order.all.return_value = {"items": [], "count": 0}
        gateway.order.create.return_value = remote
        gateway.order.payments.return_value = {"items": [], "count": 0}
        gateway.utility.verify_payment_signature.return_value = None
        gateway.payment.fetch.return_value = {
            "id": "pay_mock_123", "order_id": "order_mock_123", "amount": 19899,
            "currency": "INR", "status": "captured",
        }
        with patch("payments.views.client", return_value=gateway):
            created = self.client.post("/api/payments/create/", {"order_number": order_number}, format="json")
            self.assertEqual(created.status_code, 200)
            self.assertEqual(created.data["gateway_order_id"], "order_mock_123")
            verified = self.client.post("/api/payments/verify/", {
                "order_number": order_number, "razorpay_order_id": "order_mock_123",
                "razorpay_payment_id": "pay_mock_123", "razorpay_signature": "mock-signature",
            }, format="json")
        self.assertEqual(verified.status_code, 200)
        order = Order.objects.get(order_number=order_number)
        self.assertEqual(order.status, "placed")
        self.assertEqual(order.payment_status, "paid")
        self.assertFalse(order.stock_reserved)
        self.assertEqual(Payment.objects.get(order=order).status, "captured")
        self.assertEqual(self.session.cart_items.count(), 0)
