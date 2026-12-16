from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.http import JsonResponse
import logging
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.utils import timezone
from rest_framework import generics, pagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.filters import OrderingFilter, SearchFilter

from accounts.models import CustomerProfile
from analytics.models import PageView
from orders.models import Order, OrderItem
from products.models import Category, InventoryAdjustment, Product, ProductVariant

from .permissions import IsAdminOwner, IsStaffAdmin
from .serializers import (
    AdminCategorySerializer, AdminIdentitySerializer, AdminInventoryAdjustmentSerializer,
    AdminOrderListSerializer, AdminProductCreateSerializer, AdminProductSerializer, AdminVariantSerializer,
)


User = get_user_model()
logger = logging.getLogger(__name__)


class AdminPagination(pagination.PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


class AdminLoginAPIView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(csrf_protect)
    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = request.data.get("password", "")
        user = authenticate(request=request, username=username, password=password)
        owner_username = getattr(settings, "SVAASA_ADMIN_OWNER_USERNAME", "")
        if not user or not user.is_active or not user.is_staff or not owner_username or user.username != owner_username:
            return Response({"detail": "Invalid admin credentials."}, status=401)
        login(request, user)
        return Response({"authenticated": True, "staff": True, "owner": True})


class AdminSessionAPIView(APIView):
    permission_classes = [IsAdminOwner]

    def get(self, request):
        if not request.user.is_authenticated:
            return Response({"authenticated": False, "staff": False}, status=401)
        if not IsAdminOwner().has_permission(request, self):
            return Response({"authenticated": True, "staff": False}, status=403)
        permissions = sorted(request.user.get_all_permissions())
        capabilities = {
            "dashboard_read": request.user.has_perm("analytics.view_pageview"),
            "products_read": request.user.has_perm("products.view_product"),
            "categories_read": request.user.has_perm("products.view_category"),
            "orders_read": request.user.has_perm("orders.view_order"),
            "inventory_read": request.user.has_perm("products.view_productvariant"),
            "inventory_adjust": request.user.has_perm("products.add_inventoryadjustment"),
            "customers_read": request.user.has_perm("accounts.view_customerprofile"),
            "payments_read": request.user.has_perm("payments.view_payment"),
            "refunds_read": request.user.has_perm("payments.view_refund"),
            "settings_manage": request.user.has_perm("auth.change_user"),
        }
        return Response({
            "authenticated": True,
            "staff": True,
            "owner": True,
            "user": AdminIdentitySerializer(request.user).data,
            "permissions": permissions,
            "capabilities": capabilities,
        })


class AdminCsrfAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class AdminLogoutAPIView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(csrf_protect)
    def post(self, request):
        logout(request)
        return Response({"authenticated": False})


class AdminCategoryListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_category"
    serializer_class = AdminCategorySerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name", "slug", "description"]
    ordering_fields = ["name", "sort_order", "id"]
    ordering = ["sort_order", "name"]

    def get_queryset(self):
        queryset = Category.objects.annotate(product_count=Count("products"))
        active = self.request.query_params.get("active")
        if active in {"true", "false"}:
            queryset = queryset.filter(is_active=active == "true")
        return queryset


class AdminProductListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_product"
    serializer_class = AdminProductSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name", "sku", "slug", "description", "category__name"]
    ordering_fields = ["name", "price", "created_at", "updated_at", "stock_quantity"]
    ordering = ["-created_at"]

    def get_queryset(self):
        queryset = Product.objects.select_related("category").prefetch_related("images").annotate(
            variant_count=Count("variants", distinct=True),
            stock_quantity=Sum("variants__stock_quantity", filter=Q(variants__is_active=True)),
        )
        active = self.request.query_params.get("active")
        if active not in {None, "true", "false"}:
            return queryset.none()
        if active in {"true", "false"}:
            queryset = queryset.filter(is_active=active == "true")
        category = self.request.query_params.get("category")
        if category:
            try:
                queryset = queryset.filter(category_id=int(category))
            except (TypeError, ValueError):
                return queryset.none()
        availability = self.request.query_params.get("availability")
        if availability not in {None, "published", "unpublished", "out_of_stock"}:
            return queryset.none()
        if availability == "published":
            queryset = queryset.filter(is_active=True, stock_quantity__gt=0)
        elif availability == "unpublished":
            queryset = queryset.filter(is_active=False)
        elif availability == "out_of_stock":
            queryset = queryset.filter(is_active=True, stock_quantity=0)
        return queryset


class AdminProductCreateAPIView(generics.CreateAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.add_product"
    serializer_class = AdminProductCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            product = serializer.save()
        except Exception:
            logger.exception("Admin product creation failed", extra={"owner": request.user.username})
            return Response({"detail": "Product could not be created. No changes were saved."}, status=500)
        return Response(AdminProductSerializer(product, context={"request": request}).data, status=201)


class AdminProductDetailAPIView(generics.RetrieveAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_product"
    serializer_class = AdminProductSerializer
    lookup_field = "slug"
    queryset = Product.objects.select_related("category").prefetch_related("images").annotate(
        variant_count=Count("variants", distinct=True),
        stock_quantity=Sum("variants__stock_quantity", filter=Q(variants__is_active=True)),
    )


class AdminOrderListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "orders.view_order"
    serializer_class = AdminOrderListSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["order_number", "full_name", "email"]
    ordering_fields = ["created_at", "updated_at", "total", "status"]
    ordering = ["-created_at"]

    def get_queryset(self):
        queryset = Order.objects.all()
        status_value = self.request.query_params.get("status")
        if status_value:
            queryset = queryset.filter(status=status_value)
        demo = self.request.query_params.get("demo")
        if demo in {"true", "false"}:
            queryset = queryset.filter(is_demo_order=demo == "true")
        return queryset


class AdminInventoryVariantListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_productvariant"
    serializer_class = AdminVariantSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["product__name", "product__sku", "name", "sku"]
    ordering_fields = ["stock_quantity", "low_stock_threshold", "product__name"]
    ordering = ["product__name", "name"]

    def get_queryset(self):
        queryset = ProductVariant.objects.select_related("product")
        stock_status = self.request.query_params.get("status")
        if stock_status == "out_of_stock":
            queryset = queryset.filter(stock_quantity=0)
        elif stock_status == "low_stock":
            queryset = queryset.filter(stock_quantity__gt=0, stock_quantity__lte=F("low_stock_threshold"))
        elif stock_status == "in_stock":
            queryset = queryset.filter(stock_quantity__gt=F("low_stock_threshold"))
        return queryset


class AdminInventoryHistoryAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_inventoryadjustment"
    serializer_class = AdminInventoryAdjustmentSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["variant__product__name", "variant__sku", "note", "adjusted_by__username"]
    ordering_fields = ["created_at", "quantity_change"]
    ordering = ["-created_at"]
    queryset = InventoryAdjustment.objects.select_related("variant__product", "adjusted_by")


class AdminDashboardAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "analytics.view_pageview"

    def get(self, request):
        try:
            days = max(1, min(int(request.query_params.get("period", "30")), 90))
        except (TypeError, ValueError):
            return Response({"detail": "period must be an integer between 1 and 90."}, status=400)

        # All dashboard reporting uses the same rolling interval. Dates are grouped
        # in the configured local timezone so the chart and totals share boundaries.
        since = timezone.now() - timedelta(days=days)
        local_tz = timezone.get_current_timezone()
        genuine_orders = Order.objects.filter(created_at__gte=since, is_demo_order=False)
        paid_orders = genuine_orders.filter(payment_status="paid")
        paid_order_count = paid_orders.count()
        revenue = paid_orders.aggregate(total=Sum("total"))["total"] or Decimal("0.00")
        order_count = genuine_orders.count()

        sales_series = []
        for row in paid_orders.annotate(day=TruncDate("created_at", tzinfo=local_tz)).values("day").annotate(
            revenue=Sum("total"), order_count=Count("id", distinct=True)
        ).order_by("day"):
            sales_series.append({
                "date": row["day"].isoformat(),
                "revenue": f"{row['revenue'] or Decimal('0.00'):.2f}",
                "order_count": row["order_count"],
            })

        category_rows = OrderItem.objects.filter(order__in=paid_orders).values(
            "product__category__name"
        ).annotate(revenue=Sum("line_total")).order_by("product__category__name")
        category_total = sum((row["revenue"] or Decimal("0.00") for row in category_rows), Decimal("0.00"))
        category_revenue = []
        for row in category_rows:
            amount = row["revenue"] or Decimal("0.00")
            category_revenue.append({
                "name": row["product__category__name"] or "Uncategorized",
                "revenue": str(amount),
                "percentage": float((amount * Decimal("100") / category_total).quantize(Decimal("0.01"))) if category_total else 0,
            })

        pending_payment = genuine_orders.filter(status="pending_payment").count()
        processing = genuine_orders.filter(status="processing").count()
        low_stock = ProductVariant.objects.filter(is_active=True, stock_quantity__gt=0, stock_quantity__lte=F("low_stock_threshold")).count()
        out_of_stock = ProductVariant.objects.filter(is_active=True, stock_quantity=0).count()
        recent = list(genuine_orders.values("id", "order_number", "full_name", "total", "status", "payment_status", "created_at")[:8])
        total_products = Product.objects.count()
        active_products = Product.objects.filter(is_active=True).count()
        return Response({
            "period": {"days": days, "since": since.isoformat(), "timezone": timezone.get_current_timezone_name()},
            "sales": {
                "revenue": str(revenue),
                "paid_order_count": paid_order_count,
                "order_count": order_count,
                "customer_count": CustomerProfile.objects.count(),
                "average_order_value": str((revenue / paid_order_count).quantize(Decimal("0.01")) if paid_order_count else Decimal("0.00")),
            },
            "products": {"total_products": total_products, "active_products": active_products, "inactive_products": total_products - active_products},
            "orders": {
                "pending_payment": pending_payment,
                "processing": processing,
                "action_required": pending_payment + processing,
            },
            "sales_series": sales_series,
            "category_revenue": category_revenue,
            "inventory": {"low_stock_count": low_stock, "out_of_stock_count": out_of_stock},
            "recent_orders": [{**item, "total": str(item["total"]), "created_at": item["created_at"].isoformat()} for item in recent],
            "store_health": {"database": "available", "source": "admin_api"},
        })
