from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.http import JsonResponse
from django.db import connection
from django.db.utils import DatabaseError


def health(request):
    return JsonResponse({"status": "ok", "service": "suhaasa-api"})


def readiness(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse(
            {"status": "unavailable", "service": "suhaasa-api", "dependency": "database"},
            status=503,
        )
    return JsonResponse({"status": "ready", "service": "suhaasa-api"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path("api/ready/", readiness, name="readiness"),
    path("api/products/", include("products.urls")),
    path("api/commerce/", include("commerce.urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/payments/", include("payments.urls")),
    path("api/analytics/", include("analytics.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/marketing/", include("marketing.urls")),
    path("api/admin/", include("admin_api.urls")),
    path("api/owner/", include("store_settings.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
