import os

from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from products.models import Category, Product, ProductVariant
from orders.models import Order, OrderItem, OrderStatusHistory
from notifications.models import Notification


class Command(BaseCommand):
    help = "Create deterministic disposable fixtures for Playwright admin tests."

    def handle(self, *args, **options):
        if settings.DEPLOYMENT_ENV != "demo":
            raise CommandError("Playwright fixtures are only permitted in the explicit demo environment.")
        if not settings.SVAASA_DEMO_MODE and os.getenv("PLAYWRIGHT_FIXTURE_SETUP") != "1":
            raise CommandError("Playwright fixtures require demo mode unless PLAYWRIGHT_FIXTURE_SETUP=1 is set for an isolated browser fixture bootstrap.")

        admin_username = os.getenv("PLAYWRIGHT_ADMIN_USERNAME", "").strip()
        admin_password = os.getenv("PLAYWRIGHT_ADMIN_PASSWORD", "")
        customer_password = os.getenv("PLAYWRIGHT_TEST_PASSWORD", "")
        if not admin_username or not admin_password or not customer_password:
            raise CommandError(
                "PLAYWRIGHT_ADMIN_USERNAME, PLAYWRIGHT_ADMIN_PASSWORD, and PLAYWRIGHT_TEST_PASSWORD are required."
            )

        User = get_user_model()
        admin = User.objects.filter(username=admin_username).first()
        if admin is not None:
            if not admin.email.endswith("@example.invalid") or not admin.username.startswith("playwright-"):
                raise CommandError("Refusing to modify an existing non-disposable admin account.")
            if not (admin.is_staff and admin.is_superuser):
                raise CommandError("Refusing to promote an existing account to the Playwright admin.")
        else:
            admin = User(username=admin_username, email=f"{admin_username}@example.invalid")
            admin.is_staff = True
            admin.is_superuser = True
            admin.is_active = True
            admin.set_password(admin_password)
            admin.save()

        for username, user_options in {
            "playwright-customer": {"is_staff": False, "is_active": True},
            "playwright-nonstaff": {"is_staff": False, "is_active": True},
            "playwright-inactive": {"is_staff": True, "is_active": False},
        }.items():
            user = User.objects.filter(username=username).first()
            if user is not None:
                if not user.email.endswith("@example.invalid") or user.is_superuser:
                    raise CommandError(f"Refusing to modify existing non-disposable account: {username}.")
                if user.is_staff != user_options["is_staff"] or user.is_active != user_options["is_active"]:
                    raise CommandError(f"Refusing to change privileges or activity for existing account: {username}.")
                continue
            user = User(username=username, email=f"{username}@example.invalid")
            user.is_staff = user_options["is_staff"]
            user.is_superuser = False
            user.is_active = user_options["is_active"]
            user.set_password(customer_password)
            user.save()

        category, _ = Category.objects.get_or_create(
            slug="playwright-category",
            defaults={"name": "Playwright Category", "description": "Disposable browser-test category"},
        )
        product, _ = Product.objects.get_or_create(
            sku="PW-BASE-001",
            defaults={
                "name": "Playwright Base Product",
                "slug": "playwright-base-product",
                "category": category,
                "description": "Disposable browser-test product",
                "price": Decimal("125.00"),
                "is_active": True,
            },
        )
        if product.category_id != category.id or product.name != "Playwright Base Product" or not product.is_active:
            product.category = category
            product.name = "Playwright Base Product"
            product.is_active = True
            product.save(update_fields=["category", "name", "is_active", "updated_at"])
        variant, _ = ProductVariant.objects.get_or_create(
            sku="PW-BASE-001-STD",
            defaults={"product": product, "name": "Standard", "stock_quantity": 20, "low_stock_threshold": 5},
        )
        if variant.product_id != product.id or variant.name != "Standard" or not variant.is_active:
            variant.product = product
            variant.name = "Standard"
            variant.is_active = True
            variant.save(update_fields=["product", "name", "is_active"])
        mutation_order, _ = Order.objects.get_or_create(
            order_number="SH-PLAYWRIGHT-MUTATE",
            defaults={
                "user": admin,
                "email": admin.email,
                "full_name": "Playwright Mutation Order",
                "phone": "+919876543210",
                "address_line1": "Disposable Test Address",
                "city": "Chandigarh",
                "state": "Punjab",
                "pincode": "160001",
                "shipping_method": "standard",
                "subtotal": Decimal("125.00"),
                "total": Decimal("125.00"),
                "status": "placed",
                "payment_status": "pending",
                "stock_reserved": False,
                "is_demo_order": False,
            },
        )
        OrderItem.objects.get_or_create(
            order=mutation_order,
            product=product,
            variant=variant,
            defaults={
                "product_name": product.name,
                "product_sku": product.sku,
                "variant_name": variant.name,
                "unit_price": product.price,
                "quantity": 1,
                "line_total": product.price,
            },
        )
        OrderStatusHistory.objects.get_or_create(
            order=mutation_order,
            previous_status="",
            new_status="placed",
            defaults={"changed_by": admin, "note": "Disposable mutation fixture."},
        )
        demo_order, _ = Order.objects.get_or_create(
            order_number="SH-PLAYWRIGHT-DEMO",
            defaults={
                "user": admin,
                "email": admin.email,
                "full_name": "Playwright Demo Order",
                "phone": "+919876543210",
                "address_line1": "Disposable Demo Address",
                "city": "Chandigarh",
                "state": "Punjab",
                "pincode": "160001",
                "shipping_method": "standard",
                "subtotal": Decimal("125.00"),
                "total": Decimal("125.00"),
                "status": "placed",
                "payment_status": "pending",
                "stock_reserved": False,
                "is_demo_order": True,
            },
        )
        OrderStatusHistory.objects.get_or_create(
            order=demo_order,
            previous_status="",
            new_status="placed",
            defaults={"changed_by": admin, "note": "Disposable demo fixture."},
        )
        Notification.objects.get_or_create(
            recipient=admin,
            kind="system",
            dedupe_key="playwright-mutation-notification",
            defaults={"title": "Playwright mutation notification", "message": "Disposable notification for read-persistence coverage."},
        )
        self.stdout.write(self.style.SUCCESS("Playwright fixtures ready."))
