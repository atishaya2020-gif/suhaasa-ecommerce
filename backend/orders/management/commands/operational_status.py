from django.core.management.base import BaseCommand
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from orders.models import Order
from payments.models import Payment, Refund, WebhookEvent
from products.models import ProductVariant


class Command(BaseCommand):
    help = "Read-only operational status for payment, webhook, refund, and inventory review."

    def handle(self, *args, **options):
        now = timezone.now()
        uncertain_orders = Order.objects.filter(
            status="pending_payment", stock_reserved=True
        ).filter(Q(payment_status="pending") | Q(payment_status="failed"))
        gateway_attention = Payment.objects.filter(status__in={"created", "authorized"})
        refunds_attention = Refund.objects.filter(status__in={"processing", "failed"})
        tables = set(connection.introspection.table_names())
        stale_webhooks = None
        if WebhookEvent._meta.db_table in tables:
            stale_webhooks = WebhookEvent.objects.filter(
                Q(state="failed") | Q(state="processing", lease_expires_at__lt=now)
            )
        negative_inventory = ProductVariant.objects.filter(stock_quantity__lt=0)

        self.stdout.write("Operational status (read-only; no records modified)")
        self.stdout.write(f"NORMAL pending payment reservations: {uncertain_orders.filter(payment_status='pending').count()}")
        self.stdout.write(f"MANUAL payment reconciliation: {gateway_attention.count()}")
        self.stdout.write(f"MANUAL refund reconciliation: {refunds_attention.count()}")
        if stale_webhooks is None:
            self.stdout.write("MANUAL webhook retry/review: unavailable (payments webhook migration pending)")
        else:
            self.stdout.write(f"MANUAL webhook retry/review: {stale_webhooks.count()}")
        self.stdout.write(f"CONFIRMED inventory problems (negative stock): {negative_inventory.count()}")
