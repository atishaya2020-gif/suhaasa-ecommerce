from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from orders.models import Order
from payments.models import Payment, Refund
from products.models import Category, Product, ProductVariant
from .models import PageView
from .reporting import build_report


class AnalyticsReportingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="reporting-user", email="buyer@example.com")
        self.category = Category.objects.create(name="Test", slug="test")
        self.product = Product.objects.create(sku="TEST-P", slug="test-product", name="Test product", category=self.category, description="Test", price=Decimal("10.00"), is_active=True)
        self.variant = ProductVariant.objects.create(product=self.product, name="Default", sku="TEST-1", stock_quantity=5)

    def order(self, *, total="10.00", payment_status="paid", demo=False, email="buyer@example.com"):
        return Order.objects.create(user=self.user, email=email, full_name="Buyer", phone="1", address_line1="A", city="C", state="S", pincode="1", shipping_method="standard", subtotal=total, total=total, status="placed", payment_status=payment_status, is_demo_order=demo)

    def test_report_excludes_demo_and_separates_unpaid(self):
        self.order(total="10.00")
        self.order(total="99.00", payment_status="pending")
        self.order(total="100.00", demo=True)
        report = build_report(30)
        self.assertEqual(report["sales"]["paid_order_count"], 1)
        self.assertEqual(report["sales"]["unpaid_order_count"], 1)
        self.assertEqual(report["sales"]["gross"], "10.00")

    def test_processed_refund_reduces_net_but_preserves_paid_history(self):
        order = self.order(total="10.00")
        Refund.objects.create(order=order, amount="4.00", status="processed", gateway_refund_id="rf-test")
        report = build_report(30)
        self.assertEqual(report["sales"]["paid_order_count"], 1)
        self.assertEqual(report["sales"]["revenue"], "6.00")
        self.assertEqual(report["sales"]["refunded"], "4.00")

    def test_demo_order_never_enters_product_or_revenue_totals(self):
        demo = self.order(total="20.00", demo=True)
        from orders.models import OrderItem
        OrderItem.objects.create(order=demo, product=self.product, variant=self.variant, product_name="Test product", product_sku="TEST-1", variant_name="Default", unit_price="20.00", quantity=1, line_total="20.00")
        report = build_report(30)
        self.assertEqual(report["products"]["top"], [])
