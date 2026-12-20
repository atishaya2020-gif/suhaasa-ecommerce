from rest_framework import serializers
from .models import Promotion

class OwnerPromotionSerializer(serializers.ModelSerializer):
    discount_value = serializers.DecimalField(source="value", max_digits=10, decimal_places=2)
    discount_type = serializers.CharField()

    class Meta:
        model = Promotion
        fields = ("id", "code", "discount_type", "discount_value", "minimum_subtotal", "starts_at", "expires_at", "usage_limit", "usage_count", "active", "created_at")
        read_only_fields = ("id", "usage_count", "created_at")

    def to_internal_value(self, data):
        value = data.copy()
        if value.get("discount_type") == "percentage":
            value["discount_type"] = Promotion.PERCENT
        return super().to_internal_value(value)

    def to_representation(self, instance):
        result = super().to_representation(instance)
        if result.get("discount_type") == Promotion.PERCENT:
            result["discount_type"] = "percentage"
        return result

    def validate(self, attrs):
        discount_type = attrs.get("discount_type", getattr(self.instance, "discount_type", None))
        value = attrs.get("value", getattr(self.instance, "value", None))
        if value is None or value <= 0 or (discount_type == Promotion.PERCENT and value > 100):
            raise serializers.ValidationError({"discount_value": "Must be greater than zero and percentage values cannot exceed 100."})
        if attrs.get("expires_at") and attrs.get("starts_at") and attrs["expires_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"expires_at": "Must be after starts_at."})
        return attrs
