import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse


logger = logging.getLogger(__name__)
ADMIN_LOGIN_LIMIT = 10
ADMIN_LOGIN_WINDOW_SECONDS = 60


class AdminLoginThrottleMiddleware:
    """Bound repeated admin login attempts without exposing authentication details."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.rstrip("/") == "/admin/login" and request.method == "POST":
            address = request.META.get("REMOTE_ADDR", "unknown")
            digest = hashlib.sha256(address.encode("utf-8")).hexdigest()[:24]
            key = f"svaasa:admin-login:{digest}"
            try:
                attempts = cache.get(key, 0)
                if attempts >= ADMIN_LOGIN_LIMIT:
                    logger.warning(
                        "Administrative login throttled",
                        extra={"event": "admin_login_throttled"},
                    )
                    return JsonResponse(
                        {"detail": "Too many administrative login attempts. Try again later."},
                        status=429,
                    )
                if attempts:
                    cache.incr(key)
                else:
                    cache.add(key, 1, timeout=ADMIN_LOGIN_WINDOW_SECONDS)
            except Exception:
                logger.exception(
                    "Administrative login throttle unavailable",
                    extra={"event": "admin_login_throttle_unavailable", "deployment_env": settings.DEPLOYMENT_ENV},
                )
                if settings.DEPLOYMENT_ENV == "production":
                    return JsonResponse(
                        {"detail": "Administrative login is temporarily unavailable."},
                        status=503,
                    )
                # Development/demo intentionally retain local access when the optional
                # cache is unavailable; production fails closed above.
                logger.warning("Administrative login throttle fallback is enabled in development/demo; cache outage is visible in logs.")
        return self.get_response(request)
