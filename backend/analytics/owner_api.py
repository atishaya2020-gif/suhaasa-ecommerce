from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination

from admin_api.permissions import IsStaffAdmin
from .models import PageView
from .serializers import OwnerPageViewSerializer


class OwnerAnalyticsPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_page_size(self, request):
        raw = request.query_params.get("page_size")
        if raw is not None:
            try:
                size = int(raw)
            except (TypeError, ValueError):
                raise ValidationError({"page_size": "Must be an integer between 1 and 100."})
            if not 1 <= size <= 100:
                raise ValidationError({"page_size": "Must be between 1 and 100."})
        return super().get_page_size(request)


class OwnerPageViewListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "analytics.view_pageview"
    pagination_class = OwnerAnalyticsPagination
    serializer_class = OwnerPageViewSerializer

    def get_queryset(self):
        params = self.request.query_params
        queryset = PageView.objects.all()
        search = params.get("search", "").strip()
        if len(search) > 120:
            raise ValidationError({"search": "Must be 120 characters or fewer."})
        if search:
            queryset = queryset.filter(path__icontains=search)
        for field in ("path", "device_type", "utm_source", "utm_medium", "utm_campaign"):
            value = params.get(field)
            if value:
                if field == "device_type" and value not in {"mobile", "tablet", "desktop", "unknown"}:
                    raise ValidationError({field: "Invalid device type."})
                queryset = queryset.filter(**{field: value if field != "path" else value})
        for key in ("from", "to"):
            raw = params.get(key)
            if raw:
                try:
                    parsed = datetime.strptime(raw, "%Y-%m-%d").date()
                except (TypeError, ValueError):
                    raise ValidationError({key: "Must be a valid date in YYYY-MM-DD format."})
                if key == "from":
                    queryset = queryset.filter(created_at__gte=timezone.make_aware(datetime.combine(parsed, datetime.min.time())))
                else:
                    queryset = queryset.filter(created_at__lt=timezone.make_aware(datetime.combine(parsed + timedelta(days=1), datetime.min.time())))
        return queryset.order_by("-created_at", "-id")
