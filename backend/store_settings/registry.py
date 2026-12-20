"""Allowlisted, non-secret owner settings."""

SETTING_DEFINITIONS = {
    "store_name": {"type": "string", "default": "Svaasa", "max_length": 120},
    "support_email": {"type": "string", "default": "", "max_length": 254},
    "currency": {"type": "string", "default": "INR", "choices": ("INR", "USD", "EUR")},
    "low_stock_threshold": {"type": "integer", "default": 5, "min": 0, "max": 100000},
    "storefront_enabled": {"type": "boolean", "default": True},
}


def validate_value(key, value):
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email
    definition = SETTING_DEFINITIONS.get(key)
    if not definition:
        raise ValueError("This setting is not allowlisted.")
    kind = definition["type"]
    if kind == "string":
        if not isinstance(value, str) or len(value) > definition["max_length"]:
            raise ValueError("Invalid string value.")
        if key == "support_email" and value:
            try:
                validate_email(value)
            except ValidationError as exc:
                raise ValueError("Invalid email value.") from exc
        if "choices" in definition and value not in definition["choices"]:
            raise ValueError("Invalid choice.")
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int) or not definition["min"] <= value <= definition["max"]:
            raise ValueError("Invalid integer value.")
    elif kind == "boolean" and not isinstance(value, bool):
        raise ValueError("Invalid boolean value.")
    return value
