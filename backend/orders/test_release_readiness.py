from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase

from .models import Order


User = get_user_model()


class ReleaseReadinessCommandTests(TestCase):
    def _order(self, **overrides):
        values = {
            "user": User.objects.create_user(username=f"readiness-{Order.objects.count()}"),
            "email": "readiness@example.com",
            "full_name": "Readiness Test",
            "phone": "9999999999",
            "address_line1": "Test address",
            "city": "Chandigarh",
            "state": "Punjab",
            "pincode": "160001",
            "shipping_method": "standard",
            "shipping_amount": Decimal("10.00"),
            "subtotal": Decimal("100.00"),
            "total": Decimal("110.00"),
            "status": "pending_payment",
            "payment_status": "pending",
            "stock_reserved": False,
        }
        values.update(overrides)
        return Order.objects.create(**values)

    def test_clean_database_passes_without_writing(self):
        before = Order.objects.count()
        output = StringIO()

        call_command("check_release_readiness", stdout=output, stderr=output)

        self.assertIn("PASS", output.getvalue())
        self.assertEqual(Order.objects.count(), before)

    def test_inconsistent_total_is_a_blocker_and_does_not_modify_data(self):
        order = self._order(total=Decimal("999.00"))
        before = Order.objects.get(pk=order.pk).total
        output = StringIO()

        with self.assertRaises(CommandError):
            call_command("check_release_readiness", stdout=output, stderr=output)

        self.assertIn("order total", output.getvalue())
        self.assertEqual(Order.objects.get(pk=order.pk).total, before)

    def test_invalid_status_is_a_blocker(self):
        order = self._order()
        Order.objects.filter(pk=order.pk).update(status="legacy_unknown")
        output = StringIO()

        with self.assertRaises(CommandError):
            call_command("check_release_readiness", stdout=output, stderr=output)

        self.assertIn("Invalid order statuses", output.getvalue())
        self.assertEqual(Order.objects.get(pk=order.pk).status, "legacy_unknown")
