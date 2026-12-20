from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination

from admin_api.permissions import IsStaffAdmin
from .models import Payment, Refund
from .serializers import OwnerPaymentSerializer, OwnerPaymentDetailSerializer, OwnerRefundSerializer


class OwnerReadPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_page_size(self, request):
        raw = request.query_params.get(self.page_size_query_param)
        if raw is not None:
            try:
                value = int(raw)
            except (TypeError, ValueError):
                raise ValidationError({"page_size": "Must be an integer between 1 and 100."})
            if value < 1 or value > self.max_page_size:
                raise ValidationError({"page_size": "Must be between 1 and 100."})
        return super().get_page_size(request)


def _search_filter(queryset, value, *, payment=False):
    if not value:
        return queryset
    value = value.strip()
    if len(value) > 120:
        raise ValidationError({"search": "Must be 120 characters or fewer."})
    query = Q(order__order_number__icontains=value) | Q(order__full_name__icontains=value) | Q(order__email__icontains=value)
    if payment:
        query |= Q(gateway_order_id__icontains=value) | Q(gateway_payment_id__icontains=value)
    else:
        query |= Q(gateway_refund_id__icontains=value)
    return queryset.filter(query)


def _date_filter(queryset, request):
    """Apply inclusive ISO calendar date bounds to created_at, rejecting impossible dates."""
    values = {}
    for name, lookup in (("date_from", "created_at__gte"), ("date_to", "created_at__lt")):
        raw = request.query_params.get(name)
        if not raw:
            continue
        try:
            parsed = datetime.strptime(raw, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            raise ValidationError({name: "Must be a valid calendar date in YYYY-MM-DD format."})
        boundary = datetime.combine(parsed, time.min)
        if name == "date_to":
            boundary = boundary.replace(day=parsed.day) + timedelta(days=1)
        values[lookup] = timezone.make_aware(boundary, timezone.get_current_timezone())
    if "created_at__gte" in values and "created_at__lt" in values and values["created_at__gte"] >= values["created_at__lt"]:
        raise ValidationError({"date": "date_from must be on or before date_to."})
    return queryset.filter(**values)


class OwnerPaymentListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "payments.view_payment"
    pagination_class = OwnerReadPagination
    serializer_class = OwnerPaymentSerializer

    def get_queryset(self):
        queryset = Payment.objects.select_related("order").all()
        queryset = _search_filter(queryset, self.request.query_params.get("search", ""), payment=True)
        queryset = _date_filter(queryset, self.request)
        for key in ("status", "gateway", "currency"):
            value = self.request.query_params.get(key)
            if value:
                allowed = {choice[0] for choice in Payment._meta.get_field(key).choices} if key == "status" else None
                if allowed is not None and value not in allowed:
                    raise ValidationError({key: "Invalid value."})
                queryset = queryset.filter(**{key: value})
        method = self.request.query_params.get("payment_method")
        if method:
            if len(method.strip()) > 40:
                raise ValidationError({"payment_method": "Must be 40 characters or fewer."})
            queryset = queryset.filter(raw_response__method__iexact=method.strip())
        return queryset.order_by("-created_at", "-id")


class OwnerPaymentDetailAPIView(generics.RetrieveAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "payments.view_payment"
    serializer_class = OwnerPaymentDetailSerializer
    queryset = Payment.objects.select_related("order").prefetch_related("order__refunds")


class OwnerRefundListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "payments.view_refund"
    pagination_class = OwnerReadPagination
    serializer_class = OwnerRefundSerializer

    def get_queryset(self):
        queryset = Refund.objects.select_related("order").all()
        queryset = _search_filter(queryset, self.request.query_params.get("search", ""), payment=False)
        queryset = _date_filter(queryset, self.request)
        value = self.request.query_params.get("status")
        if value:
            allowed = {choice[0] for choice in Refund._meta.get_field("status").choices}
            if value not in allowed:
                raise ValidationError({"status": "Invalid value."})
            queryset = queryset.filter(status=value)
        return queryset.order_by("-created_at", "-id")
