import contextvars
import json
import logging
from datetime import datetime, timezone


correlation_id = contextvars.ContextVar("correlation_id", default="-")


class CorrelationIdMiddleware:
    """Attach a bounded request ID to logs and responses without logging request data."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        import uuid

        supplied = request.headers.get("X-Request-ID", "").strip()
        request_id = supplied[:100] if supplied and all(char.isalnum() or char in "-_." for char in supplied) else uuid.uuid4().hex
        token = correlation_id.set(request_id)
        request.correlation_id = request_id
        try:
            response = self.get_response(request)
        finally:
            correlation_id.reset(token)
        response["X-Request-ID"] = request_id
        return response


class JsonFormatter(logging.Formatter):
    """Small dependency-free JSON formatter for process stdout/stderr collection."""

    def format(self, record):
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id.get(),
        }
        for key in ("event", "order_number", "payment_status", "refund_status", "webhook_state", "count"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.name == "django.request" and getattr(record, "status_code", None):
            payload["status_code"] = record.status_code
        return json.dumps(payload, ensure_ascii=False, default=str)
