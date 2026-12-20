import io
import tempfile
from decimal import Decimal
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.test.client import encode_multipart, BOUNDARY

from orders.models import Order, OrderItem
from products.models import Category, Product


User = get_user_model()


def image_upload(name="category.png"):
    stream = io.BytesIO()
    Image.new("RGB", (3, 3), "white").save(stream, format="PNG")
    return SimpleUploadedFile(name, stream.getvalue(), content_type="image/png")


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class CategoryManagementApiTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.override_media = override_settings(MEDIA_ROOT=self.media.name)
        self.override_media.enable()
        self.addCleanup(self.override_media.disable)
        self.addCleanup(self.media.cleanup)
        self.client = Client(enforce_csrf_checks=True)
        self.owner = User.objects.create_user(username="owner", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.customer = User.objects.create_user(username="customer", password="StrongPass123!")
        self.staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.inactive = User.objects.create_user(username="inactive", password="StrongPass123!", is_staff=True, is_superuser=True, is_active=False)
        self.category = Category.objects.create(name="Default Linen", slug="default-linen")
        self.other = Category.objects.create(name="Other Linen", slug="other-linen", is_active=False)
        self.product = Product.objects.create(sku="CAT-001", name="Category Product", slug="category-product", category=self.category, description="Product", price=Decimal("20.00"))

    def csrf(self):
        return self.client.get("/api/admin/csrf/").json()["csrfToken"]

    def login(self, username="owner"):
        response = self.client.post("/api/admin/login/", {"username": username, "password": "StrongPass123!"}, HTTP_X_CSRFTOKEN=self.csrf())
        return response

    def patch(self, url, data):
        return self.client.patch(url, data, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())

    def test_owner_crud_search_filter_pagination_and_relationship_integrity(self):
        self.assertEqual(self.login().status_code, 200)
        listed = self.client.get("/api/admin/categories/?page_size=1")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["count"], 2)
        self.assertEqual(self.client.get("/api/admin/categories/?search=Default").json()["count"], 1)
        self.assertEqual(self.client.get("/api/admin/categories/?active=false").json()["count"], 1)
        created = self.client.post("/api/admin/categories/", {"name": "New Category", "slug": "new-category", "description": "New"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(created.status_code, 201)
        category_id = created.json()["id"]
        detail = self.client.get(f"/api/admin/categories/{category_id}/")
        self.assertEqual(detail.status_code, 200)
        renamed = self.patch(f"/api/admin/categories/{self.category.id}/", {"name": "Renamed Linen", "slug": "renamed-linen", "description": "Updated"})
        self.assertEqual(renamed.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.category_id, self.category.id)
        self.assertEqual(self.client.get(f"/api/admin/categories/{self.category.id}/").json()["name"], "Renamed Linen")
        duplicate = self.client.post("/api/admin/categories/", {"name": "Renamed Linen", "slug": "unique-new"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(duplicate.status_code, 400)
        duplicate_slug = self.client.post("/api/admin/categories/", {"name": "Another", "slug": "renamed-linen"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(duplicate_slug.status_code, 400)

    def test_authorization_and_csrf_matrix(self):
        self.assertIn(self.client.get("/api/admin/categories/").status_code, (401, 403))
        for username in ("customer", "staff", "inactive"):
            self.client.logout()
            self.assertEqual(self.login(username).status_code, 401)
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.post("/api/admin/categories/", {"name": "No CSRF", "slug": "no-csrf"}).status_code, 403)

    def test_image_upload_replacement_cleanup_and_external_url_preservation(self):
        self.assertEqual(self.login().status_code, 200)
        first = self.client.post("/api/admin/categories/", {"name": "Image Category", "slug": "image-category", "image": image_upload("first.png")}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(first.status_code, 201)
        category_id = first.json()["id"]
        category = Category.objects.get(id=category_id)
        old_name = category.image.name
        self.assertTrue(default_storage.exists(old_name))
        with self.captureOnCommitCallbacks(execute=True):
            second = self.client.generic("PATCH", f"/api/admin/categories/{category_id}/", encode_multipart(BOUNDARY, {"image": image_upload("second.png")}), content_type=f"multipart/form-data; boundary={BOUNDARY}", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(second.status_code, 200)
        category.refresh_from_db()
        self.assertTrue(default_storage.exists(category.image.name))
        self.assertFalse(default_storage.exists(old_name))
        external = self.client.post("/api/admin/categories/", {"name": "External Image", "slug": "external-image", "image_url": "https://example.invalid/category.png"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(external.status_code, 201)
        self.assertEqual(Category.objects.get(id=external.json()["id"]).image_url, "https://example.invalid/category.png")

    def test_invalid_image_and_failed_update_do_not_replace_existing_file(self):
        self.assertEqual(self.login().status_code, 200)
        created = self.client.post("/api/admin/categories/", {"name": "Stable Image", "slug": "stable-image", "image": image_upload()}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(created.status_code, 201)
        category = Category.objects.get(id=created.json()["id"])
        old_name = category.image.name
        invalid = self.client.generic("PATCH", f"/api/admin/categories/{category.id}/", encode_multipart(BOUNDARY, {"image": SimpleUploadedFile("bad.txt", b"not-image", content_type="text/plain")}), content_type=f"multipart/form-data; boundary={BOUNDARY}", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(invalid.status_code, 400)
        self.assertTrue(default_storage.exists(old_name))
        with patch("admin_api.serializers.Category.save", side_effect=RuntimeError("forced failure")):
            failed = self.client.generic("PATCH", f"/api/admin/categories/{category.id}/", encode_multipart(BOUNDARY, {"image": image_upload("failed.png")}), content_type=f"multipart/form-data; boundary={BOUNDARY}", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(failed.status_code, 500)
        category.refresh_from_db()
        self.assertTrue(default_storage.exists(old_name))
        self.assertEqual(category.image.name, old_name)

    def test_historical_order_record_survives_category_edit(self):
        self.assertEqual(self.login().status_code, 200)
        order = Order.objects.create(order_number="CAT-ORDER-001", email="customer@example.com", full_name="Customer", phone="000", address_line1="Test", city="Test", state="Test", pincode="000000", shipping_method="standard", shipping_amount=0, subtotal=20, total=20, status="pending_payment", payment_status="pending")
        item = OrderItem.objects.create(order=order, product=self.product, product_name=self.product.name, product_sku=self.product.sku, unit_price=20, quantity=1, line_total=20, image_url="/media/products/history.png")
        response = self.patch(f"/api/admin/categories/{self.category.id}/", {"name": "Historical Rename", "slug": "historical-rename"})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.image_url, "/media/products/history.png")
