from decimal import Decimal

from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model

from orders.models import Order
from products.models import Product, ProductVariant, Category


User = get_user_model()


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class AdminOrderApiM404133Tests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.customer = User.objects.create_user(username="customer", password="StrongPass123!", email="customer@example.com")
        category = Category.objects.create(name="M4 Category", slug="m4-category")
        self.product = Product.objects.create(sku="M4-PRODUCT", name="M4 Product", slug="m4-product", category=category, description="test", price=Decimal("10.00"))
        self.variant = ProductVariant.objects.create(product=self.product, name="Default", sku="M4-VARIANT", stock_quantity=3)
        self.order = Order.objects.create(
            user=self.customer, email=self.customer.email, full_name="Customer", phone="123",
            address_line1="Address", city="City", state="State", pincode="123456",
            shipping_method="standard", subtotal=Decimal("10.00"), total=Decimal("10.00"), status="placed",
        )

    def login_owner(self):
        self.client.login(username="owner", password="StrongPass123!")

    def test_order_list_and_detail_are_owner_authorized(self):
        self.login_owner()
        listing = self.client.get("/api/admin/orders/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["count"], 1)
        detail = self.client.get(f"/api/admin/orders/{self.order.order_number}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["order_number"], self.order.order_number)
        self.client.logout()
        self.assertIn(self.client.get("/api/admin/orders/").status_code, (401, 403))

    def test_status_transition_valid_invalid_and_stale(self):
        self.login_owner()
        url = f"/api/admin/orders/{self.order.order_number}/status/"
        valid = self.client.post(url, {"status": "processing", "expected_status": "placed"}, content_type="application/json")
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(valid.json()["status"], "processing")
        stale = self.client.post(url, {"status": "shipped", "expected_status": "placed"}, content_type="application/json")
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "stale_order")
        invalid = self.client.post(url, {"status": "delivered", "expected_status": "processing"}, content_type="application/json")
        self.assertEqual(invalid.status_code, 409)
        self.assertEqual(invalid.json()["code"], "invalid_transition")

    def test_demo_transition_does_not_change_inventory(self):
        demo = Order.objects.create(
            email="demo@example.com", full_name="Demo", phone="123", address_line1="Address", city="City",
            state="State", pincode="123456", shipping_method="standard", subtotal=10, total=10,
            status="placed", is_demo_order=True,
        )
        self.login_owner()
        response = self.client.post(f"/api/admin/orders/{demo.order_number}/status/", {"status": "cancelled", "expected_status": "placed"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 3)

    def test_global_search_is_bounded_and_owner_only(self):
        self.login_owner()
        response = self.client.get("/api/admin/search/?q=M4&limit=1")
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(response.json()["results"]), 4)
        self.client.logout()
        self.assertIn(self.client.get("/api/admin/search/?q=M4").status_code, (401, 403))
