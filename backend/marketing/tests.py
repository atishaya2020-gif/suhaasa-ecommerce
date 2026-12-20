from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from orders.models import Order
from .models import OrderDiscountSnapshot, Promotion, PromotionRedemption
from .services import confirm_promotion_redemption, release_promotion_redemption, validate_promotion


class PromotionValidationTests(TestCase):
    def setUp(self):
        self.promotion = Promotion.objects.create(code="save10", discount_type="percent", value=10)

    def test_percent_discount_is_server_calculated(self):
        promotion, discount, error = validate_promotion(" save10 ", Decimal("99.99"))
        self.assertEqual(promotion, self.promotion)
        self.assertEqual(discount, Decimal("9.99"))
        self.assertEqual(error, "")

    def test_expiry_minimum_and_usage_are_enforced(self):
        self.promotion.expires_at = timezone.now() - timedelta(seconds=1)
        self.promotion.save()
        self.assertIsNone(validate_promotion("save10", Decimal("100"))[0])
        self.promotion.expires_at = None
        self.promotion.minimum_subtotal = 200
        self.promotion.save()
        self.assertIsNone(validate_promotion("save10", Decimal("100"))[0])
        self.promotion.minimum_subtotal = 0
        self.promotion.usage_limit = 1
        self.promotion.usage_count = 1
        self.promotion.save()
        self.assertIsNone(validate_promotion("save10", Decimal("100"))[0])

    def test_pending_redemption_does_not_increment_until_confirmed_and_release_is_safe(self):
        order = Order.objects.create(
            user=get_user_model().objects.create_user(username="coupon-buyer"),
            email="coupon@example.com", full_name="Coupon Buyer", phone="9999999999",
            address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", subtotal=Decimal("100.00"), total=Decimal("199.00"),
            status="pending_payment", payment_status="pending", stock_reserved=False,
        )
        OrderDiscountSnapshot.objects.create(
            order=order, promotion=self.promotion, code="SAVE10", discount_type="percent",
            value=Decimal("10.00"), subtotal_before=Decimal("100.00"),
            discount_amount=Decimal("10.00"), subtotal_after=Decimal("90.00"),
        )
        redemption = PromotionRedemption.objects.create(
            promotion=self.promotion, order=order, user=order.user,
            discount_amount=Decimal("10.00"), code_snapshot="SAVE10",
        )
        self.assertEqual(self.promotion.refresh_from_db(), None)
        self.promotion.refresh_from_db()
        self.assertEqual(self.promotion.usage_count, 0)
        self.assertTrue(confirm_promotion_redemption(order))
        self.promotion.refresh_from_db()
        self.assertEqual(self.promotion.usage_count, 1)
        self.assertFalse(confirm_promotion_redemption(order))
        self.assertFalse(release_promotion_redemption(order))

    def test_unpaid_redemption_can_be_released_without_changing_snapshot(self):
        order = Order.objects.create(
            user=get_user_model().objects.create_user(username="coupon-buyer-2"),
            email="coupon2@example.com", full_name="Coupon Buyer", phone="9999999999",
            address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", subtotal=Decimal("100.00"), total=Decimal("199.00"),
            status="pending_payment", payment_status="pending", stock_reserved=False,
        )
        snapshot = OrderDiscountSnapshot.objects.create(
            order=order, promotion=self.promotion, code="SAVE10", discount_type="percent",
            value=Decimal("10.00"), subtotal_before=Decimal("100.00"),
            discount_amount=Decimal("10.00"), subtotal_after=Decimal("90.00"),
        )
        PromotionRedemption.objects.create(
            promotion=self.promotion, order=order, user=order.user,
            discount_amount=Decimal("10.00"), code_snapshot="SAVE10",
        )
        self.assertTrue(release_promotion_redemption(order))
        self.assertFalse(PromotionRedemption.objects.filter(order=order).exists())
        self.assertTrue(OrderDiscountSnapshot.objects.filter(pk=snapshot.pk).exists())

    def test_fixed_discount_never_makes_subtotal_negative(self):
        self.promotion.discount_type = Promotion.FIXED
        self.promotion.value = 500
        self.promotion.save()
        self.assertEqual(validate_promotion("save10", Decimal("100"))[1], Decimal("100.00"))
