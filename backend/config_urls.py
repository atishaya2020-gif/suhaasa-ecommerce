from django.contrib import admin
from django.urls import include, path
from django.http import JsonResponse
from django.db import connection
from django.db.utils import DatabaseError


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return JsonResponse({"status": "ok", "service": "suhaasa-api", "database": "available"})
    except Exception:
        return JsonResponse({"status": "degraded", "service": "suhaasa-api", "database": "unavailable"}, status=503)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path("api/ready/", health, name="readiness"),
    path("api/products/", include("products.urls")),
    path("api/commerce/", include("commerce.urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/payments/", include("payments.urls")),
    path("api/analytics/", include("analytics.urls")),
]
