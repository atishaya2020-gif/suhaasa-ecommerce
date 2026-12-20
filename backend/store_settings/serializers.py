from rest_framework import serializers
from .models import StoreSetting, StoreSettingAudit
from .registry import SETTING_DEFINITIONS, validate_value


class StoreSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreSetting
        fields = ("key", "value", "version", "updated_at")
        read_only_fields = ("updated_at", "version")

    def validate(self, attrs):
        key = attrs.get("key", getattr(self.instance, "key", None))
        if self.instance and "key" in attrs and attrs["key"] != self.instance.key:
            raise serializers.ValidationError({"key": "Setting keys cannot be changed."})
        if key not in SETTING_DEFINITIONS:
            raise serializers.ValidationError({"key": "This setting is not allowlisted."})
        try:
            validate_value(key, attrs.get("value", self.instance.value if self.instance else None))
        except ValueError as exc:
            raise serializers.ValidationError({"value": str(exc)}) from exc
        return attrs


class StoreSettingAuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreSettingAudit
        fields = ("id", "key", "old_value", "new_value", "changed_by", "created_at")
        read_only_fields = fields
