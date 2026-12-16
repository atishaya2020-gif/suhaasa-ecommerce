from collections import defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Count

from orders.models import Order, OrderItem
from payments.models import Payment, Refund, WebhookEvent
from products.models import InventoryAdjustment, ProductVariant


class Command(BaseCommand):
    help = "Read-only preflight checks for migration and release readiness."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.blockers = []
        self.warnings = []

    def _report(self, level, message):
        stream = self.stdout if level == "PASS" else self.stderr
        style = getattr(self.style, level, self.style.WARNING)
        stream.write(style(f"{level}: {message}"))

    def _table_available(self, model):
        table = model._meta.db_table
        tables = connection.introspection.table_names()
        if table not in tables:
            self.warnings.append(f"{table} is not present; its migration must be applied before checking it.")
            self._report("WARNING", self.warnings[-1])
            return False
        return True

    def _field_available(self, model, field_name):
        table = model._meta.db_table
        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(cursor, table)
            }
        if field_name not in columns:
            message = f"{table}.{field_name} is not present; its migration is pending, so this check was skipped."
            self.warnings.append(message)
            self._report("WARNING", message)
            return False
        return True

    def _check_checkout_keys(self):
        if not self._table_available(Order) or not self._field_available(Order, "checkout_idempotency_key"):
            return
        duplicates = (
            Order.objects.exclude(checkout_idempotency_key="")
            .values("user_id", "checkout_idempotency_key")
            .annotate(count=Count("id"))
            .filter(count__gt=1)
        )
        count = duplicates.count()
        if count:
            message = f"{count} duplicate non-empty checkout idempotency key group(s) found."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "No duplicate checkout idempotency keys found.")

    def _check_refund_ids(self):
        if not self._table_available(Refund):
            return
        duplicates = (
            Refund.objects.exclude(gateway_refund_id="")
            .values("gateway_refund_id")
            .annotate(count=Count("id"))
            .filter(count__gt=1)
        )
        count = duplicates.count()
        if count:
            message = f"{count} duplicate non-empty gateway refund identifier group(s) found."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "No duplicate non-empty gateway refund identifiers found.")

    def _check_webhook_ids(self):
        if not self._table_available(WebhookEvent):
            return
        duplicates = (
            WebhookEvent.objects.values("event_id")
            .annotate(count=Count("id"))
            .filter(count__gt=1)
        )
        count = duplicates.count()
        if count:
            message = f"{count} duplicate webhook event identifier group(s) found."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "No duplicate webhook event identifiers found.")

    def _check_statuses_and_relationships(self):
        if not self._table_available(Order):
            return
        valid_order = {value for value, _ in Order.STATUS_CHOICES}
        valid_payment = {value for value, _ in Order.PAYMENT_STATUS_CHOICES}
        invalid_orders = Order.objects.exclude(status__in=valid_order).count()
        invalid_payment_statuses = Order.objects.exclude(payment_status__in=valid_payment).count()
        if invalid_orders or invalid_payment_statuses:
            message = f"Invalid order statuses={invalid_orders}, payment statuses={invalid_payment_statuses}."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Order and order-payment status values are valid.")

        if not self._table_available(Payment):
            return
        valid_gateway = {value for value, _ in Payment.STATUS_CHOICES}
        invalid_gateway = Payment.objects.exclude(status__in=valid_gateway).count()
        if invalid_gateway:
            message = f"{invalid_gateway} payment record(s) have invalid gateway status values."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Payment status values are valid.")

        if not self._table_available(Refund):
            return
        valid_refund = {value for value, _ in Refund.STATUS_CHOICES}
        invalid_refunds = Refund.objects.exclude(status__in=valid_refund).count()
        if invalid_refunds:
            message = f"{invalid_refunds} refund record(s) have invalid status values."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Refund status values are valid.")

        inconsistent = Order.objects.filter(payment_status="paid").exclude(status__in={
            "placed", "processing", "shipped", "delivered", "cancelled",
        }).count()
        if inconsistent:
            message = f"{inconsistent} paid order(s) have a pending/expired order status."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Paid orders have a compatible order status.")

        missing_payment = Order.objects.filter(
            payment_status__in={"paid", "refunded"},
        ).filter(payment__isnull=True).count()
        if missing_payment:
            message = f"{missing_payment} paid/refunded order(s) have no related payment record."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Paid/refunded orders have related payment records.")

    def _check_inventory(self):
        if not self._table_available(ProductVariant):
            return
        negative = ProductVariant.objects.filter(stock_quantity__lt=0).count()
        if negative:
            message = f"{negative} inventory variant(s) have negative stock."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "No negative inventory stock found.")

        if self._table_available(OrderItem):
            invalid_items = OrderItem.objects.filter(quantity__lte=0).count()
            missing_variant = OrderItem.objects.filter(variant__isnull=True).count()
            if invalid_items:
                message = f"{invalid_items} order item(s) have non-positive quantities."
                self.blockers.append(message)
                self._report("FAIL", message)
            else:
                self._report("PASS", "Order item quantities are positive.")
            if missing_variant:
                self._report("WARNING", f"{missing_variant} order item(s) have no variant; this is permitted by the model and was not treated as a blocker.")

        if self._table_available(InventoryAdjustment):
            invalid_adjustments = InventoryAdjustment.objects.filter(quantity_before__lt=0).count() + InventoryAdjustment.objects.filter(quantity_after__lt=0).count()
            if invalid_adjustments:
                message = f"{invalid_adjustments} inventory adjustment value(s) are negative."
                self.blockers.append(message)
                self._report("FAIL", message)
            else:
                self._report("PASS", "Inventory adjustment quantities are non-negative.")

    def _check_totals(self):
        if not self._table_available(Order) or not self._table_available(OrderItem):
            return
        mismatches = 0
        for order in Order.objects.only("id", "order_number", "subtotal", "shipping_amount", "total").iterator():
            expected = order.subtotal + order.shipping_amount
            if order.total != expected:
                mismatches += 1
        if mismatches:
            message = f"{mismatches} order total(s) do not equal subtotal plus shipping amount."
            self.blockers.append(message)
            self._report("FAIL", message)
        else:
            self._report("PASS", "Order monetary totals match subtotal plus shipping amount.")

    def handle(self, *args, **options):
        self._report("PASS", "Release readiness inspection is read-only; no records will be modified.")
        self._check_checkout_keys()
        self._check_refund_ids()
        self._check_webhook_ids()
        self._check_statuses_and_relationships()
        self._check_inventory()
        self._check_totals()

        if self.blockers:
            self._report("FAIL", f"Release readiness blocked by {len(self.blockers)} finding(s).")
            raise CommandError("Release readiness checks found blockers; review the FAIL findings above.")
        if self.warnings:
            self._report("WARNING", f"Release readiness has {len(self.warnings)} warning(s); review pending migrations or ambiguous records.")
        else:
            self._report("PASS", "Release readiness checks passed with no warnings.")
