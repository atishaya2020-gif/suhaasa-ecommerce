import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import mock
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from orders.views import CreateOrderAPIView
from products.models import Category, Product, ProductVariant

from .models import CartItem, GuestSession
from .views import CartItemsAPIView, merge_guest_into_user


@override_settings(ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"], SVAASA_DEMO_MODE=False)
class PostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if connection.vendor != "postgresql":
            raise unittest.SkipTest("These tests require disposable PostgreSQL; SQLite cannot provide row-level locks.")

    def setUp(self):
        category = Category.objects.create(name="Postgres Concurrency", slug="postgres-concurrency")
        product = Product.objects.create(
            sku="PG-CON-001",
            name="Postgres Concurrency Product",
            slug="postgres-concurrency-product",
            category=category,
            description="Disposable PostgreSQL concurrency fixture.",
            price=Decimal("10.00"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=product,
            name="Standard",
            sku="PG-CON-001-STD",
            stock_quantity=5,
            is_active=True,
        )
        self.user = get_user_model().objects.create_user(
            username=f"pg-concurrency-{self._testMethodName}@example.com",
            email=f"pg-concurrency-{self._testMethodName}@example.com",
            password="test-password-123",
        )

    def run_workers(self, functions, iterations=10):
        outcomes = []
        for iteration in range(iterations):
            barrier = threading.Barrier(len(functions))

            def worker(function):
                close_old_connections()
                try:
                    barrier.wait(timeout=10)
                    return function(iteration)
                finally:
                    close_old_connections()

            with ThreadPoolExecutor(max_workers=len(functions)) as executor:
                futures = [executor.submit(worker, function) for function in functions]
                outcomes.append([future.result(timeout=30) for future in futures])
        return outcomes

    def merge_function(self, token):
        return lambda iteration: merge_guest_into_user(self.user, str(token), return_details=True)[1]

    def test_same_guest_token_concurrent_merge_is_idempotent(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=2)

        outcomes = self.run_workers([self.merge_function(guest.token)] * 2)

        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)
        statuses = [details["merge_status"] for pair in outcomes for details in pair]
        self.assertIn("linked", statuses)
        self.assertEqual(statuses.count("linked"), 1)
        self.assertEqual(statuses.count("guest_session_already_authenticated"), 19)

    def test_two_guest_carts_merge_into_same_user_without_lost_items(self):
        guest_a = GuestSession.objects.create()
        guest_b = GuestSession.objects.create()
        CartItem.objects.create(session=guest_a, variant=self.variant, quantity=2)
        CartItem.objects.create(session=guest_b, variant=self.variant, quantity=2)
        second_variant = ProductVariant.objects.create(
            product=self.variant.product,
            name="Second",
            sku="PG-CON-001-SECOND",
            stock_quantity=5,
            is_active=True,
        )
        CartItem.objects.create(session=guest_b, variant=second_variant, quantity=1)

        outcomes = self.run_workers([self.merge_function(guest_a.token), self.merge_function(guest_b.token)])

        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 4)
        self.assertEqual(CartItem.objects.get(session=session, variant=second_variant).quantity, 1)
        self.assertEqual(CartItem.objects.filter(session=session).count(), 2)
        statuses = [details["merge_status"] for pair in outcomes for details in pair]
        self.assertTrue(all(status in {"linked", "merged", "merged_with_skips", "guest_session_already_authenticated", "guest_session_not_found"} for status in statuses))

    def test_merge_and_authenticated_add_preserve_stock_cap(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=3)
        user_session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=user_session, variant=self.variant, quantity=1)

        def add_item(iteration):
            request = APIRequestFactory().post(
                "/api/commerce/cart/items/",
                {"variant_id": self.variant.id, "quantity": 3},
                format="json",
            )
            force_authenticate(request, user=self.user)
            response = CartItemsAPIView.as_view()(request)
            return response.status_code

        outcomes = self.run_workers([self.merge_function(guest.token), add_item])

        session = GuestSession.objects.get(user=self.user)
        quantity = CartItem.objects.get(session=session, variant=self.variant).quantity
        self.assertLessEqual(quantity, self.variant.stock_quantity)
        self.assertGreaterEqual(quantity, 1)
        self.assertTrue(any(status in {200, 409} for pair in outcomes for status in pair if isinstance(status, int)))

    def test_merge_and_checkout_do_not_oversell_or_deadlock(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=2)
        user_session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=user_session, variant=self.variant, quantity=1)
        payload = {
            "email": self.user.email,
            "name": "Concurrency Buyer",
            "phone": "9876543210",
            "address": "1 Test Street",
            "city": "Test City",
            "state": "Test State",
            "pincode": "560001",
            "shipping_method": "standard",
        }

        def checkout(iteration):
            request = APIRequestFactory().post("/api/orders/create/", payload, format="json")
            force_authenticate(request, user=self.user)
            request.META["HTTP_IDEMPOTENCY_KEY"] = f"pg-concurrency-{uuid4()}-{iteration}"
            response = CreateOrderAPIView.as_view()(request)
            return response.status_code

        outcomes = self.run_workers([self.merge_function(guest.token), checkout])

        self.variant.refresh_from_db()
        self.assertGreaterEqual(self.variant.stock_quantity, 0)
        statuses = [status for pair in outcomes for status in pair if isinstance(status, int)]
        self.assertIn(201, statuses)
        self.assertTrue(all(status in {201, 409} for status in statuses))

    def test_concurrent_first_session_creation_returns_one_session(self):
        outcomes = self.run_workers([lambda iteration: merge_guest_into_user(self.user, None).pk] * 2)

        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)
        self.assertEqual(outcomes[0][0], outcomes[0][1])

    def test_stock_limited_guest_merges_are_capped_and_reported(self):
        guest_a = GuestSession.objects.create()
        guest_b = GuestSession.objects.create()
        CartItem.objects.create(session=guest_a, variant=self.variant, quantity=4)
        CartItem.objects.create(session=guest_b, variant=self.variant, quantity=4)

        outcomes = self.run_workers([self.merge_function(guest_a.token), self.merge_function(guest_b.token)])

        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 5)
        self.assertEqual(CartItem.objects.filter(session=session, variant=self.variant).count(), 1)
        skipped = [details["skipped"] for pair in outcomes for details in pair]
        self.assertTrue(any(skipped))

    def test_retry_predicate_handles_wrapped_postgres_sqlstates(self):
        from django.db import OperationalError
        from .views import _is_retryable_database_error

        class DriverError(Exception):
            sqlstate = "40P01"

        wrapped = OperationalError("deadlock")
        wrapped.__cause__ = DriverError()
        self.assertTrue(_is_retryable_database_error(wrapped))
        self.assertFalse(_is_retryable_database_error(OperationalError("ordinary failure")))

    def test_failed_merge_rolls_back_and_retry_is_idempotent(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=2)
        original_save = GuestSession.save
        calls = {"count": 0}

        def fail_once(session, *args, **kwargs):
            if session.pk == guest.pk and session.user_id == self.user.pk:
                calls["count"] += 1
                if calls["count"] == 1:
                    raise RuntimeError("deliberate merge failure")
            return original_save(session, *args, **kwargs)

        with mock.patch.object(GuestSession, "save", autospec=True, side_effect=fail_once):
            with self.assertRaises(RuntimeError):
                merge_guest_into_user(self.user, str(guest.token))

        self.assertFalse(GuestSession.objects.filter(user=self.user).exists())
        self.assertTrue(GuestSession.objects.filter(pk=guest.pk, user__isnull=True).exists())
        session = merge_guest_into_user(self.user, str(guest.token))
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)
