import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from admin_api.views import (
    AdminProductImageDetailAPIView,
    AdminProductImageOrderAPIView,
    AdminProductImagePrimaryAPIView,
    AdminProductDetailAPIView,
    AdminProductInventoryAdjustmentAPIView,
    AdminProductVariantCreateAPIView,
    AdminProductVariantDetailAPIView,
)
from products.models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant


@override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"],
    SVAASA_DEMO_MODE=False,
    SVAASA_ADMIN_OWNER_USERNAME="admin",
)
class PostgreSQLProductEditingConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if connection.vendor != "postgresql":
            raise unittest.SkipTest("These tests require disposable PostgreSQL; SQLite cannot provide row-level lock evidence.")

    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username="admin",
            password="test-password-123",
            is_staff=True,
            is_superuser=True,
        )
        fixture_id = uuid4().hex[:8]
        category = Category.objects.create(name="PG Editor", slug=f"pg-editor-{fixture_id}")
        self.product = Product.objects.create(
            sku=f"PG-ED-{fixture_id}", name="PG Editor Product",
            slug=f"pg-editor-{fixture_id}", category=category,
            description="Disposable concurrency fixture.", price=Decimal("100.00"), is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product, name="Standard", sku=f"PG-STD-{fixture_id}",
            stock_quantity=10, is_active=True,
        )
        self.images = [
            ProductImage.objects.create(product=self.product, url=f"https://example.invalid/{index}.jpg", sort_order=index, is_primary=index == 0)
            for index in range(3)
        ]

    def run_workers(self, functions):
        barrier = threading.Barrier(len(functions))

        def worker(function):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return function()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=len(functions)) as executor:
            return [future.result(timeout=30) for future in [executor.submit(worker, function) for function in functions]]

    def request(self, method, path, data=None):
        factory = APIRequestFactory()
        request = getattr(factory, method.lower())(path, data or {}, format="json")
        force_authenticate(request, user=self.owner)
        return request

    def test_concurrent_metadata_updates_have_one_stale_winner(self):
        version = self.product.updated_at.isoformat()

        def update(name):
            response = AdminProductDetailAPIView.as_view()(self.request("PATCH", f"/api/admin/products/{self.product.slug}/", {"name": name, "updated_at": version}), slug=self.product.slug)
            return response.status_code

        statuses = self.run_workers([lambda: update("Concurrent A"), lambda: update("Concurrent B")])
        self.assertEqual(sorted(statuses), [200, 409])
        self.product.refresh_from_db()
        self.assertIn(self.product.name, {"Concurrent A", "Concurrent B"})

    def test_concurrent_inventory_adjustments_lock_stock_and_audits(self):
        def adjust():
            response = AdminProductInventoryAdjustmentAPIView.as_view()(self.request("POST", "/inventory", {"variant_id": self.variant.id, "quantity_change": 3, "reason": "restock"}), slug=self.product.slug)
            return response.status_code

        statuses = self.run_workers([adjust, adjust])
        self.assertEqual(statuses, [201, 201])
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 16)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 2)
        audits = list(InventoryAdjustment.objects.filter(variant=self.variant).order_by("id"))
        self.assertEqual([(item.quantity_before, item.quantity_after) for item in audits], [(10, 13), (13, 16)])

    def test_concurrent_variant_create_has_one_unique_sku(self):
        def create():
            response = AdminProductVariantCreateAPIView.as_view()(self.request("POST", "/variants", {"name": "Limited", "sku": "PG-RACE-SKU", "is_active": True}), slug=self.product.slug)
            return response.status_code

        statuses = self.run_workers([create, create])
        self.assertEqual(statuses.count(201), 1)
        self.assertIn(statuses.count(400) + statuses.count(409), [1])
        self.assertEqual(ProductVariant.objects.filter(sku="PG-RACE-SKU").count(), 1)

    def test_concurrent_variant_updates_are_serialized(self):
        def update(name):
            response = AdminProductVariantDetailAPIView.as_view()(self.request("PATCH", "/variant", {"name": name}), slug=self.product.slug, variant_id=self.variant.id)
            return response.status_code

        statuses = self.run_workers([lambda: update("Updated A"), lambda: update("Updated B")])
        self.assertEqual(statuses, [200, 200])
        self.variant.refresh_from_db()
        self.assertIn(self.variant.name, {"Updated A", "Updated B"})

    def test_concurrent_primary_selection_leaves_one_primary(self):
        def promote(image_id):
            response = AdminProductImagePrimaryAPIView.as_view()(self.request("POST", "/primary", {}), slug=self.product.slug, image_id=image_id)
            return response.status_code

        statuses = self.run_workers([lambda: promote(self.images[1].id), lambda: promote(self.images[2].id)])
        self.assertEqual(statuses, [200, 200])
        self.assertEqual(ProductImage.objects.filter(product=self.product, is_primary=True).count(), 1)

    def test_concurrent_delete_primary_and_promote_preserve_primary_invariant(self):
        def delete_primary():
            response = AdminProductImageDetailAPIView.as_view()(self.request("DELETE", "/images", {}), slug=self.product.slug, image_id=self.images[0].id)
            return response.status_code

        def promote():
            response = AdminProductImagePrimaryAPIView.as_view()(self.request("POST", "/primary", {}), slug=self.product.slug, image_id=self.images[2].id)
            return response.status_code

        statuses = self.run_workers([delete_primary, promote])
        self.assertIn(204, statuses)
        self.assertTrue(all(status in {200, 204, 404} for status in statuses))
        self.assertLessEqual(ProductImage.objects.filter(product=self.product, is_primary=True).count(), 1)

    def test_concurrent_ordering_remains_a_permutation(self):
        ids = [image.id for image in self.images]

        def reorder(order):
            response = AdminProductImageOrderAPIView.as_view()(self.request("PATCH", "/images/order", {"image_ids": order}), slug=self.product.slug)
            return response.status_code

        statuses = self.run_workers([lambda: reorder(ids), lambda: reorder(list(reversed(ids)))])
        self.assertEqual(statuses, [200, 200])
        orders = list(ProductImage.objects.filter(product=self.product).values_list("sort_order", flat=True))
        self.assertEqual(sorted(orders), [0, 1, 2])
