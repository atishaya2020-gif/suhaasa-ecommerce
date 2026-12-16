import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from rest_framework.test import APITestCase

from products.models import Category, Product, ProductVariant

from .models import CartItem, GuestSession
from .views import merge_guest_into_user


@override_settings(ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"])
class CommerceAPITestCase(APITestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Commerce Test", slug="commerce-test")
        self.product = Product.objects.create(
            sku="COM-001",
            name="Commerce Test Product",
            slug="commerce-test-product",
            category=self.category,
            description="Product used by commerce API tests.",
            price=Decimal("125.50"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name="Standard",
            sku="COM-001-STD",
            stock_quantity=5,
            is_active=True,
        )
        self.second_variant = ProductVariant.objects.create(
            product=self.product,
            name="Large",
            sku="COM-001-LRG",
            stock_quantity=3,
            is_active=True,
        )
        self.inactive_variant = ProductVariant.objects.create(
            product=self.product,
            name="Inactive",
            sku="COM-001-INACTIVE",
            stock_quantity=5,
            is_active=False,
        )
        inactive_product = Product.objects.create(
            sku="COM-002",
            name="Inactive Commerce Product",
            slug="inactive-commerce-product",
            category=self.category,
            description="Inactive product used by commerce API tests.",
            price=Decimal("75.00"),
            is_active=False,
        )
        self.inactive_product_variant = ProductVariant.objects.create(
            product=inactive_product,
            name="Standard",
            sku="COM-002-STD",
            stock_quantity=5,
            is_active=True,
        )

        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="commerce-user@example.com",
            email="commerce-user@example.com",
            password="test-password-123",
        )
        self.other_user = user_model.objects.create_user(
            username="other-commerce-user",
            email="other-commerce-user@example.com",
            password="test-password-123",
        )

    def guest_headers(self, token=None):
        self.client.credentials(HTTP_X_SUHAASA_GUEST_TOKEN=str(token or uuid.uuid4()))
        return {}

    def state(self, token=None):
        return self.client.get("/api/commerce/state/", **self.guest_headers(token))

    def session_token(self, token=None):
        return self.state(token).data["token"]

    def add(self, variant_id, quantity=1, token=None):
        token = self.session_token(token)
        return self.client.post(
            "/api/commerce/cart/items/",
            {"variant_id": variant_id, "quantity": quantity},
            format="json",
            **self.guest_headers(token),
        )

    def test_anonymous_state_creates_and_reuses_guest_session(self):
        token = uuid.uuid4()
        first = self.state(token)
        token = uuid.UUID(first.data["token"])

        first = self.state(token)
        second = self.state(token)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["token"], second.data["token"])
        self.assertEqual(GuestSession.objects.count(), 1)
        self.assertEqual(first.data["cart"], [])
        self.assertEqual(first.data["cart_count"], 0)

    def test_separate_guest_tokens_have_isolated_carts(self):
        token_a = uuid.uuid4()
        token_b = uuid.uuid4()

        added = self.add(self.variant.id, token=token_a)
        other_state = self.state(token_b)

        self.assertEqual(added.status_code, 200)
        self.assertEqual(other_state.status_code, 200)
        self.assertEqual(len(added.data["cart"]), 1)
        self.assertEqual(other_state.data["cart"], [])

    def test_add_active_variant_returns_frontend_cart_contract(self):
        response = self.add(self.variant.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data),
            {"token", "cart", "cart_count", "subtotal", "wishlist", "wishlist_product_ids"},
        )
        self.assertEqual(response.data["cart_count"], 1)
        self.assertEqual(response.data["subtotal"], Decimal("125.50"))
        item = response.data["cart"][0]
        self.assertEqual(
            set(item),
            {
                "id", "product", "variant_id", "variant_name", "quantity",
                "unit_price", "line_total", "stock_quantity",
            },
        )
        self.assertEqual(item["variant_id"], self.variant.id)
        self.assertEqual(item["variant_name"], "Standard")
        self.assertEqual(item["quantity"], 1)
        self.assertEqual(item["unit_price"], "125.50")
        self.assertEqual(item["line_total"], Decimal("125.50"))
        self.assertEqual(item["stock_quantity"], 5)
        self.assertEqual(item["product"]["id"], self.product.id)
        self.assertEqual(item["product"]["price"], "125.50")

    def test_adding_same_variant_accumulates_quantity(self):
        token = self.session_token()

        first = self.add(self.variant.id, quantity=1, token=token)
        second = self.add(self.variant.id, quantity=2, token=token)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(CartItem.objects.filter(variant=self.variant).count(), 1)
        self.assertEqual(second.data["cart"][0]["quantity"], 3)
        self.assertEqual(second.data["cart_count"], 3)

    def test_different_variants_create_separate_cart_rows(self):
        token = self.session_token()

        self.assertEqual(self.add(self.variant.id, token=token).status_code, 200)
        response = self.add(self.second_variant.id, token=token)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(CartItem.objects.filter(session__token=token).count(), 2)
        self.assertEqual(response.data["cart_count"], 2)
        self.assertEqual(
            {item["variant_id"] for item in response.data["cart"]},
            {self.variant.id, self.second_variant.id},
        )

    def test_add_rejects_missing_invalid_inactive_and_malformed_values(self):
        cases = [
            ({}, 400),
            ({"variant_id": "not-an-id", "quantity": 1}, 400),
            ({"variant_id": 999999, "quantity": 1}, 404),
            ({"variant_id": self.inactive_variant.id, "quantity": 1}, 404),
            ({"variant_id": self.inactive_product_variant.id, "quantity": 1}, 404),
            ({"variant_id": self.variant.id, "quantity": 0}, 400),
            ({"variant_id": self.variant.id, "quantity": -1}, 400),
            ({"variant_id": self.variant.id, "quantity": "not-an-integer"}, 400),
        ]
        for payload, expected_status in cases:
            with self.subTest(payload=payload):
                response = self.client.post(
                    "/api/commerce/cart/items/",
                    payload,
                    format="json",
                    **self.guest_headers(),
                )
                self.assertEqual(response.status_code, expected_status)

    def test_add_enforces_stock_and_allows_exact_stock_boundary(self):
        token = self.session_token()

        exact = self.add(self.variant.id, quantity=5, token=token)
        too_many = self.add(self.variant.id, quantity=1, token=token)

        self.assertEqual(exact.status_code, 200)
        self.assertEqual(exact.data["cart"][0]["quantity"], 5)
        self.assertEqual(too_many.status_code, 409)
        self.assertEqual(CartItem.objects.get(session__token=token).quantity, 5)

    def test_cart_patch_updates_and_rejects_invalid_or_excessive_quantity(self):
        token = self.session_token()
        self.add(self.variant.id, quantity=2, token=token)
        item = CartItem.objects.get(session__token=token)

        updated = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 4},
            format="json",
            **self.guest_headers(token),
        )
        invalid = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": "invalid"},
            format="json",
            **self.guest_headers(token),
        )
        excessive = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 6},
            format="json",
            **self.guest_headers(token),
        )

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["cart"][0]["quantity"], 4)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(excessive.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

    def test_cart_item_can_be_removed(self):
        token = self.session_token()
        self.add(self.variant.id, token=token)
        item = CartItem.objects.get(session__token=token)

        response = self.client.delete(
            f"/api/commerce/cart/items/{item.id}/",
            **self.guest_headers(token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(CartItem.objects.filter(pk=item.id).exists())
        self.assertEqual(response.data["cart"], [])
        self.assertEqual(response.data["cart_count"], 0)

    def test_guest_cannot_modify_another_guest_cart(self):
        owner_token = self.session_token()
        other_token = self.session_token()
        self.add(self.variant.id, token=owner_token)
        item = CartItem.objects.get(session__token=owner_token)

        patch = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 4},
            format="json",
            **self.guest_headers(other_token),
        )
        delete = self.client.delete(
            f"/api/commerce/cart/items/{item.id}/",
            **self.guest_headers(other_token),
        )

        self.assertEqual(patch.status_code, 404)
        self.assertEqual(delete.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 1)
        self.assertEqual(delete.data["cart"], [])

    def test_authenticated_user_cannot_modify_another_users_cart(self):
        self.client.force_authenticate(user=self.user)
        self.assertEqual(self.add(self.variant.id).status_code, 200)
        item = CartItem.objects.get(session__user=self.user)

        self.client.force_authenticate(user=self.other_user)
        patch = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 4},
            format="json",
        )
        delete = self.client.delete(f"/api/commerce/cart/items/{item.id}/")

        self.assertEqual(patch.status_code, 404)
        self.assertEqual(delete.status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 1)

    def test_guest_cart_transfers_to_user_and_guest_session_becomes_user_session(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=2)

        merged = merge_guest_into_user(self.user, str(guest.token))

        self.assertEqual(merged.user_id, self.user.id)
        self.assertTrue(GuestSession.objects.filter(pk=guest.pk, user=self.user).exists())
        self.assertEqual(CartItem.objects.get(session=merged).quantity, 2)

    def test_existing_user_cart_is_preserved_and_matching_variants_are_capped_at_stock(self):
        user_session = GuestSession.objects.create(user=self.user)
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=user_session, variant=self.variant, quantity=3)
        CartItem.objects.create(session=user_session, variant=self.second_variant, quantity=1)
        CartItem.objects.create(session=guest, variant=self.variant, quantity=4)

        merged = merge_guest_into_user(self.user, str(guest.token))

        self.assertEqual(merged.pk, user_session.pk)
        self.assertFalse(GuestSession.objects.filter(pk=guest.pk).exists())
        self.assertEqual(CartItem.objects.get(session=user_session, variant=self.variant).quantity, 5)
        self.assertEqual(CartItem.objects.get(session=user_session, variant=self.second_variant).quantity, 1)

    def test_over_stock_unmatched_guest_item_is_capped_during_merge(self):
        user_session = GuestSession.objects.create(user=self.user)
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.second_variant, quantity=4)

        merge_guest_into_user(self.user, str(guest.token))

        self.assertFalse(GuestSession.objects.filter(pk=guest.pk).exists())
        self.assertEqual(CartItem.objects.get(session=user_session, variant=self.second_variant).quantity, 3)

    def test_inactive_guest_variant_is_skipped_and_reported(self):
        user_session = GuestSession.objects.create(user=self.user)
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.inactive_variant, quantity=1)

        session, details = merge_guest_into_user(self.user, str(guest.token), return_details=True)

        self.assertEqual(session.pk, user_session.pk)
        self.assertFalse(CartItem.objects.filter(session=user_session, variant=self.inactive_variant).exists())
        self.assertFalse(GuestSession.objects.filter(pk=guest.pk).exists())
        self.assertEqual(details["skipped"][0]["variant_id"], self.inactive_variant.id)

    def test_cart_quantity_can_be_decreased(self):
        token = self.session_token()
        self.add(self.variant.id, quantity=4, token=token)
        item = CartItem.objects.get(session__token=token)

        response = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 2},
            format="json",
            **self.guest_headers(token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["cart"][0]["quantity"], 2)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

    def test_quantity_below_one_removes_the_item(self):
        token = self.session_token()
        self.add(self.variant.id, token=token)
        item = CartItem.objects.get(session__token=token)

        response = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 0},
            format="json",
            **self.guest_headers(token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(CartItem.objects.filter(pk=item.id).exists())
        self.assertEqual(response.data["cart"], [])

    def test_unknown_guest_token_does_not_create_session_during_patch(self):
        token = uuid.uuid4()
        item = CartItem.objects.create(
            session=GuestSession.objects.create(),
            variant=self.variant,
        )
        before = GuestSession.objects.count()

        response = self.client.patch(
            f"/api/commerce/cart/items/{item.id}/",
            {"quantity": 2},
            format="json",
            **self.guest_headers(token),
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(GuestSession.objects.count(), before)

    def test_unknown_guest_token_does_not_create_session_during_delete(self):
        token = uuid.uuid4()
        item = CartItem.objects.create(
            session=GuestSession.objects.create(),
            variant=self.variant,
        )
        before = GuestSession.objects.count()

        response = self.client.delete(
            f"/api/commerce/cart/items/{item.id}/",
            **self.guest_headers(token),
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(GuestSession.objects.count(), before)
        self.assertTrue(CartItem.objects.filter(pk=item.id).exists())

    def test_authenticated_session_is_reused(self):
        self.client.force_authenticate(user=self.user)
        first = self.client.get("/api/commerce/state/")
        second = self.client.get("/api/commerce/state/")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["token"], second.data["token"])
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)

    def test_cart_persists_across_separate_requests(self):
        token = self.session_token()
        added = self.add(self.variant.id, quantity=2, token=token)
        self.assertEqual(added.status_code, 200)

        response = self.client.get("/api/commerce/state/", **self.guest_headers(token))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["cart_count"], 2)
        self.assertEqual(response.data["cart"][0]["quantity"], 2)

    def test_guest_cart_with_two_variants_merges_through_login_endpoint(self):
        guest_token = self.session_token()
        self.add(self.variant.id, quantity=2, token=guest_token)
        self.add(self.second_variant.id, quantity=1, token=guest_token)

        response = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers(guest_token),
        )

        self.assertEqual(response.status_code, 200)
        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.second_variant).quantity, 1)
        self.assertEqual(response.data["commerce"]["cart_count"], 3)
        self.assertEqual(response.data["commerce"]["merge_status"], "linked")

    def test_repeated_login_merge_does_not_duplicate_guest_quantities(self):
        guest_token = self.session_token()
        self.add(self.variant.id, quantity=2, token=guest_token)

        first = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers(guest_token),
        )
        second = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers(guest_token),
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)

    def test_merge_reports_missing_malformed_and_already_authenticated_tokens(self):
        missing = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
        )
        malformed = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers("not-a-uuid"),
        )
        unknown = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers(uuid.uuid4()),
        )
        authenticated_session = GuestSession.objects.create(user=self.other_user)
        self.client.force_authenticate(user=None)
        already_authenticated = merge_guest_into_user(self.other_user, str(authenticated_session.token), return_details=True)

        self.assertEqual(missing.data["commerce"]["merge_status"], "no_guest_token")
        self.assertEqual(malformed.data["commerce"]["merge_status"], "invalid_guest_token")
        self.assertEqual(unknown.data["commerce"]["merge_status"], "guest_session_not_found")
        self.assertEqual(already_authenticated[1]["merge_status"], "guest_session_already_authenticated")

    def test_guest_cart_merges_through_registration_endpoint(self):
        guest_token = self.session_token()
        self.add(self.variant.id, quantity=2, token=guest_token)

        response = self.client.post(
            "/api/auth/register/",
            {
                "email": "merged-commerce@example.com",
                "password": "test-password-123",
                "first_name": "Merged",
            },
            format="json",
            **self.guest_headers(guest_token),
        )

        self.assertEqual(response.status_code, 201)
        user = get_user_model().objects.get(email="merged-commerce@example.com")
        session = GuestSession.objects.get(user=user)
        self.assertEqual(response.data["commerce"]["token"], str(session.token))
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertEqual(response.data["commerce"]["cart_count"], 2)
        self.assertEqual(response.data["commerce"]["subtotal"], Decimal("251.00"))

    def test_failed_registration_preserves_guest_cart(self):
        guest_token = self.session_token()
        self.add(self.variant.id, quantity=2, token=guest_token)

        response = self.client.post(
            "/api/auth/register/",
            {"email": "not-a-valid-email", "password": "test-password-123"},
            format="json",
            **self.guest_headers(guest_token),
        )

        self.assertEqual(response.status_code, 400)
        session = GuestSession.objects.get(token=guest_token)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertIsNone(session.user_id)

    def test_login_merge_combines_same_variant_and_caps_at_stock(self):
        user_session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=user_session, variant=self.variant, quantity=4)
        guest_token = self.session_token()
        self.add(self.variant.id, quantity=4, token=guest_token)

        response = self.client.post(
            "/api/auth/login/",
            {"email": self.user.email, "password": "test-password-123"},
            format="json",
            **self.guest_headers(guest_token),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(CartItem.objects.get(session=user_session, variant=self.variant).quantity, 5)
        self.assertEqual(len(response.data["commerce"]["merge_skipped"]), 1)
        self.assertEqual(response.data["commerce"]["merge_skipped"][0]["quantity"], 3)

    def test_authenticated_state_uses_user_session_even_with_guest_token(self):
        user_session = GuestSession.objects.create(user=self.user)
        user_item = CartItem.objects.create(session=user_session, variant=self.variant, quantity=1)
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.second_variant, quantity=1)

        self.client.force_authenticate(user=self.user)
        response = self.client.get("/api/commerce/state/", **self.guest_headers(guest.token))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["token"], str(user_session.token))
        self.assertEqual([item["id"] for item in response.data["cart"]], [user_item.id])


@override_settings(ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"])
class CommerceConcurrencySQLiteTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        category = Category.objects.create(name="Concurrency Test", slug="concurrency-test")
        product = Product.objects.create(
            sku="CON-001",
            name="Concurrency Test Product",
            slug="concurrency-test-product",
            category=category,
            description="Product used by concurrency tests.",
            price=Decimal("10.00"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=product,
            name="Standard",
            sku="CON-001-STD",
            stock_quantity=5,
            is_active=True,
        )
        self.user = get_user_model().objects.create_user(
            username="concurrency-user@example.com",
            email="concurrency-user@example.com",
            password="test-password-123",
        )

    def test_repeated_merge_is_idempotent_after_guest_is_linked(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=4)

        first_session, first_details = merge_guest_into_user(self.user, str(guest.token), return_details=True)
        second_session, second_details = merge_guest_into_user(self.user, str(guest.token), return_details=True)

        self.assertEqual(first_session.pk, second_session.pk)
        self.assertEqual(CartItem.objects.get(session=first_session, variant=self.variant).quantity, 4)
        self.assertEqual(first_details["merge_status"], "linked")
        self.assertEqual(second_details["merge_status"], "guest_session_already_authenticated")

    def test_first_time_merge_caps_guest_cart_against_locked_current_stock(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=9)

        session, details = merge_guest_into_user(self.user, str(guest.token), return_details=True)

        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 5)
        self.assertEqual(details["merge_status"], "linked_with_skips")
        self.assertEqual(details["skipped"][0]["quantity"], 4)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 5)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_threads_do_not_duplicate_already_linked_guest_cart(self):
        guest = GuestSession.objects.create()
        CartItem.objects.create(session=guest, variant=self.variant, quantity=2)
        token = str(guest.token)

        def merge_once():
            close_old_connections()
            try:
                return merge_guest_into_user(self.user, token, return_details=True)[1]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: merge_once(), range(2)))

        session = GuestSession.objects.get(user=self.user)
        self.assertEqual(CartItem.objects.get(session=session, variant=self.variant).quantity, 2)
        self.assertEqual(GuestSession.objects.filter(user=self.user).count(), 1)
        self.assertEqual(sorted(detail["merge_status"] for detail in results), ["guest_session_already_authenticated", "linked"])
