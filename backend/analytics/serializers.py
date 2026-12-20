from rest_framework import serializers

from .models import PageView


class OwnerPageViewSerializer(serializers.ModelSerializer):
    class Meta:
        model = PageView
        fields = ("id", "visitor_id", "session_id", "path", "referrer", "utm_source", "utm_medium", "utm_campaign", "device_type", "created_at")
        read_only_fields = fields
