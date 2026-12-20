"""Allowlisted provider payload storage for payment and refund records."""

import re


_MAX_ERROR_LENGTH = 300


def _clean_text(value, limit=160):
    if value in (None, ""):
        return ""
    return str(value).strip()[:limit]


def safe_provider_error(value):
    """Bound provider errors without retaining URLs, headers, or bodies."""
    text = _clean_text(value, _MAX_ERROR_LENGTH)
    text = re.sub(r"https?://\S+", "[url-redacted]", text)
    text = re.sub(r"(?i)(authorization|cookie|x-api-key|secret|token)\s*[:=]\s*\S+", r"\1=[redacted]", text)
    return text


def _entity(data, resource):
    if not isinstance(data, dict):
        return {}
    payload = data.get("payload")
    if isinstance(payload, dict):
        resource_data = payload.get(resource)
        if isinstance(resource_data, dict) and isinstance(resource_data.get("entity"), dict):
            return resource_data["entity"]
    return data


def _copy(source, names):
    return {name: source[name] for name in names if name in source and source[name] not in (None, "")}


def sanitize_payment_payload(data, *, event=None):
    source = _entity(data, "payment")
    result = _copy(source, {
        "id", "order_id", "amount", "currency", "status", "created_at",
        "fee", "tax", "method", "error_code", "error_description", "error_source",
        "error_step", "error_reason",
    })
    acquirer = source.get("acquirer_data")
    if isinstance(acquirer, dict):
        safe_acquirer = _copy(acquirer, {"arn", "rrn", "auth_code"})
        if safe_acquirer:
            result["acquirer_data"] = safe_acquirer
    if event:
        result["event"] = _clean_text(event, 80)
    if isinstance(data, dict):
        result.update(_copy(data, {"event_id", "account_id", "created_at"}))
        if "http_status" in data:
            result["http_status"] = data["http_status"]
        if data.get("error") and isinstance(data["error"], dict):
            result["error"] = _copy(data["error"], {"code", "description", "reason"})
    return result


def sanitize_refund_payload(data, *, event=None):
    source = _entity(data, "refund")
    result = _copy(source, {
        "id", "payment_id", "order_id", "amount", "currency", "status", "created_at",
        "receipt", "speed_requested", "speed_processed", "error_code", "error_description",
        "error_reason", "arn", "fee", "tax",
    })
    acquirer = source.get("acquirer_data")
    if isinstance(acquirer, dict):
        safe_acquirer = _copy(acquirer, {"arn", "rrn", "auth_code"})
        if safe_acquirer:
            result["acquirer_data"] = safe_acquirer
    if event:
        result["event"] = _clean_text(event, 80)
    if isinstance(data, dict):
        result.update(_copy(data, {"event_id", "account_id", "created_at"}))
        if "http_status" in data:
            result["http_status"] = data["http_status"]
        if data.get("error") and isinstance(data["error"], dict):
            result["error"] = _copy(data["error"], {"code", "description", "reason"})
    return result


def sanitize_local_marker(marker):
    if not isinstance(marker, dict):
        return {}
    return {"local": _copy(marker, {"action", "at", "attempt_version"})}
