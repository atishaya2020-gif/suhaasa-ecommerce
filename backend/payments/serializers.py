from rest_framework import serializers

from orders.models import Order
from .models import Payment, Refund


class OwnerOrderSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ("id", "order_number", "full_name", "email", "total", "status", "payment_status", "is_demo_order", "created_at")
        read_only_fields = fields


class OwnerPaymentSerializer(serializers.ModelSerializer):
    order = OwnerOrderSummarySerializer(read_only=True)
    payment_method = serializers.SerializerMethodField()

    def get_payment_method(self, obj):
        """Expose only the provider's payment method label, never raw card data."""
        value = (obj.raw_response or {}).get("method")
        return str(value).strip() if value not in (None, "") else None

    class Meta:
        model = Payment
        fields = ("id", "order", "gateway", "gateway_order_id", "gateway_payment_id", "status", "amount", "currency", "payment_method", "created_at", "updated_at")
        read_only_fields = fields


class OwnerPaymentDetailSerializer(OwnerPaymentSerializer):
    refunds = serializers.SerializerMethodField()

    def get_refunds(self, obj):
        return OwnerRefundSerializer(obj.order.refunds.all(), many=True).data

    class Meta(OwnerPaymentSerializer.Meta):
        fields = OwnerPaymentSerializer.Meta.fields + ("refunds",)


class OwnerRefundSerializer(serializers.ModelSerializer):
    order = OwnerOrderSummarySerializer(read_only=True)

    class Meta:
        model = Refund
        fields = ("id", "order", "amount", "currency", "reason", "note", "status", "gateway_refund_id", "created_at", "updated_at", "processed_at")
        read_only_fields = fields
