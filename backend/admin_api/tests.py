import io
import json
import tempfile
from decimal import Decimal

from PIL import Image

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from unittest.mock import patch

from accounts.models import CustomerProfile
from orders.models import Order, OrderItem
from products.models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant


User = get_user_model()


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class AdminApiFoundationTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.owner = User.objects.create_user(username="owner", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.customer = User.objects.create_user(username="customer", password="StrongPass123!")
        self.staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.inactive = User.objects.create_user(username="inactive", password="StrongPass123!", is_staff=True, is_superuser=True, is_active=False)
        self.category = Category.objects.create(name="Admin API Category", slug="admin-api-category")
        self.product = Product.objects.create(sku="ADMIN-API-001", name="Admin API Product", slug="admin-api-product", category=self.category, description="API test product", price=Decimal("100.00"))
        ProductVariant.objects.create(product=self.product, name="Standard", sku="ADMIN-API-001-S", stock_quantity=4)

    def csrf(self):
        return self.client.get("/api/admin/csrf/").json()["csrfToken"]

    def login_owner(self):
        response = self.client.post("/api/admin/login/", {"username": "owner", "password": "StrongPass123!"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 200)

    def test_anonymous_customer_nonstaff_and_inactive_are_denied(self):
        self.assertIn(self.client.get("/api/admin/products/").status_code, (401, 403))
        for username in ("customer", "staff", "inactive"):
            self.client.logout()
            response = self.client.post("/api/admin/login/", {"username": username, "password": "StrongPass123!"}, HTTP_X_CSRFTOKEN=self.csrf())
            self.assertEqual(response.status_code, 401)

    def test_owner_login_session_reload_and_capabilities(self):
        self.login_owner()
        response = self.client.get("/api/admin/session/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["owner"])
        self.assertTrue(payload["user"]["is_superuser"])
        self.assertTrue(payload["capabilities"]["products_read"])
        self.assertEqual(self.client.get("/api/admin/products/").status_code, 200)

    def test_invalid_credentials_are_rejected(self):
        response = self.client.post("/api/admin/login/", {"username": "owner", "password": "wrong"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 401)

    def test_owner_username_is_required_and_not_auto_promoted(self):
        with self.settings(SVAASA_ADMIN_OWNER_USERNAME=""):
            response = self.client.post("/api/admin/login/", {"username": "owner", "password": "StrongPass123!"}, HTTP_X_CSRFTOKEN=self.csrf())
            self.assertEqual(response.status_code, 401)
        self.assertNotEqual(self.staff.username, settings.SVAASA_ADMIN_OWNER_USERNAME)

    def test_csrf_and_logout_invalidate_session(self):
        self.login_owner()
        self.assertEqual(self.client.post("/api/admin/logout/", HTTP_X_CSRFTOKEN="invalid").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/logout/", HTTP_X_CSRFTOKEN=self.csrf()).status_code, 200)
        self.assertEqual(self.client.get("/api/admin/session/").status_code, 401)
        self.assertIn(self.client.get("/api/admin/products/").status_code, (401, 403))

    def test_expired_session_rejects_all_protected_admin_reads_and_fresh_login_recovers(self):
        self.login_owner()
        self.assertEqual(self.client.get("/api/admin/session/").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/products/").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/orders/").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/dashboard/").status_code, 200)

        # SessionStore.flush() is Django's supported server-side session invalidation
        # mechanism and models an expired/invalidated session without changing the
        # configured production session age.
        self.client.session.flush()
        self.assertEqual(self.client.get("/api/admin/session/").status_code, 401)
        for endpoint in ("products/", "orders/", "dashboard/"):
            self.assertEqual(self.client.get(f"/api/admin/{endpoint}").status_code, 401)

        self.login_owner()
        self.assertEqual(self.client.get("/api/admin/session/").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/products/").status_code, 200)

    def test_lists_support_pagination_filtering_and_empty_results(self):
        self.login_owner()
        self.assertEqual(self.client.get("/api/admin/products/?search=does-not-exist&page_size=1").json()["count"], 0)
        response = self.client.get("/api/admin/products/?search=Admin&page_size=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)

    def test_product_listing_returns_authoritative_stock_image_status_and_filters(self):
        self.login_owner()
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        response = self.client.get("/api/admin/products/?active=false&availability=unpublished&page_size=1")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        row = payload["results"][0]
        self.assertEqual(row["stock_quantity"], 4)
        self.assertEqual(row["availability_status"], "unpublished")
        self.assertIsNone(row["primary_image"])
        self.assertEqual(self.client.get("/api/admin/products/?availability=invalid").json()["count"], 0)

    def test_owner_can_create_product_with_variant_and_initial_inventory(self):
        self.login_owner()
        response = self.client.post("/api/admin/products/create/", {
            "name": "Created Admin Product", "sku": "CREATED-ADMIN-001", "description": "Created through owner API.",
            "category": self.category.id, "price": "49.90", "is_active": "true",
            "variants": json.dumps([{"name":"Default","sku":"CREATED-ADMIN-001-V1","stock_quantity":4,"low_stock_threshold":2}]),
        }, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 201, response.json())
        product = Product.objects.get(sku="CREATED-ADMIN-001")
        variant = product.variants.get()
        self.assertEqual(variant.stock_quantity, 4)
        self.assertEqual(variant.inventory_adjustments.count(), 1)

    def test_product_create_rejects_duplicate_sku_invalid_category_and_unauthorized(self):
        duplicate = self.client.post("/api/admin/products/create/", {
            "name": "Duplicate", "sku": self.product.sku, "description": "x", "category": self.category.id, "price": "1.00",
        })
        self.assertIn(duplicate.status_code, (401, 403))
        self.login_owner()
        response = self.client.post("/api/admin/products/create/", {
            "name": "Duplicate", "sku": self.product.sku, "description": "x", "category": self.category.id, "price": "1.00",
        }, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 400)
        invalid_category = self.client.post("/api/admin/products/create/", {
            "name": "Invalid", "sku": "INVALID-001", "description": "x", "category": 999999, "price": "1.00",
        }, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(invalid_category.status_code, 400)

    def image_upload(self, name="product.png"):
        stream = io.BytesIO()
        Image.new("RGB", (2, 2), "white").save(stream, format="PNG")
        return SimpleUploadedFile(name, stream.getvalue(), content_type="image/png")

    def create_payload(self, **overrides):
        payload = {
            "name": "Validation Product", "sku": "VALIDATION-001", "description": "Validation product",
            "category": self.category.id, "price": "10.00", "variants": json.dumps([]),
        }
        payload.update(overrides)
        return payload

    def test_product_create_rejects_invalid_image_types_sizes_and_content(self):
        self.login_owner()
        for upload in (
            SimpleUploadedFile("bad.gif", b"GIF89a", content_type="image/gif"),
            SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1), content_type="image/png"),
            SimpleUploadedFile("fake.png", b"not-image", content_type="image/png"),
        ):
            response = self.client.post("/api/admin/products/create/", self.create_payload(images=upload), HTTP_X_CSRFTOKEN=self.csrf())
            self.assertEqual(response.status_code, 400)

    def test_product_create_rejects_invalid_variants_and_duplicate_variant_sku(self):
        self.login_owner()
        for variants in (
            [{"name": "", "sku": "BAD-1", "stock_quantity": 0}],
            [{"name": "Default", "sku": "ADMIN-API-001-S", "stock_quantity": 0}],
            [{"name": "Default", "sku": "DUP-1", "stock_quantity": -1}],
        ):
            response = self.client.post("/api/admin/products/create/", self.create_payload(variants=json.dumps(variants)), HTTP_X_CSRFTOKEN=self.csrf())
            self.assertEqual(response.status_code, 400)

    def test_product_create_rejects_malformed_variant_json(self):
        self.login_owner()
        for variants in ("{", '{"name":', "not-json", "123", '"default"', "{}"):
            response = self.client.post(
                "/api/admin/products/create/",
                self.create_payload(sku=f"MALFORMED-{variants[:8]}", variants=variants),
                HTTP_X_CSRFTOKEN=self.csrf(),
            )
            self.assertEqual(response.status_code, 400, variants)
        self.assertFalse(Product.objects.filter(sku__startswith="MALFORMED-").exists())

    def test_product_create_accepts_empty_variant_list(self):
        self.login_owner()
        response = self.client.post(
            "/api/admin/products/create/",
            self.create_payload(name="Empty Variants", sku="EMPTY-VARIANTS", variants="[]"),
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(Product.objects.get(sku="EMPTY-VARIANTS").variants.count(), 0)

    def test_product_create_rejects_invalid_prices_and_inactive_category(self):
        self.login_owner()
        inactive = Category.objects.create(name="Inactive", slug="inactive", is_active=False)
        for payload in (self.create_payload(price="-1"), self.create_payload(compare_at_price="-1"), self.create_payload(category=inactive.id)):
            response = self.client.post("/api/admin/products/create/", payload, HTTP_X_CSRFTOKEN=self.csrf())
            self.assertEqual(response.status_code, 400)

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_product_create_rolls_back_uploaded_files_after_related_failure(self):
        self.login_owner()
        upload = self.image_upload("rollback.png")
        payload = self.create_payload(
            name="Rollback Product", sku="ROLLBACK-001", images=upload,
            variants=json.dumps([{"name": "Default", "sku": "ROLLBACK-001-V1", "stock_quantity": 3}]),
        )
        with patch("admin_api.serializers.adjust_inventory", side_effect=RuntimeError("forced related failure")):
            response = self.client.post("/api/admin/products/create/", payload, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 500)
        self.assertFalse(Product.objects.filter(sku="ROLLBACK-001").exists())
        self.assertFalse(ProductVariant.objects.filter(sku="ROLLBACK-001-V1").exists())
        self.assertEqual(ProductImage.objects.filter(product__sku="ROLLBACK-001").count(), 0)
        self.assertFalse(default_storage.exists("products/rollback.png"))


    def test_product_detail_is_owner_only_and_uses_slug(self):
        self.login_owner()
        response = self.client.get(f"/api/admin/products/{self.product.slug}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sku"], self.product.sku)
        self.client.logout()
        self.assertIn(self.client.get(f"/api/admin/products/{self.product.slug}/").status_code, (401, 403))

    def test_dashboard_excludes_demo_orders_from_financial_metrics(self):
        self.login_owner()
        Order.objects.create(user=self.customer, email="customer@example.com", full_name="Customer", phone="123", address_line1="Address", city="City", state="State", pincode="123456", shipping_method="standard", subtotal=100, total=100, status="placed", payment_status="paid", is_demo_order=True)
        response = self.client.get("/api/admin/dashboard/?period=30")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sales"]["revenue"], "0.00")
        self.assertEqual(response.json()["sales"]["paid_order_count"], 0)

    def test_dashboard_counts_profiles_catalog_and_action_orders(self):
        self.login_owner()
        CustomerProfile.objects.create(user=self.customer)
        Product.objects.create(sku="ADMIN-API-002", name="Inactive Product", slug="inactive-product", category=self.category, description="Inactive", price=Decimal("20.00"), is_active=False)
        order = Order.objects.create(user=self.customer, email="customer@example.com", full_name="Customer", phone="123", address_line1="Address", city="City", state="State", pincode="123456", shipping_method="standard", subtotal=25, total=25, status="processing", payment_status="paid", is_demo_order=False)
        OrderItem.objects.create(order=order, product=self.product, product_name=self.product.name, product_sku=self.product.sku, variant_name="Standard", unit_price=25, quantity=1, line_total=25)
        payload = self.client.get("/api/admin/dashboard/?period=30").json()
        self.assertEqual(payload["sales"]["customer_count"], 1)
        self.assertEqual(payload["products"], {"total_products": 2, "active_products": 1, "inactive_products": 1})
        self.assertEqual(payload["orders"]["action_required"], 1)
        self.assertEqual(sum((Decimal(row["revenue"]) for row in payload["sales_series"]), Decimal("0.00")), Decimal("25.00"))
        self.assertEqual(len(payload["sales_series"]), 30)
        self.assertEqual(payload["category_revenue"][0]["name"], self.category.name)

    def test_dashboard_customer_count_ignores_reporting_period(self):
        self.login_owner()
        CustomerProfile.objects.create(user=self.customer)
        self.assertEqual(self.client.get("/api/admin/dashboard/?period=7").json()["sales"]["customer_count"], 1)
        self.assertEqual(self.client.get("/api/admin/dashboard/?period=90").json()["sales"]["customer_count"], 1)
