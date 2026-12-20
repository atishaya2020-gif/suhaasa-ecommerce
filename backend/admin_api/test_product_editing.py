import io
import tempfile
from decimal import Decimal
from unittest import mock

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from commerce.models import CartItem, GuestSession
from orders.models import Order, OrderItem
from payments.models import Payment, Refund
from products.models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant


User = get_user_model()


def image_upload(name="product.png", content_type="image/png", fmt="PNG"):
    stream = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(stream, format=fmt)
    return SimpleUploadedFile(name, stream.getvalue(), content_type=content_type)


@override_settings(SVAASA_ADMIN_OWNER_USERNAME="owner")
class ProductEditingApiTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.owner = User.objects.create_user(username="owner", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.customer = User.objects.create_user(username="customer", password="StrongPass123!")
        self.other_staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True, is_superuser=True)
        self.category = Category.objects.create(name="Edit Category", slug="edit-category")
        self.other_category = Category.objects.create(name="Other Category", slug="other-category")
        self.product = Product.objects.create(
            sku="EDIT-001", name="Editable Product", slug="editable-product", category=self.category,
            description="Original description", fabric="Cotton", price=Decimal("100.00"),
            compare_at_price=Decimal("120.00"), highlights=["Original"],
        )
        self.variant = ProductVariant.objects.create(product=self.product, name="Standard", sku="EDIT-001-S", stock_quantity=5, low_stock_threshold=2)
        self.other_product = Product.objects.create(
            sku="EDIT-002", name="Other Product", slug="other-product", category=self.category,
            description="Other", price=Decimal("20.00"),
        )
        self.other_variant = ProductVariant.objects.create(product=self.other_product, name="Standard", sku="EDIT-002-S", stock_quantity=2)

    def csrf(self):
        return self.client.get("/api/admin/csrf/").json()["csrfToken"]

    def login_owner(self):
        response = self.client.post(
            "/api/admin/login/", {"username": "owner", "password": "StrongPass123!"},
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(response.status_code, 200)

    def patch(self, url, payload):
        return self.client.patch(url, payload, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())

    def test_editor_endpoint_authorization_matrix(self):
        inactive_owner = User.objects.create_user(username="inactive-owner", password="StrongPass123!", is_staff=True, is_superuser=True, is_active=False)
        permissionless_owner = User.objects.create_user(username="owner-no-perms", password="StrongPass123!", is_staff=True, is_superuser=False)
        identities = {
            "anonymous": None,
            "customer": self.customer,
            "non_owner_staff": self.other_staff,
            "inactive_owner": inactive_owner,
            "owner_without_permissions": permissionless_owner,
            "designated_owner": self.owner,
        }
        endpoints = [
            ("GET", "/api/admin/products/editable-product/edit/", None),
            ("GET", "/api/admin/products/", None),
            ("PATCH", "/api/admin/products/editable-product/", {"name": "Matrix"}),
            ("POST", "/api/admin/products/editable-product/variants/", {}),
            ("PATCH", f"/api/admin/products/editable-product/variants/{self.variant.id}/", {"name": ""}),
            ("POST", f"/api/admin/products/editable-product/variants/{self.variant.id}/activate/", {}),
            ("POST", "/api/admin/products/editable-product/inventory/adjustments/", {}),
            ("GET", "/api/admin/inventory/variants/", None),
            ("GET", "/api/admin/inventory/history/", None),
            ("POST", "/api/admin/products/editable-product/images/", {}),
            ("PATCH", "/api/admin/products/editable-product/images/999999/", {"alt_text": "Matrix"}),
            ("PATCH", "/api/admin/products/editable-product/images/order/", {"image_ids": []}),
            ("POST", "/api/admin/products/editable-product/images/999999/primary/", {}),
            ("DELETE", "/api/admin/products/editable-product/images/999999/", None),
        ]
        for identity, user in identities.items():
            self.client.logout()
            if user is not None:
                self.client.force_login(user)
            csrf = self.csrf()
            for method, url, payload in endpoints:
                kwargs = {"HTTP_X_CSRFTOKEN": csrf} if method != "GET" else {}
                if method == "GET":
                    response = self.client.get(url)
                elif method == "PATCH":
                    response = self.client.patch(url, payload, content_type="application/json", **kwargs)
                elif method == "POST":
                    response = self.client.post(url, payload, content_type="application/json", **kwargs)
                else:
                    response = self.client.delete(url, **kwargs)
                if identity == "designated_owner":
                    self.assertNotIn(response.status_code, (401, 403), (identity, method, url, response.content))
                else:
                    self.assertIn(response.status_code, (401, 403), (identity, method, url, response.status_code))

    def test_editor_mutations_require_csrf_for_designated_owner(self):
        self.login_owner()
        mutations = [
            ("patch", "/api/admin/products/editable-product/", {"name": "No CSRF"}),
            ("post", "/api/admin/products/editable-product/variants/", {}),
            ("patch", f"/api/admin/products/editable-product/variants/{self.variant.id}/", {"name": "No CSRF"}),
            ("post", f"/api/admin/products/editable-product/variants/{self.variant.id}/activate/", {}),
            ("post", "/api/admin/products/editable-product/inventory/adjustments/", {}),
            ("post", "/api/admin/products/editable-product/images/", {}),
            ("patch", "/api/admin/products/editable-product/images/order/", {"image_ids": []}),
            ("post", "/api/admin/products/editable-product/images/999999/primary/", {}),
            ("delete", "/api/admin/products/editable-product/images/999999/", None),
        ]
        for method, url, payload in mutations:
            response = getattr(self.client, method)(url, payload or {}, content_type="application/json") if method != "delete" else self.client.delete(url)
            self.assertEqual(response.status_code, 403, (method, url, response.content))

    def test_edit_payload_contains_editable_fields_variants_images_and_version(self):
        self.login_owner()
        response = self.client.get("/api/admin/products/editable-product/edit/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["sku"], self.product.sku)
        self.assertEqual(payload["slug"], self.product.slug)
        self.assertEqual(payload["variants"][0]["id"], self.variant.id)
        self.assertIn("updated_at", payload)
        self.assertIn("highlights", payload)

    def test_partial_patch_preserves_omitted_fields_and_identity(self):
        self.login_owner()
        before = self.product.updated_at
        response = self.patch("/api/admin/products/editable-product/", {"name": "Renamed Product"})
        self.assertEqual(response.status_code, 200, response.content)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Renamed Product")
        self.assertEqual(self.product.description, "Original description")
        self.assertEqual(self.product.slug, "editable-product")
        self.assertEqual(self.product.sku, "EDIT-001")
        self.assertGreater(self.product.updated_at, before)

    def test_patch_rejects_stock_identity_and_invalid_pricing(self):
        self.login_owner()
        for payload in (
            {"sku": "CHANGED"},
            {"slug": "changed"},
            {"stock_quantity": 999},
            {"price": "-1.00"},
            {"price": "1.234"},
            {"price": "100.00", "compare_at_price": "99.99"},
        ):
            response = self.patch("/api/admin/products/editable-product/", payload)
            self.assertEqual(response.status_code, 400, (payload, response.content))
        self.product.refresh_from_db()
        self.assertEqual(self.product.sku, "EDIT-001")
        self.assertEqual(self.product.slug, "editable-product")
        self.assertEqual(self.variant.stock_quantity, 5)

    def test_patch_rejects_inactive_or_missing_category_and_missing_product(self):
        self.login_owner()
        inactive = Category.objects.create(name="Inactive Edit", slug="inactive-edit", is_active=False)
        for category in (inactive.id, 999999):
            response = self.patch("/api/admin/products/editable-product/", {"category": category})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/admin/products/missing/edit/").status_code, 404)

    def test_stale_patch_returns_conflict_without_changing_product(self):
        self.login_owner()
        version = self.client.get("/api/admin/products/editable-product/edit/").json()["updated_at"]
        first = self.patch("/api/admin/products/editable-product/", {"name": "First", "updated_at": version})
        self.assertEqual(first.status_code, 200)
        second = self.patch("/api/admin/products/editable-product/", {"name": "Stale", "updated_at": version})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["code"], "stale_product")
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "First")

    def test_malformed_product_version_is_rejected(self):
        self.login_owner()
        original = self.product.name
        for version in ("not-a-timestamp", "2026-13-40", "yesterday"):
            response = self.patch("/api/admin/products/editable-product/", {"name": "Should Not Save", "updated_at": version})
            self.assertEqual(response.status_code, 400, version)
            self.assertEqual(response.json()["code"], "invalid_product_version")
        omitted = self.patch("/api/admin/products/editable-product/", {"name": "Omitted Version"})
        self.assertEqual(omitted.status_code, 200)
        blank = self.patch("/api/admin/products/editable-product/", {"name": "Blank Version", "updated_at": ""})
        self.assertEqual(blank.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Blank Version")
        self.assertNotEqual(self.product.name, original)

    def test_variant_create_persists_initial_stock_through_inventory_service(self):
        self.login_owner()
        before = InventoryAdjustment.objects.count()
        created = self.client.post(
            "/api/admin/products/editable-product/variants/",
            {"name": "Small", "sku": "EDIT-001-SM", "stock_quantity": 7, "low_stock_threshold": 1, "is_active": True},
            content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf(), HTTP_IDEMPOTENCY_KEY="variant-initial-stock-1",
        )
        self.assertEqual(created.status_code, 201, created.content)
        variant = ProductVariant.objects.get(pk=created.json()["id"])
        self.assertEqual(variant.stock_quantity, 7)
        self.assertEqual(InventoryAdjustment.objects.count(), before + 1)
        adjustment = variant.inventory_adjustments.get()
        self.assertEqual((adjustment.quantity_before, adjustment.quantity_change, adjustment.quantity_after), (0, 7, 7))
        self.assertEqual(adjustment.note, "Initial stock")
        self.assertEqual(adjustment.adjusted_by, self.owner)

    def test_variant_create_repeated_key_reuses_variant_without_duplicate_adjustment(self):
        self.login_owner()
        payload = {"name": "Retry Safe", "sku": "EDIT-001-RETRY", "stock_quantity": 6, "low_stock_threshold": 1, "is_active": True}
        headers = {"HTTP_X_CSRFTOKEN": self.csrf(), "HTTP_IDEMPOTENCY_KEY": "variant-retry-safe-1"}
        first = self.client.post("/api/admin/products/editable-product/variants/", payload, content_type="application/json", **headers)
        second = self.client.post("/api/admin/products/editable-product/variants/", payload, content_type="application/json", **headers)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["id"], first.json()["id"])
        variant = ProductVariant.objects.get(sku=payload["sku"])
        self.assertEqual(variant.stock_quantity, 6)
        self.assertEqual(variant.inventory_adjustments.count(), 1)

    def test_variant_create_same_key_with_conflicting_data_is_rejected(self):
        self.login_owner()
        headers = {"HTTP_X_CSRFTOKEN": self.csrf(), "HTTP_IDEMPOTENCY_KEY": "variant-conflict-1"}
        first = self.client.post("/api/admin/products/editable-product/variants/", {"name": "Conflict", "sku": "EDIT-001-CONFLICT", "stock_quantity": 2, "is_active": True}, content_type="application/json", **headers)
        second = self.client.post("/api/admin/products/editable-product/variants/", {"name": "Conflict Changed", "sku": "EDIT-001-CONFLICT-2", "stock_quantity": 4, "is_active": True}, content_type="application/json", **headers)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(ProductVariant.objects.filter(creation_idempotency_key="variant-conflict-1").count(), 1)

    def test_variant_create_zero_initial_stock_has_no_adjustment(self):
        self.login_owner()
        created = self.client.post(
            "/api/admin/products/editable-product/variants/",
            {"name": "Zero", "sku": "EDIT-001-ZERO", "stock_quantity": 0, "low_stock_threshold": 1, "is_active": True},
            content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf(), HTTP_IDEMPOTENCY_KEY="variant-zero-stock-1",
        )
        self.assertEqual(created.status_code, 201, created.content)
        variant = ProductVariant.objects.get(pk=created.json()["id"])
        self.assertEqual(variant.stock_quantity, 0)
        self.assertFalse(variant.inventory_adjustments.exists())

    def test_variant_create_rejects_invalid_initial_stock(self):
        self.login_owner()
        for stock in (-1, "not-an-integer"):
            response = self.client.post(
                "/api/admin/products/editable-product/variants/",
                {"name": f"Invalid {stock}", "sku": f"EDIT-001-INVALID-{stock}", "stock_quantity": stock, "is_active": True},
                content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf(),
            )
            self.assertEqual(response.status_code, 400)
        self.assertFalse(ProductVariant.objects.filter(product=self.product, name__startswith="Invalid").exists())

    def test_variant_create_update_activation_and_stock_protection(self):
        self.login_owner()
        created = self.client.post(
            "/api/admin/products/editable-product/variants/",
            {"name": "Small", "sku": "EDIT-001-SM", "low_stock_threshold": 1, "is_active": True},
            content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf(), HTTP_IDEMPOTENCY_KEY="variant-update-1",
        )
        self.assertEqual(created.status_code, 201, created.content)
        new_id = created.json()["id"]
        updated = self.patch(f"/api/admin/products/editable-product/variants/{new_id}/", {"name": "Small Updated", "low_stock_threshold": 3})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["id"], new_id)
        blocked = self.patch(f"/api/admin/products/editable-product/variants/{new_id}/", {"stock_quantity": 20})
        self.assertEqual(blocked.status_code, 400)
        deactivated = self.client.post(f"/api/admin/products/editable-product/variants/{new_id}/deactivate/", {}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.json()["is_active"])
        activated = self.client.post(f"/api/admin/products/editable-product/variants/{new_id}/activate/", {}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertTrue(activated.json()["is_active"])
        invalid_action = self.client.post(f"/api/admin/products/editable-product/variants/{new_id}/toggle/", {}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(invalid_action.status_code, 400)
        self.assertTrue(ProductVariant.objects.get(pk=new_id).is_active)

    def test_variant_duplicate_cross_product_and_no_delete(self):
        self.login_owner()
        duplicate_name = self.patch(f"/api/admin/products/editable-product/variants/{self.variant.id}/", {"name": "Standard"})
        self.assertEqual(duplicate_name.status_code, 200)
        cross_product = self.patch(f"/api/admin/products/editable-product/variants/{self.other_variant.id}/", {"name": "Wrong Product"})
        self.assertEqual(cross_product.status_code, 404)
        self.assertEqual(self.client.delete(f"/api/admin/products/editable-product/variants/{self.variant.id}/", HTTP_X_CSRFTOKEN=self.csrf()).status_code, 405)

    def test_inventory_adjustment_uses_service_and_actor_and_rejects_invalid_changes(self):
        self.login_owner()
        created = self.client.post(
            "/api/admin/products/editable-product/inventory/adjustments/",
            {"variant_id": self.variant.id, "quantity_change": 3, "reason": "restock", "note": "Edit test"},
            content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 8)
        audit = InventoryAdjustment.objects.get(pk=created.json()["adjustment"]["id"])
        self.assertEqual(audit.adjusted_by, self.owner)
        self.assertEqual((audit.quantity_before, audit.quantity_after), (5, 8))
        zero = self.client.post("/api/admin/products/editable-product/inventory/adjustments/", {"variant_id": self.variant.id, "quantity_change": 0, "reason": "restock"}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(zero.status_code, 400)
        negative = self.client.post("/api/admin/products/editable-product/inventory/adjustments/", {"variant_id": self.variant.id, "quantity_change": -99, "reason": "correction"}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(negative.status_code, 409)
        wrong_product = self.client.post("/api/admin/products/editable-product/inventory/adjustments/", {"variant_id": self.other_variant.id, "quantity_change": 1, "reason": "restock"}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(wrong_product.status_code, 404)

    def test_product_image_list_is_a_dedicated_read_endpoint(self):
        self.login_owner()
        first = ProductImage.objects.create(product=self.product, url="https://example.invalid/first.jpg", sort_order=1)
        second = ProductImage.objects.create(product=self.product, url="https://example.invalid/second.jpg", sort_order=0)
        response = self.client.get("/api/admin/products/editable-product/images/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [second.id, first.id])

    def test_image_upload_primary_delete_promotion_and_external_url(self):
        self.login_owner()
        first = self.client.post("/api/admin/products/editable-product/images/", {"image": image_upload(), "is_primary": "true"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(first.status_code, 201, first.content)
        first_id = first.json()[0]["id"]
        second = self.client.post("/api/admin/products/editable-product/images/", {"image": image_upload("second.png"), "alt_text": "Second"}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(second.status_code, 201, second.content)
        second_id = second.json()[-1]["id"]
        promote = self.client.post(f"/api/admin/products/editable-product/images/{second_id}/primary/", {}, content_type="application/json", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(promote.status_code, 200)
        delete = self.client.delete(f"/api/admin/products/editable-product/images/{second_id}/", HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(delete.status_code, 204)
        remaining = ProductImage.objects.get(pk=first_id)
        self.assertTrue(remaining.is_primary)
        fresh_images = self.client.get("/api/admin/products/editable-product/images/").json()
        self.assertEqual([img["id"] for img in fresh_images], [first_id])
        self.assertTrue(fresh_images[0]["is_primary"])
        fresh_edit = self.client.get("/api/admin/products/editable-product/edit/").json()
        self.assertEqual([img["id"] for img in fresh_edit["images"]], [first_id])
        self.assertTrue(fresh_edit["images"][0]["is_primary"])
        external = ProductImage.objects.create(product=self.product, url="https://example.invalid/remote.jpg", sort_order=2)
        self.assertEqual(self.client.delete(f"/api/admin/products/editable-product/images/{external.id}/", HTTP_X_CSRFTOKEN=self.csrf()).status_code, 204)

    def test_product_editor_can_delete_last_image_and_media_library_cannot(self):
        self.login_owner()
        image = ProductImage.objects.create(product=self.product, url="https://example.invalid/only.jpg", is_primary=True)
        response = self.client.delete(
            f"/api/admin/products/editable-product/images/{image.id}/",
            HTTP_X_CSRFTOKEN=self.csrf(),
            HTTP_X_PRODUCT_IMAGE_DELETE_POLICY="product_editor",
        )
        # Product-editor workflow explicitly permits zero images.
        self.assertEqual(response.status_code, 204)
        self.assertFalse(ProductImage.objects.filter(pk=image.id).exists())
        image = ProductImage.objects.create(product=self.product, url="https://example.invalid/only-again.jpg", is_primary=True)
        # Media Library workflow protects the final image of an active product.
        response = self.client.delete(
            f"/api/admin/products/editable-product/images/{image.id}/",
            HTTP_X_CSRFTOKEN=self.csrf(),
            HTTP_X_PRODUCT_IMAGE_DELETE_POLICY="media_library",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "media_last_active_product_image")
        self.assertTrue(ProductImage.objects.filter(pk=image.id).exists())

    def test_image_validation_and_csrf_permissions(self):
        forged = SimpleUploadedFile("fake.png", b"not-an-image", content_type="image/png")
        self.login_owner()
        response = self.client.post("/api/admin/products/editable-product/images/", {"image": forged}, HTTP_X_CSRFTOKEN=self.csrf())
        self.assertEqual(response.status_code, 400)
        self.client.logout()
        self.assertIn(self.client.patch("/api/admin/products/editable-product/", {"name": "No auth"}, content_type="application/json").status_code, (401, 403))
        self.login_owner()
        self.assertEqual(self.client.patch("/api/admin/products/editable-product/", {"name": "No csrf"}, content_type="application/json").status_code, 403)

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_uploaded_file_is_removed_after_commit_and_invalid_upload_leaves_no_file(self):
        self.login_owner()
        uploaded = self.client.post(
            "/api/admin/products/editable-product/images/",
            {"image": image_upload("lifecycle.png")},
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.content)
        image = ProductImage.objects.get(product=self.product, image__isnull=False)
        stored_name = image.image.name
        self.assertTrue(default_storage.exists(stored_name))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(
                f"/api/admin/products/editable-product/images/{image.id}/",
                HTTP_X_CSRFTOKEN=self.csrf(),
            ).status_code, 204)
        self.assertFalse(default_storage.exists(stored_name))
        self.assertFalse(ProductImage.objects.filter(pk=image.id).exists())
        forged = SimpleUploadedFile("invalid.png", b"not-an-image", content_type="image/png")
        rejected = self.client.post(
            "/api/admin/products/editable-product/images/",
            {"image": forged},
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(list(default_storage.listdir("products")[1]), [])

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_shared_stored_file_is_deleted_only_after_last_image_reference(self):
        self.login_owner()
        upload = self.client.post(
            "/api/admin/products/editable-product/images/",
            {"image": image_upload("shared.png")},
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(upload.status_code, 201)
        source = ProductImage.objects.get(product=self.product, image__isnull=False)
        shared_name = source.image.name
        duplicate = ProductImage.objects.create(product=self.product, image=shared_name, alt_text="Duplicate")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(
                f"/api/admin/products/editable-product/images/{source.id}/",
                HTTP_X_CSRFTOKEN=self.csrf(),
            ).status_code, 204)
        self.assertTrue(default_storage.exists(shared_name))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(
                f"/api/admin/products/editable-product/images/{duplicate.id}/",
                HTTP_X_CSRFTOKEN=self.csrf(),
            ).status_code, 204)
        self.assertFalse(default_storage.exists(shared_name))

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_image_delete_storage_failure_keeps_database_operation_committed(self):
        self.login_owner()
        uploaded = self.client.post(
            "/api/admin/products/editable-product/images/",
            {"image": image_upload("delete-failure.png")},
            HTTP_X_CSRFTOKEN=self.csrf(),
        )
        self.assertEqual(uploaded.status_code, 201)
        image = ProductImage.objects.get(product=self.product, image__isnull=False)
        stored_name = image.image.name
        with mock.patch("admin_api.views._delete_stored_file", side_effect=OSError("storage unavailable")):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.delete(
                    f"/api/admin/products/editable-product/images/{image.id}/",
                    HTTP_X_CSRFTOKEN=self.csrf(),
                )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(ProductImage.objects.filter(pk=image.id).exists())
        self.assertTrue(default_storage.exists(stored_name))

    def test_cross_product_image_mutations_are_scoped(self):
        self.login_owner()
        other_image = ProductImage.objects.create(product=self.other_product, url="https://example.invalid/other.jpg")
        csrf = self.csrf()
        self.assertEqual(self.client.patch(
            f"/api/admin/products/editable-product/images/{other_image.id}/",
            {"alt_text": "wrong"}, content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
        ).status_code, 404)
        self.assertEqual(self.client.post(
            f"/api/admin/products/editable-product/images/{other_image.id}/primary/",
            {}, content_type="application/json", HTTP_X_CSRFTOKEN=csrf,
        ).status_code, 404)
        self.assertEqual(self.client.delete(
            f"/api/admin/products/editable-product/images/{other_image.id}/", HTTP_X_CSRFTOKEN=csrf,
        ).status_code, 404)

    def test_history_and_cart_references_survive_safe_edits(self):
        self.login_owner()
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=1)
        order = Order.objects.create(email="buyer@example.com", full_name="Buyer", phone="1", address_line1="A", city="C", state="S", pincode="1", shipping_method="standard", subtotal=100, total=100, payment_status="paid")
        item = OrderItem.objects.create(order=order, product=self.product, variant=self.variant, product_name="Editable Product", product_sku=self.product.sku, variant_name="Standard", image_url="old.jpg", unit_price=100, quantity=1, line_total=100)
        version = self.client.get("/api/admin/products/editable-product/edit/").json()["updated_at"]
        response = self.patch("/api/admin/products/editable-product/", {"name": "New Name", "price": "150.00", "compare_at_price": "150.00", "description": "Updated", "updated_at": version})
        self.assertEqual(response.status_code, 200, response.content)
        item.refresh_from_db()
        self.assertEqual((item.product_name, item.product_sku, item.variant_name, item.unit_price, item.line_total, item.image_url), ("Editable Product", "EDIT-001", "Standard", Decimal("100.00"), Decimal("100.00"), "old.jpg"))
        self.assertTrue(CartItem.objects.filter(pk=CartItem.objects.first().pk).exists())

    def test_pending_payment_payment_refund_and_order_snapshots_are_immutable(self):
        order = Order.objects.create(email="pending@example.com", full_name="Pending Buyer", phone="1", address_line1="A", city="C", state="S", pincode="1", shipping_method="standard", subtotal=100, total=100, status="pending_payment", payment_status="pending")
        item = OrderItem.objects.create(order=order, product=self.product, variant=self.variant, product_name=self.product.name, product_sku=self.product.sku, variant_name=self.variant.name, image_url="snapshot.jpg", unit_price=100, quantity=1, line_total=100)
        payment = Payment.objects.create(order=order, gateway_order_id="pg-editor-payment", amount=Decimal("100.00"))
        refund = Refund.objects.create(order=order, amount=Decimal("25.00"), status="processing")
        self.login_owner()
        version = self.client.get("/api/admin/products/editable-product/edit/").json()["updated_at"]
        response = self.patch("/api/admin/products/editable-product/", {"price": "175.00", "compare_at_price": "180.00", "updated_at": version})
        self.assertEqual(response.status_code, 200, response.content)
        order.refresh_from_db(); item.refresh_from_db(); payment.refresh_from_db(); refund.refresh_from_db()
        self.assertEqual(
            (order.subtotal, order.total, item.unit_price, item.line_total, item.image_url, payment.amount, refund.amount),
            (Decimal("100.00"), Decimal("100.00"), Decimal("100.00"), Decimal("100.00"), "snapshot.jpg", Decimal("100.00"), Decimal("25.00")),
        )
