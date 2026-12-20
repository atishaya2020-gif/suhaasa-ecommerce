from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum, Q
from django.db.models.functions import Lower, TruncDate
from django.utils import timezone

from analytics.models import PageView
from orders.models import Order, OrderItem
from payments.models import Refund
from products.models import Product

ZERO = Decimal("0.00")


def _refund_total(order_qs):
    return Refund.objects.filter(order__in=order_qs, status="processed").aggregate(total=Sum("amount"))["total"] or ZERO


def _net_for(order_qs):
    gross = order_qs.aggregate(total=Sum("total"))["total"] or ZERO
    processed = _refund_total(order_qs)
    # Legacy fully-refunded orders may predate a Refund row. Do not report them
    # as revenue when their payment state is already refunded.
    legacy_refunded = order_qs.filter(payment_status="refunded").exclude(refunds__status="processed").aggregate(total=Sum("total"))["total"] or ZERO
    return max(ZERO, gross - processed - legacy_refunded)


def build_report(days=30):
    now = timezone.now()
    since = now - timedelta(days=days)
    local_tz = timezone.get_current_timezone()
    genuine = Order.objects.filter(created_at__gte=since, is_demo_order=False)
    captured = genuine.filter(payment_status__in=("paid", "refunded"))
    unpaid = genuine.exclude(payment_status__in=("paid", "refunded"))
    # A refunded order is retained in captured history, but contributes zero net
    # revenue (or its actual processed refund amount) rather than disappearing.
    net_revenue = _net_for(captured)
    gross = captured.aggregate(total=Sum("total"))["total"] or ZERO
    refunded = _refund_total(captured) + (captured.filter(payment_status="refunded").exclude(refunds__status="processed").aggregate(total=Sum("total"))["total"] or ZERO)

    traffic = PageView.objects.filter(created_at__gte=since)
    traffic_daily = traffic.annotate(day=TruncDate("created_at", tzinfo=local_tz)).values("day").annotate(
        pageviews=Count("id"), sessions=Count("session_id", distinct=True), visitors=Count("visitor_id", distinct=True)
    ).order_by("day")

    sales_daily = captured.annotate(day=TruncDate("created_at", tzinfo=local_tz)).values("day").annotate(
        gross=Sum("total"), paid_orders=Count("id", distinct=True)
    ).order_by("day")
    unpaid_daily = unpaid.annotate(day=TruncDate("created_at", tzinfo=local_tz)).values("day").annotate(
        orders=Count("id", distinct=True)
    ).order_by("day")

    prior_orders = Order.objects.filter(is_demo_order=False, created_at__lt=since)
    prior_email_keys = prior_orders.annotate(email_key=Lower("email")).values("email_key")
    repeat_customers = captured.annotate(email_key=Lower("email")).filter(email_key__in=prior_email_keys).values("email_key").distinct().count()
    acquired_customers = captured.annotate(email_key=Lower("email")).exclude(email_key__in=prior_orders.annotate(email_key=Lower("email")).values("email_key")).values("email_key").distinct().count()

    product_rows = OrderItem.objects.filter(order__in=captured).values("product_id", "product_name").annotate(
        units=Sum("quantity"), gross=Sum("line_total")
    ).order_by("-gross", "product_name")[:20]

    return {
        "period": {"days": days, "since": since.isoformat(), "timezone": timezone.get_current_timezone_name()},
        "traffic": {
            "pageviews": traffic.count(), "sessions": traffic.values("session_id").distinct().count(),
            "visitors": traffic.values("visitor_id").distinct().count(),
            "daily": [{**r, "day": r["day"].isoformat()} for r in traffic_daily],
            "top_pages": list(traffic.values("path").annotate(pageviews=Count("id"), visitors=Count("visitor_id", distinct=True)).order_by("-pageviews", "path")[:10]),
            "sources": list(traffic.exclude(utm_source="").values("utm_source").annotate(visits=Count("id")).order_by("-visits", "utm_source")[:10]),
        },
        "sales": {
            "gross": f"{gross:.2f}", "revenue": f"{net_revenue:.2f}", "net": f"{net_revenue:.2f}", "refunded": f"{refunded:.2f}",
            "paid_order_count": captured.count(), "unpaid_order_count": unpaid.count(), "order_count": genuine.count(),
        },
        "sales_series": [{"date": r["day"].isoformat(), "gross": f"{r['gross'] or ZERO:.2f}", "paid_orders": r["paid_orders"], "unpaid_orders": 0} for r in sales_daily] + [{"date": r["day"].isoformat(), "gross": "0.00", "paid_orders": 0, "unpaid_orders": r["orders"]} for r in unpaid_daily],
        "products": {"top": [{"product_id": r["product_id"], "name": r["product_name"], "units": r["units"], "gross": str(r["gross"] or ZERO)} for r in product_rows]},
        "acquisition": {"new_customers": acquired_customers, "repeat_customers": repeat_customers, "repeat_rate": round(repeat_customers / (acquired_customers + repeat_customers) * 100, 2) if acquired_customers + repeat_customers else 0},
    }
