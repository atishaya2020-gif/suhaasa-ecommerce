from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.test import override_settings

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.contrib.messages import get_messages
from django.forms.models import model_to_dict
from django.test import Client, TestCase
from django.utils import timezone
from django.urls import reverse
from rest_framework.test import APIClient

from commerce.models import CartItem, GuestSession
from notifications.models import Notification
from products.models import Category, InventoryAdjustment, Product, ProductVariant

from orders.admin import OrderAdminForm
from orders.models import Order, OrderStatusHistory, OrderItem
from payments.models import Payment
from orders.services import expire_pending_payment_orders, transition_order_status


User = get_user_model()


class OrderAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_order_creation_requires_login(self):
        response = self.client.post(
            "/api/orders/create/",
            {
                "name": "Guest Customer", "email": "guest@example.com", "phone": "9999999999",
                "address": "Test address", "city": "Chandigarh", "state": "Punjab", "pincode": "160001",
                "shipping_method": "standard",
            },
            format="json",
        )
        self.assertIn(response.status_code, (401, 403))

    def test_order_history_requires_login(self):
        response = self.client.get("/api/orders/")
        self.assertIn(response.status_code, (401, 403))


@override_settings(SVAASA_DEMO_MODE=True)
class DemoCheckoutTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="demo-buyer", password="test-password")
        category = Category.objects.create(name="Demo Category", slug="demo-category")
        product = Product.objects.create(
            sku="DEMO-PRODUCT", name="Demo Product", slug="demo-product", category=category,
            description="Illustrative demo product", price=Decimal("500.00"), is_active=True,
        )
        variant = ProductVariant.objects.create(product=product, name="Standard", sku="DEMO-V1", stock_quantity=2, is_active=True)
        session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=session, variant=variant, quantity=1)
        self.variant = variant
        self.client.force_authenticate(self.user)
        self.payload = {
            "name": "Demo Buyer", "email": "demo@example.com", "phone": "9999999999",
            "address": "Demo address", "city": "Chandigarh", "state": "Punjab",
            "pincode": "160001", "shipping_method": "standard",
        }

    def test_demo_order_has_no_payment_and_is_idempotent(self):
        first = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-checkout-1")
        self.assertEqual(first.status_code, 201)
        order = Order.objects.get(order_number=first.data["order_number"])
        self.assertTrue(order.is_demo_order)
        self.assertEqual(order.status, "placed")
        self.assertEqual(order.payment_status, "pending")
        self.assertEqual(Payment.objects.filter(order=order).count(), 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertFalse(order.stock_reserved)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 0)
        second = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-checkout-1")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["order_number"], first.data["order_number"])
        self.assertEqual(Order.objects.count(), 1)

        third = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-checkout-2")
        self.assertEqual(third.status_code, 201)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 0)

    def test_demo_cancellation_does_not_restore_or_audit_stock(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-cancel")
        order = Order.objects.get(order_number=response.data["order_number"])
        order.status = "placed"
        order.save(update_fields=["status"])

        transition_order_status(order, "cancelled", changed_by=self.user)

        self.variant.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertFalse(order.stock_reserved)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 0)

    def test_demo_expiry_path_does_not_change_stock(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-expiry")
        order = Order.objects.get(order_number=response.data["order_number"])
        order.status = "pending_payment"
        order.created_at = order.created_at - timedelta(hours=3)
        order.save(update_fields=["status", "created_at"])

        result = expire_pending_payment_orders(now=timezone.now())

        self.variant.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(result["processed"], 0)
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertEqual(order.status, "pending_payment")
        self.assertFalse(order.stock_reserved)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 0)

    def test_demo_order_rejects_payment_verification_without_side_effects(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="demo-payment")
        order = Order.objects.get(order_number=response.data["order_number"])

        payment_response = self.client.post(
            "/api/payments/verify/",
            {
                "order_number": order.order_number,
                "razorpay_order_id": "demo-gateway-order",
                "razorpay_payment_id": "demo-gateway-payment",
                "razorpay_signature": "demo-signature",
            },
            format="json",
        )

        self.assertEqual(payment_response.status_code, 409)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertEqual(Payment.objects.filter(order=order).count(), 0)
        self.assertEqual(InventoryAdjustment.objects.filter(variant=self.variant).count(), 0)


class InventoryReservationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.defaults["HTTP_IDEMPOTENCY_KEY"] = "checkout-test-default"
        self.user = User.objects.create_user(username="buyer", password="test-password")
        self.owner = User.objects.create_user(
            username="owner",
            password="test-password",
            is_staff=True,
            is_superuser=True,
        )
        self.category = Category.objects.create(name="Test", slug="test")
        self.product = Product.objects.create(
            sku="TEST-PRODUCT",
            name="Test Product",
            slug="test-product",
            category=self.category,
            description="Test",
            price=Decimal("500.00"),
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name="Standard",
            sku="TEST-V1",
            stock_quantity=1,
            is_active=True,
        )
        self.session = GuestSession.objects.create(user=self.user)
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)
        self.client.force_authenticate(self.user)
        self.payload = {
            "name": "Buyer",
            "email": "buyer@example.com",
            "phone": "9999999999",
            "address": "Test address",
            "city": "Chandigarh",
            "state": "Punjab",
            "pincode": "160001",
            "shipping_method": "standard",
        }

    def test_checkout_reserves_stock_atomically(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json")
        self.assertEqual(response.status_code, 201)

        self.variant.refresh_from_db()
        order = Order.objects.get(order_number=response.data["order_number"])

        self.assertEqual(self.variant.stock_quantity, 0)
        self.assertTrue(order.stock_reserved)
        self.assertEqual(order.status, "pending_payment")
        self.assertEqual(order.status_history.count(), 1)
        self.assertEqual(order.status_history.first().new_status, "pending_payment")

    def test_checkout_handles_multiple_variants_regardless_of_cart_order(self):
        second_product = Product.objects.create(
            sku="TEST-PRODUCT-2", name="Second Product", slug="second-product",
            category=self.category, description="Second test", price=Decimal("250.00"), is_active=True,
        )
        second_variant = ProductVariant.objects.create(
            product=second_product, name="Standard", sku="TEST-V2", stock_quantity=2, is_active=True,
        )
        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=second_variant, quantity=1)
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)

        response = self.client.post("/api/orders/create/", self.payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.variant.refresh_from_db()
        second_variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)
        self.assertEqual(second_variant.stock_quantity, 1)
        self.assertEqual(OrderItem.objects.filter(order__order_number=response.data["order_number"]).count(), 2)

    def test_second_order_cannot_oversell_last_unit(self):
        first = self.client.post("/api/orders/create/", self.payload, format="json")
        self.assertEqual(first.status_code, 201)

        self.session.cart_items.all().delete()
        CartItem.objects.create(session=self.session, variant=self.variant, quantity=1)

        second = self.client.post(
            "/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="checkout-second-attempt"
        )
        self.assertEqual(second.status_code, 409)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)
        self.assertEqual(Order.objects.count(), 1)

    def test_checkout_rejects_an_empty_cart(self):
        self.session.cart_items.all().delete()

        response = self.client.post("/api/orders/create/", self.payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], "Your cart is empty.")

    def test_checkout_returns_expected_order_response_fields(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            set(response.data),
            {
                "id", "order_number", "email", "full_name", "phone", "address_line1",
                "address_line2", "city", "state", "pincode", "shipping_method",
                "shipping_amount", "subtotal", "total", "status", "payment_status", "is_demo_order",
                "created_at", "updated_at", "items", "payment", "refunds", "status_history",
            },
        )
        self.assertEqual(len(response.data["items"]), 1)
        self.assertEqual(response.data["status"], "pending_payment")
        self.assertEqual(response.data["payment_status"], "pending")

    def test_standard_shipping_calculation(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["subtotal"], "500.00")
        self.assertEqual(response.data["shipping_amount"], "99.00")
        self.assertEqual(response.data["total"], "599.00")

    def test_express_shipping_calculation(self):
        payload = {**self.payload, "shipping_method": "express"}

        response = self.client.post("/api/orders/create/", payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["shipping_amount"], "149.00")
        self.assertEqual(response.data["total"], "649.00")

    def test_checkout_rejects_inactive_variant(self):
        self.variant.is_active = False
        self.variant.save(update_fields=["is_active"])

        response = self.client.post("/api/orders/create/", self.payload, format="json")

        self.assertEqual(response.status_code, 409)
        self.assertIn("no longer available", response.data["detail"])

    def test_checkout_rejects_invalid_shipping_method(self):
        response = self.client.post(
            "/api/orders/create/",
            {**self.payload, "shipping_method": "overnight"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("standard or express", response.data["detail"])

    def test_repeated_checkout_returns_same_order_without_reserving_stock_again(self):
        first = self.client.post(
            "/api/orders/create/",
            self.payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="checkout-repeat-1",
        )
        self.assertEqual(first.status_code, 201)

        self.variant.refresh_from_db()
        stock_after_first = self.variant.stock_quantity
        second = self.client.post(
            "/api/orders/create/",
            self.payload,
            format="json",
            HTTP_IDEMPOTENCY_KEY="checkout-repeat-1",
        )

        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["order_number"], first.data["order_number"])
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, stock_after_first)
        self.assertEqual(Order.objects.count(), 1)

    def test_checkout_rejects_reuse_of_key_with_conflicting_details(self):
        first = self.client.post(
            "/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="checkout-conflict-1"
        )
        self.assertEqual(first.status_code, 201)
        second = self.client.post(
            "/api/orders/create/",
            {**self.payload, "city": "Delhi"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="checkout-conflict-1",
        )
        self.assertEqual(second.status_code, 409)
        self.assertIn("Idempotency-Key", second.data["detail"])

    def test_checkout_persists_optional_address_line2(self):
        response = self.client.post(
            "/api/orders/create/",
            {**self.payload, "address_line2": "Flat 4B, Café lane — near park"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="checkout-address-1",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["address_line2"], "Flat 4B, Café lane — near park")
        self.assertEqual(Order.objects.get(order_number=response.data["order_number"]).address_line2, "Flat 4B, Café lane — near park")

    def test_checkout_allows_empty_address_line2(self):
        response = self.client.post(
            "/api/orders/create/", self.payload, format="json", HTTP_IDEMPOTENCY_KEY="checkout-address-2"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["address_line2"], "")

    def test_cancel_pending_order_releases_reserved_stock_and_audits(self):
        response = self.client.post("/api/orders/create/", self.payload, format="json")
        order_number = response.data["order_number"]

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 0)

        cancelled = self.client.post(
            f"/api/orders/{order_number}/cancel/",
            {},
            format="json",
        )

        self.assertEqual(cancelled.status_code, 200)

        self.variant.refresh_from_db()
        order = Order.objects.get(order_number=order_number)

        self.assertEqual(self.variant.stock_quantity, 1)
        self.assertFalse(order.stock_reserved)
        self.assertEqual(order.status, "cancelled")
        self.assertEqual(order.payment_status, "failed")
        self.assertEqual(order.status_history.count(), 2)
        self.assertEqual(order.status_history.last().new_status, "cancelled")
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind="order").exists())


class OrderLifecycleServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            password="test-password",
            is_staff=True,
            is_superuser=True,
        )
        self.customer = User.objects.create_user(username="buyer", password="test-password")

        category = Category.objects.create(name="Kurtas", slug="kurtas")
        self.product = Product.objects.create(
            category=category,
            name="Lifecycle Kurta",
            slug="lifecycle-kurta",
            sku="LIFE-KRT",
            description="Test",
            price=Decimal("1000.00"),
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name="M",
            sku="LIFE-KRT-M",
            stock_quantity=4,
        )

        self.order = Order.objects.create(
            user=self.customer,
            email="buyer@example.com",
            full_name="Buyer",
            phone="9999999999",
            address_line1="Test",
            city="Chandigarh",
            state="Punjab",
            pincode="160001",
            shipping_method="standard",
            shipping_amount=Decimal("99.00"),
            subtotal=Decimal("1000.00"),
            total=Decimal("1099.00"),
            status="placed",
            payment_status="paid",
            stock_reserved=False,
        )

        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            variant=self.variant,
            product_name=self.product.name,
            product_sku=self.product.sku,
            variant_name=self.variant.name,
            unit_price=self.product.price,
            quantity=2,
            line_total=Decimal("2000.00"),
        )

    def test_valid_forward_transitions_create_history_and_notification(self):
        for expected in ["processing", "shipped", "delivered"]:
            transition_order_status(
                self.order,
                expected,
                changed_by=self.owner,
                note=f"Moved to {expected}.",
            )
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, expected)

        history = list(self.order.status_history.all())
        self.assertEqual(
            [item.new_status for item in history],
            ["processing", "shipped", "delivered"],
        )
        self.assertEqual(OrderStatusHistory.objects.filter(order=self.order).count(), 3)
        self.assertEqual(
            Notification.objects.filter(recipient=self.owner, kind="order").count(),
            3,
        )

    def test_invalid_transition_is_rejected(self):
        with self.assertRaises(ValidationError):
            transition_order_status(
                self.order,
                "delivered",
                changed_by=self.owner,
            )

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "placed")

    def test_paid_cancellation_restores_inventory_without_faking_refund(self):
        self.variant.stock_quantity = 2
        self.variant.save(update_fields=["stock_quantity"])

        transition_order_status(
            self.order,
            "cancelled",
            changed_by=self.owner,
            note="Customer cancellation approved.",
        )

        self.variant.refresh_from_db()
        self.order.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 4)
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.order.status_history.last().new_status, "cancelled")
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.owner,
                message__icontains="Refund action is still required",
            ).exists()
        )

    def test_terminal_orders_cannot_move_again(self):
        transition_order_status(self.order, "processing", changed_by=self.owner)
        transition_order_status(self.order, "shipped", changed_by=self.owner)
        transition_order_status(self.order, "delivered", changed_by=self.owner)

        with self.assertRaises(ValidationError):
            transition_order_status(self.order, "processing", changed_by=self.owner)


class OrderAdminStatusActionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner", password="test-password", is_staff=True, is_superuser=True,
        )
        self.customer = User.objects.create_user(username="buyer", password="test-password")
        category = Category.objects.create(name="Admin Kurtas", slug="admin-kurtas")
        product = Product.objects.create(
            category=category, name="Admin Kurta", slug="admin-kurta", sku="ADMIN-KRT",
            description="Test", price=Decimal("500.00"),
        )
        self.variant = ProductVariant.objects.create(
            product=product, name="M", sku="ADMIN-KRT-M", stock_quantity=3,
        )
        self.order = Order.objects.create(
            user=self.customer, email="buyer@example.com", full_name="Buyer", phone="9999999999",
            address_line1="Test", city="Chandigarh", state="Punjab", pincode="160001",
            shipping_method="standard", subtotal=Decimal("500.00"), total=Decimal("599.00"),
            status="placed", payment_status="paid",
        )
        OrderItem.objects.create(
            order=self.order, product=product, variant=self.variant, product_name=product.name,
            product_sku=product.sku, variant_name=self.variant.name, unit_price=product.price,
            quantity=1, line_total=product.price,
        )
        self.client = Client(enforce_csrf_checks=True)

    def login(self):
        self.client.force_login(self.owner)

    def action_url(self, target):
        return reverse("admin:orders_order_status_action", args=[self.order.pk]) + f"?target={target}"

    def test_actions_follow_lifecycle_and_paid_pending_payment_can_be_placed(self):
        from orders.admin import OrderAdmin
        from django.contrib import admin

        order_admin = admin.site._registry[Order]
        expectations = {
            "pending_payment": {"placed", "cancelled"},
            "placed": {"processing", "cancelled"},
            "processing": {"shipped", "cancelled"},
            "shipped": {"delivered"},
            "delivered": set(),
            "cancelled": set(),
        }
        for current, expected in expectations.items():
            self.order.status = current
            self.order.payment_status = "paid"
            self.order.save(update_fields=["status", "payment_status"])
            actual = {value for value, _label, _danger in order_admin._manual_allowed_targets(self.order)}
            self.assertEqual(actual, expected)

    def test_unpaid_or_failed_pending_payment_does_not_expose_mark_placed(self):
        from django.contrib import admin

        order_admin = admin.site._registry[Order]
        for payment_status in ("pending", "failed"):
            self.order.status = "pending_payment"
            self.order.payment_status = payment_status
            self.order.save(update_fields=["status", "payment_status"])
            self.assertEqual(
                {value for value, _label, _danger in order_admin._manual_allowed_targets(self.order)},
                {"cancelled"},
            )

    def test_paid_pending_payment_exposes_mark_placed(self):
        from django.contrib import admin

        self.order.status = "pending_payment"
        self.order.payment_status = "paid"
        self.order.save(update_fields=["status", "payment_status"])
        order_admin = admin.site._registry[Order]
        self.assertEqual(
            {value for value, _label, _danger in order_admin._manual_allowed_targets(self.order)},
            {"placed", "cancelled"},
        )

    def test_changelist_renders_current_status_and_available_action_labels(self):
        self.login()
        response = self.client.get(reverse("admin:orders_order_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Placed")
        self.assertContains(response, "Paid")
        processing_url = reverse(
            "admin:orders_order_status_action",
            args=[self.order.pk],
        )
        self.assertContains(
            response,
            f'<a class="svaasa-order-action" href="{processing_url}?target=processing">Mark processing</a>',
            html=True,
        )
        self.assertContains(
            response,
            '<a class="svaasa-order-action svaasa-order-action--danger" '
            f'href="{processing_url}?target=cancelled">Cancel order</a>',
            html=True,
        )

    def test_valid_direct_transition_records_note_actor_and_notification(self):
        self.login()
        self.client.get(self.action_url("processing"))
        token = self.client.cookies["csrftoken"].value
        response = self.client.post(
            self.action_url("processing"),
            {"target": "processing", "expected_status": "placed", "note": "  Packed for dispatch.  ", "csrfmiddlewaretoken": token},
        )
        self.assertRedirects(response, reverse("admin:orders_order_changelist"))
        self.order.refresh_from_db()
        history = self.order.status_history.get()
        self.assertEqual(self.order.status, "processing")
        self.assertEqual(history.previous_status, "placed")
        self.assertEqual(history.new_status, "processing")
        self.assertEqual(history.changed_by, self.owner)
        self.assertEqual(history.note, "Packed for dispatch.")
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind="order").exists())

    def test_invalid_transition_is_rejected(self):
        self.login()
        self.client.get(self.action_url("processing"))
        token = self.client.cookies["csrftoken"].value
        response = self.client.post(
            self.action_url("processing"),
            {"target": "delivered", "csrfmiddlewaretoken": token},
        )
        self.assertRedirects(response, reverse("admin:orders_order_changelist"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.status_history.exists())

    def test_non_staff_is_rejected(self):
        self.client.force_login(self.customer)
        response = self.client.get(self.action_url("processing"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_without_order_change_permission_is_rejected_without_side_effects(self):
        staff = User.objects.create_user(
            username="limited-staff", password="test-password", is_staff=True,
        )
        self.client.force_login(staff)
        self.variant.refresh_from_db()
        initial_stock = self.variant.stock_quantity
        response = self.client.get(self.action_url("processing"))
        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.status_history.exists())
        self.assertFalse(Notification.objects.filter(recipient=staff, kind="order").exists())
        self.assertEqual(self.variant.stock_quantity, initial_stock)

    def test_get_confirmation_has_no_side_effects(self):
        self.login()
        self.variant.refresh_from_db()
        initial_stock = self.variant.stock_quantity
        response = self.client.get(self.action_url("processing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Confirm status change")
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.status_history.exists())
        self.assertFalse(Notification.objects.filter(recipient=self.owner, kind="order").exists())
        self.assertEqual(self.variant.stock_quantity, initial_stock)

    def test_csrf_is_required(self):
        self.login()
        response = self.client.post(self.action_url("processing"), {"target": "processing"})
        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "placed")

    def test_paid_cancellation_restores_inventory_once_without_refund(self):
        self.variant.stock_quantity = 2
        self.variant.save(update_fields=["stock_quantity"])
        self.login()
        self.client.get(self.action_url("cancelled"))
        token = self.client.cookies["csrftoken"].value
        self.client.post(
            self.action_url("cancelled"),
            {"target": "cancelled", "expected_status": "placed", "csrfmiddlewaretoken": token},
        )
        self.order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.order.payment_status, "paid")
        self.assertEqual(self.variant.stock_quantity, 3)
        self.assertEqual(self.order.status_history.count(), 1)
        self.assertFalse(self.order.refunds.exists())

    def test_note_over_500_characters_is_rejected(self):
        self.login()
        self.client.get(self.action_url("processing"))
        token = self.client.cookies["csrftoken"].value
        self.client.post(
            self.action_url("processing"),
            {"target": "processing", "expected_status": "placed", "note": "x" * 501, "csrfmiddlewaretoken": token},
        )
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "placed")

    def test_malicious_payment_status_submission_keeps_original_value(self):
        form_data = model_to_dict(self.order)
        form_data.update({"status": "processing", "payment_status": "refunded", "status_note": ""})
        form = OrderAdminForm(data=form_data, instance=self.order)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["payment_status"], "paid")
        self.assertTrue(form.fields["payment_status"].disabled)
        form.save()
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "paid")

    def test_detail_form_makes_payment_status_read_only(self):
        form = OrderAdminForm(instance=self.order)
        self.assertTrue(form.fields["payment_status"].disabled)

    def test_admin_change_form_ignores_submitted_payment_status(self):
        self.login()
        change_url = reverse("admin:orders_order_change", args=[self.order.pk])
        self.client.get(change_url)
        csrf_token = self.client.cookies["csrftoken"].value
        form = OrderAdminForm(instance=self.order)
        post_data = {
            key: value for key, value in model_to_dict(self.order).items() if value is not None
        }
        post_data.update({
            "status": "processing",
            "payment_status": "refunded",
            "status_note": "Admin form transition",
            "_save": "Save",
            "csrfmiddlewaretoken": csrf_token,
            "status_history-TOTAL_FORMS": "0",
            "status_history-INITIAL_FORMS": "0",
            "status_history-MIN_NUM_FORMS": "0",
            "status_history-MAX_NUM_FORMS": "1000",
            "items-TOTAL_FORMS": "0",
            "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
        })
        for field_name, field in form.fields.items():
            if field_name not in post_data and field.initial is not None:
                post_data[field_name] = field.initial
        response = self.client.post(change_url, post_data)
        self.assertEqual(response.status_code, 302, response.context)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "processing")
        self.assertEqual(self.order.payment_status, "paid")

    def test_unexpected_transition_exception_is_safe_and_has_no_success(self):
        self.login()
        self.client.get(self.action_url("processing"))
        token = self.client.cookies["csrftoken"].value
        with patch("orders.admin.transition_order_status", side_effect=RuntimeError("database details")):
            response = self.client.post(
                self.action_url("processing"),
                {
                    "target": "processing",
                    "expected_status": "placed",
                    "csrfmiddlewaretoken": token,
                },
            )
        self.assertRedirects(response, reverse("admin:orders_order_changelist"))
        message_texts = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertIn("Order status could not be changed because of an unexpected error.", message_texts)
        self.assertFalse(any("moved to" in message for message in message_texts))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "placed")
        self.assertFalse(self.order.status_history.exists())
        self.assertFalse(Notification.objects.filter(recipient=self.owner, kind="order").exists())

    def test_stale_target_cannot_overwrite_newer_status(self):
        self.login()
        self.client.get(self.action_url("processing"))
        token = self.client.cookies["csrftoken"].value
        transition_order_status(self.order, "processing", changed_by=self.owner)
        response = self.client.post(
            self.action_url("processing"),
            {"target": "processing", "csrfmiddlewaretoken": token},
        )
        self.assertRedirects(response, reverse("admin:orders_order_changelist"))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "processing")
        self.assertEqual(self.order.status_history.count(), 1)


class OrderAdminFormTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username="buyer",
            password="test-password",
        )
        self.order = Order.objects.create(
            user=self.customer,
            email="buyer@example.com",
            full_name="Buyer",
            phone="9999999999",
            address_line1="Test",
            city="Chandigarh",
            state="Punjab",
            pincode="160001",
            shipping_method="standard",
            subtotal=Decimal("500.00"),
            total=Decimal("599.00"),
            status="placed",
            payment_status="paid",
        )

    def test_admin_form_only_offers_valid_next_states(self):
        form = OrderAdminForm(instance=self.order)
        self.assertEqual(
            [value for value, _ in form.fields["status"].choices],
            ["placed", "processing", "cancelled"],
        )

    def test_admin_form_rejects_invalid_jump(self):
        form = OrderAdminForm(
            data={"status": "delivered", "status_note": ""},
            instance=self.order,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("status", form.errors)
