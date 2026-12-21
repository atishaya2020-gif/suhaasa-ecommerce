from datetime import timedelta
from decimal import Decimal
import hashlib
import json

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db import IntegrityError, transaction, connection
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.core.files.storage import default_storage
from django.core.exceptions import ValidationError as DjangoValidationError
import logging
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import generics, pagination
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.views import APIView
from rest_framework.filters import OrderingFilter, SearchFilter

from accounts.models import CustomerProfile
from analytics.models import PageView
from analytics.reporting import build_report
from orders.models import Order, OrderItem
from products.models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant
from products.services import adjust_inventory
from products.serializers import ProductImageSerializer
from django.core.exceptions import ValidationError

from .permissions import IsAdminOwner, IsStaffAdmin
from .serializers import (
    AdminCategorySerializer, AdminIdentitySerializer, AdminImageEditSerializer, AdminImageUploadSerializer,
    AdminInventoryAdjustmentSerializer, AdminOrderDetailSerializer, AdminOrderListSerializer, AdminProductCreateSerializer, AdminProductEditSerializer,
    AdminProductEditRepresentationSerializer, AdminProductSerializer, AdminVariantEditSerializer, AdminVariantSerializer,
    AdminNewVariantSerializer,
)


User = get_user_model()
logger = logging.getLogger(__name__)


def _delete_stored_file(name):
    if name and default_storage.exists(name):
        default_storage.delete(name)


def _delete_stored_file_if_unreferenced(name):
    """Remove an uploaded file after commit, without turning a DB success into a 500.

    ProductImage rows can legitimately share a stored file name.  The reference
    check therefore happens after commit, and storage cleanup is best effort:
    a later orphan cleanup can safely retry an unavailable storage operation.
    """
    if not name or ProductImage.objects.filter(image=name).exists():
        return
    try:
        _delete_stored_file(name)
    except Exception:
        logger.warning("Could not remove unreferenced product image", extra={"stored_name": name}, exc_info=True)


# The endpoint defaults to the conservative Media Library policy.  The product
# editor explicitly opts into zero-image deletion because draft/unpublished
# products are allowed to be saved without media.
PRODUCT_IMAGE_DELETE_POLICY_EDITOR = "product_editor"
PRODUCT_IMAGE_DELETE_POLICY_MEDIA_LIBRARY = "media_library"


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
            # Settings are a separate, non-secret capability; never infer it from
            # the unrelated ability to edit users.
            "settings_manage": request.user.has_perm("store_settings.change_storesetting"),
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
        token = get_token(request)
        response = Response({"csrfToken": token})
        response.set_cookie(
            "csrftoken",
            token,
            secure=settings.CSRF_COOKIE_SECURE,
            httponly=False,  # CSRF token must be readable by frontend JS to send in X-CSRFToken header
            samesite=settings.CSRF_COOKIE_SAMESITE,
        )
        return response


class AdminLogoutAPIView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(csrf_protect)
    def post(self, request):
        logout(request)
        return Response({"authenticated": False})


class AdminCategoryListAPIView(generics.ListCreateAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_category"
    serializer_class = AdminCategorySerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name", "slug", "description"]
    ordering_fields = ["name", "sort_order", "id"]
    ordering = ["sort_order", "name"]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        queryset = Category.objects.annotate(product_count=Count("products"))
        active = self.request.query_params.get("active")
        if active in {"true", "false"}:
            queryset = queryset.filter(is_active=active == "true")
        return queryset

    def get_permissions(self):
        self.required_permission = "products.add_category" if self.request.method == "POST" else "products.view_category"
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save()


class AdminCategoryDetailAPIView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsStaffAdmin]
    serializer_class = AdminCategorySerializer
    queryset = Category.objects.annotate(product_count=Count("products"))
    lookup_field = "pk"
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_permissions(self):
        self.required_permission = "products.change_category" if self.request.method in {"PATCH", "PUT"} else "products.view_category"
        return super().get_permissions()

    def update(self, request, *args, **kwargs):
        try:
            return super().update(request, *args, **kwargs)
        except DRFValidationError:
            raise
        except Exception:
            logger.exception("Admin category update failed", extra={"owner": request.user.username})
            return Response({"detail": "Category could not be updated. No changes were saved."}, status=500)

    def perform_update(self, serializer):
        previous = self.get_object()
        old_name = previous.image.name if previous.image else ""
        try:
            with transaction.atomic():
                updated = serializer.save()
                new_name = updated.image.name if updated.image else ""
                if old_name and old_name != new_name:
                    transaction.on_commit(lambda: _delete_stored_file(old_name))
        except Exception:
            new_name = getattr(getattr(serializer, "instance", None), "image", None)
            new_name = getattr(new_name, "name", "")
            if new_name and new_name != old_name:
                _delete_stored_file(new_name)
            raise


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


def _edit_product_queryset():
    return Product.objects.select_related("category").prefetch_related("variants", "images")


class AdminProductDetailAPIView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_product"

    def get_permissions(self):
        self.required_permission = "products.change_product" if self.request.method == "PATCH" else "products.view_product"
        return super().get_permissions()
    serializer_class = AdminProductSerializer
    lookup_field = "slug"
    queryset = Product.objects.select_related("category").prefetch_related("images").annotate(
        variant_count=Count("variants", distinct=True),
        stock_quantity=Sum("variants__stock_quantity", filter=Q(variants__is_active=True)),
    )

    def put(self, request, *args, **kwargs):
        return Response({"detail": "Full product replacement is not supported; use PATCH with the immutable product identity."}, status=405)

    def patch(self, request, *args, **kwargs):
        try:
            product = _edit_product_queryset().get(slug=kwargs["slug"])
        except Product.DoesNotExist:
            return Response({"detail": "Product not found."}, status=404)
        expected = request.data.get("updated_at") or request.headers.get("If-Unmodified-Since")
        expected_version = None
        if expected not in (None, ""):
            expected_version = parse_datetime(str(expected))
            if expected_version is None:
                return Response(
                    {"detail": "updated_at must be a valid timestamp.", "code": "invalid_product_version"},
                    status=400,
                )
        if expected_version is not None and expected_version != product.updated_at:
            return Response({"detail": "This product changed after the form was loaded.", "code": "stale_product"}, status=409)
        serializer = AdminProductEditSerializer(product, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                locked = Product.objects.select_for_update().get(pk=product.pk)
                if expected_version is not None and expected_version != locked.updated_at:
                    return Response({"detail": "This product changed after the form was loaded.", "code": "stale_product"}, status=409)
                serializer.instance = locked
                serializer.save()
        except IntegrityError:
            return Response({"detail": "The product could not be saved because a unique value is already in use."}, status=409)
        return Response(AdminProductEditRepresentationSerializer(_edit_product_queryset().get(pk=product.pk), context={"request": request}).data)


class AdminProductEditAPIView(generics.RetrieveAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_product"
    lookup_field = "slug"
    queryset = _edit_product_queryset()

    def get_serializer_class(self):
        return AdminProductEditRepresentationSerializer


class AdminProductVariantCreateAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.add_productvariant"

    def post(self, request, slug):
        product = _edit_product_queryset().filter(slug=slug).first()
        if not product:
            return Response({"detail": "Product not found."}, status=404)
        idempotency_key = str(request.headers.get("Idempotency-Key", "")).strip()
        if not idempotency_key or len(idempotency_key) > 128:
            return Response({"detail": "A valid Idempotency-Key header is required."}, status=400)
        fingerprint_payload = {key: request.data.get(key) for key in ("name", "sku", "stock_quantity", "low_stock_threshold", "is_active")}
        fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True, default=str).encode()).hexdigest()
        existing = ProductVariant.objects.filter(creation_idempotency_key=idempotency_key).first()
        if existing:
            if existing.product_id != product.id or existing.creation_fingerprint != fingerprint:
                return Response({"detail": "This Idempotency-Key was already used with different variant data."}, status=409)
            return Response(AdminVariantSerializer(existing, context={"request": request}).data, status=200)
        serializer = AdminNewVariantSerializer(data=request.data, context={"product": product})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                initial_stock = serializer.validated_data.pop("stock_quantity", 0)
                variant = serializer.save(product=product, stock_quantity=0, creation_idempotency_key=idempotency_key, creation_fingerprint=fingerprint)
                if initial_stock:
                    adjust_inventory(
                        variant_id=variant.id,
                        quantity_change=initial_stock,
                        reason="restock",
                        note="Initial stock",
                        adjusted_by=request.user,
                    )
        except IntegrityError:
            existing = ProductVariant.objects.filter(creation_idempotency_key=idempotency_key).first()
            if existing and existing.product_id == product.id and existing.creation_fingerprint == fingerprint:
                return Response(AdminVariantSerializer(existing, context={"request": request}).data, status=200)
            return Response({"detail": "The variant SKU is already in use or the idempotency key conflicts with another request."}, status=409)
        return Response(AdminVariantSerializer(variant, context={"request": request}).data, status=201)


class AdminProductVariantDetailAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.change_productvariant"

    def _get(self, slug, variant_id):
        return ProductVariant.objects.select_related("product").filter(product__slug=slug, pk=variant_id).first()

    def patch(self, request, slug, variant_id):
        variant = self._get(slug, variant_id)
        if not variant:
            return Response({"detail": "Variant not found."}, status=404)
        serializer = AdminVariantEditSerializer(variant, data=request.data, partial=True, context={"product": variant.product})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                variant = ProductVariant.objects.select_for_update().get(pk=variant.pk)
                serializer.instance = variant
                serializer.save()
        except IntegrityError:
            return Response({"detail": "The variant could not be saved because a unique value is already in use."}, status=409)
        return Response(AdminVariantSerializer(variant, context={"request": request}).data)


class AdminProductVariantActivationAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.change_productvariant"

    def post(self, request, slug, variant_id, active):
        if active not in {"activate", "deactivate"}:
            return Response({"detail": "Activation action must be activate or deactivate."}, status=400)
        variant = ProductVariant.objects.filter(product__slug=slug, pk=variant_id).first()
        if not variant:
            return Response({"detail": "Variant not found."}, status=404)
        variant.is_active = active == "activate"
        variant.save(update_fields=["is_active"])
        return Response(AdminVariantSerializer(variant, context={"request": request}).data)


class AdminProductInventoryAdjustmentAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.add_inventoryadjustment"

    def post(self, request, slug):
        variant_id = request.data.get("variant_id")
        variant = ProductVariant.objects.filter(product__slug=slug, pk=variant_id).first()
        if not variant:
            return Response({"detail": "Product variant not found."}, status=404)
        try:
            quantity_change = int(request.data.get("quantity_change"))
        except (TypeError, ValueError):
            return Response({"detail": "quantity_change must be an integer."}, status=400)
        reason = request.data.get("reason")
        note = str(request.data.get("note", "")).strip()
        try:
            adjusted, adjustment = adjust_inventory(variant_id=variant.id, quantity_change=quantity_change, reason=reason, note=note, adjusted_by=request.user)
        except ValidationError as exc:
            message = exc.messages[0] if exc.messages else "Invalid inventory adjustment."
            if "negative" in message.lower():
                return Response({"detail": message}, status=409)
            return Response({"detail": message}, status=400)
        return Response({"variant": AdminVariantSerializer(adjusted, context={"request": request}).data, "adjustment": AdminInventoryAdjustmentSerializer(adjustment, context={"request": request}).data}, status=201)


class AdminProductImageListAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_productimage"

    def get_permissions(self):
        self.required_permission = "products.add_productimage" if self.request.method == "POST" else "products.view_productimage"
        return super().get_permissions()

    def _product(self, slug):
        return Product.objects.filter(slug=slug).first()

    def get(self, request, slug):
        product = self._product(slug)
        if not product:
            return Response({"detail": "Product not found."}, status=404)
        images = product.images.order_by("sort_order", "id")
        return Response(ProductImageSerializer(images, many=True, context={"request": request}).data)

    def post(self, request, slug):
        product = Product.objects.filter(slug=slug).first()
        if not product:
            return Response({"detail": "Product not found."}, status=404)
        serializer = AdminImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        stored_name = None
        try:
            with transaction.atomic():
                product = Product.objects.select_for_update().get(pk=product.pk)
                image = ProductImage.objects.create(product=product, image=data["image"], alt_text=data.get("alt_text", product.name), sort_order=data.get("sort_order", product.images.count()), is_primary=data.get("is_primary", False))
                stored_name = image.image.name if image.image else None
                if image.is_primary:
                    product.images.exclude(pk=image.pk).update(is_primary=False)
        except Exception:
            if stored_name:
                _delete_stored_file(stored_name)
            raise
        return Response(ProductImageSerializer(product.images.order_by("sort_order", "id"), many=True, context={"request": request}).data, status=201)


class AdminProductImageDetailAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.change_productimage"

    def _get(self, slug, image_id):
        return ProductImage.objects.filter(product__slug=slug, pk=image_id).first()

    def patch(self, request, slug, image_id):
        image = self._get(slug, image_id)
        if not image:
            return Response({"detail": "Image not found."}, status=404)
        serializer = AdminImageEditSerializer(image, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ProductImageSerializer(image, context={"request": request}).data)

    def delete(self, request, slug, image_id):
        image = self._get(slug, image_id)
        if not image:
            return Response({"detail": "Image not found."}, status=404)
        # The product-editor contract is the backwards-compatible default and
        # permits zero images. Media Library callers opt into the stricter
        # active-product invariant explicitly.
        policy = request.headers.get("X-Product-Image-Delete-Policy", PRODUCT_IMAGE_DELETE_POLICY_EDITOR)
        if policy not in {PRODUCT_IMAGE_DELETE_POLICY_EDITOR, PRODUCT_IMAGE_DELETE_POLICY_MEDIA_LIBRARY}:
            return Response(
                {"detail": "X-Product-Image-Delete-Policy must be product_editor or media_library.", "code": "invalid_image_delete_policy"},
                status=400,
            )
        was_primary = image.is_primary
        image_name = image.image.name if image.image else None
        product = image.product
        with transaction.atomic():
            locked_product = Product.objects.select_for_update().get(pk=product.pk)
            image = ProductImage.objects.select_for_update().get(pk=image.pk, product=locked_product)
            was_primary = image.is_primary
            remaining_count = locked_product.images.exclude(pk=image.pk).count()
            # Media Library is the conservative operational surface. The
            # product editor explicitly opts into the approved zero-image policy.
            if (policy == PRODUCT_IMAGE_DELETE_POLICY_MEDIA_LIBRARY and
                    locked_product.is_active and remaining_count == 0):
                return Response(
                    {"detail": "Cannot delete the only image for an active product from Media Library.", "code": "media_last_active_product_image"},
                    status=409,
                )
            image.delete()
            if was_primary:
                replacement = locked_product.images.order_by("sort_order", "id").first()
                if replacement:
                    replacement.is_primary = True
                    replacement.save(update_fields=["is_primary"])
            if image_name:
                transaction.on_commit(lambda: _delete_stored_file_if_unreferenced(image_name))
        return Response(status=204)


class AdminProductImagePrimaryAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.change_productimage"

    def post(self, request, slug, image_id):
        image = ProductImage.objects.filter(product__slug=slug, pk=image_id).first()
        if not image:
            return Response({"detail": "Image not found."}, status=404)
        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=image.product_id)
            image = ProductImage.objects.select_for_update().get(pk=image.pk, product=product)
            product.images.update(is_primary=False)
            image.is_primary = True
            image.save(update_fields=["is_primary"])
        return Response(ProductImageSerializer(product.images.order_by("sort_order", "id"), many=True, context={"request": request}).data)


class AdminProductImageOrderAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.change_productimage"

    def patch(self, request, slug):
        product = Product.objects.filter(slug=slug).first()
        if not product:
            return Response({"detail": "Product not found."}, status=404)
        ids = request.data.get("image_ids", [])
        if not isinstance(ids, list) or len(ids) != len(set(ids)):
            return Response({"detail": "image_ids must contain every product image exactly once.", "code": "invalid_image_order"}, status=400)
        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=product.pk)
            current_ids = set(product.images.values_list("id", flat=True))
            if set(ids) != current_ids:
                return Response({"detail": "image_ids must contain every product image exactly once.", "code": "invalid_image_order"}, status=400)
            for index, image_id in enumerate(ids):
                ProductImage.objects.filter(pk=image_id, product=product).update(sort_order=index)
        return Response(ProductImageSerializer(product.images.order_by("sort_order", "id"), many=True, context={"request": request}).data)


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


class AdminOrderDetailAPIView(generics.RetrieveAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "orders.view_order"
    serializer_class = AdminOrderDetailSerializer
    lookup_field = "order_number"
    queryset = Order.objects.prefetch_related("items", "status_history")


class AdminOrderStatusAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "orders.change_order"

    def post(self, request, order_number):
        new_status = str(request.data.get("status", "")).strip()
        expected_status = request.data.get("expected_status")
        note = str(request.data.get("note", "")).strip()
        if not new_status:
            return Response({"detail": "status is required."}, status=400)
        if len(note) > 500:
            return Response({"detail": "note must be 500 characters or fewer."}, status=400)
        order = Order.objects.filter(order_number=order_number).first()
        if not order:
            return Response({"detail": "Order not found."}, status=404)
        from orders.services import transition_order_status
        try:
            updated = transition_order_status(
                order, new_status, changed_by=request.user, note=note,
                expected_status=expected_status,
            )
        except DjangoValidationError as exc:
            code = getattr(exc, "code", None) or "invalid_transition"
            return Response({"detail": str(exc), "code": code}, status=409)
        return Response(AdminOrderDetailSerializer(updated).data)


class AdminGlobalSearchAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "products.view_product"

    def get(self, request):
        query = str(request.query_params.get("q", "")).strip()
        if not query or len(query) > 100:
            return Response({"detail": "q must contain 1 to 100 characters."}, status=400)
        try:
            limit = min(max(int(request.query_params.get("limit", 10)), 1), 25)
        except (TypeError, ValueError):
            return Response({"detail": "limit must be an integer between 1 and 25."}, status=400)
        results = []
        if request.user.has_perm("products.view_product") or request.user.is_superuser:
            for product in Product.objects.filter(Q(name__icontains=query) | Q(sku__icontains=query)).order_by("name")[:limit]:
                results.append({"type": "product", "id": product.pk, "label": product.name, "sku": product.sku, "link": f"/products/{product.slug}"})
        if request.user.has_perm("products.view_productvariant") or request.user.is_superuser:
            for variant in ProductVariant.objects.filter(Q(name__icontains=query) | Q(sku__icontains=query)).select_related("product").order_by("name")[:limit]:
                results.append({"type": "variant", "id": variant.pk, "label": f"{variant.product.name} — {variant.name}", "sku": variant.sku, "link": f"/products/{variant.product.slug}/edit"})
        if request.user.has_perm("orders.view_order") or request.user.is_superuser:
            for order in Order.objects.filter(Q(order_number__icontains=query) | Q(full_name__icontains=query) | Q(email__icontains=query)).order_by("-created_at")[:limit]:
                results.append({"type": "order", "id": order.pk, "label": order.order_number, "email": order.email, "link": "/orders"})
        if request.user.has_perm("accounts.view_customerprofile") or request.user.is_superuser:
            for customer in User.objects.filter(Q(username__icontains=query) | Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query)).order_by("username")[:limit]:
                results.append({"type": "customer", "id": customer.pk, "label": customer.get_full_name() or customer.username, "email": customer.email, "link": f"/customers/{customer.pk}"})
        return Response({"query": query, "results": results[:limit * 4]})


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


class AdminCustomerListAPIView(generics.ListAPIView):
    """Owner-only customer directory with an intentionally safe projection."""
    permission_classes = [IsStaffAdmin]
    required_permission = "accounts.view_customerprofile"
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["username", "email", "first_name", "last_name", "customer_profile__phone"]
    ordering_fields = ["date_joined", "username", "email"]
    ordering = ["-date_joined", "-id"]

    def get_queryset(self):
        return User.objects.filter(is_staff=False, is_superuser=False).select_related("customer_profile").annotate(
            order_count=Count("orders", filter=Q(orders__is_demo_order=False), distinct=True),
            paid_order_total=Sum("orders__total", filter=Q(orders__is_demo_order=False, orders__payment_status="paid", orders__status__in=["placed", "processing", "shipped", "delivered"])),
        )

    @staticmethod
    def _safe_customer(user):
        return {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "display_name": user.get_full_name() or user.username,
            "date_joined": user.date_joined.isoformat() if user.date_joined else None,
            "phone": getattr(getattr(user, "customer_profile", None), "phone", ""),
            "is_active": user.is_active,
            "order_count": getattr(user, "order_count", 0),
            "paid_total": str(getattr(user, "paid_order_total", None) or Decimal("0.00")),
        }

    def get(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        rows = [self._safe_customer(user) for user in (page if page is not None else queryset)]
        return self.get_paginated_response(rows) if page is not None else Response(rows)


class AdminCustomerDetailAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "accounts.view_customerprofile"

    def get(self, request, pk):
        user = User.objects.filter(pk=pk, is_staff=False, is_superuser=False).first()
        if not user:
            return Response({"detail": "Customer not found."}, status=404)
        orders = Order.objects.filter(user=user, is_demo_order=False).prefetch_related("items", "status_history").order_by("-created_at")
        safe_orders = [{
            "id": order.id, "order_number": order.order_number, "status": order.status,
            "payment_status": order.payment_status, "subtotal": str(order.subtotal),
            "shipping_amount": str(order.shipping_amount), "total": str(order.total),
            "created_at": order.created_at.isoformat(),
            "items": [{"product_name": item.product_name, "product_sku": item.product_sku, "variant_name": item.variant_name, "quantity": item.quantity, "unit_price": str(item.unit_price), "line_total": str(item.line_total)} for item in order.items.all()],
            "status_history": [{"previous_status": h.previous_status, "new_status": h.new_status, "note": h.note, "created_at": h.created_at.isoformat()} for h in order.status_history.all()],
        } for order in orders]
        return Response({"customer": AdminCustomerListAPIView._safe_customer(user), "orders": safe_orders, "order_count": len(safe_orders), "totals": {"gross": str(sum((Decimal(o["subtotal"]) + Decimal(o["shipping_amount"]) for o in safe_orders), Decimal("0.00"))), "paid": str(sum((Decimal(o["total"]) for o in safe_orders if o["payment_status"] == "paid"), Decimal("0.00"))), "net": str(sum((Decimal(o["total"]) for o in safe_orders if o["payment_status"] == "paid" and o["status"] != "cancelled"), Decimal("0.00")))}})


class AdminDashboardAPIView(APIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "analytics.view_pageview"

    @staticmethod
    def _store_health():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            return {"database": "available", "source": "readiness", "secrets_exposed": False}
        except Exception:
            logger.exception("Admin dashboard readiness probe failed")
            return {"database": "unavailable", "source": "readiness", "secrets_exposed": False}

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
        # Cancelled and refunded orders are not earned revenue. Keep the legacy
        # `revenue` key as the authoritative net amount for existing clients.
        paid_orders = genuine_orders.filter(payment_status="paid").exclude(status="cancelled")
        gross_orders = genuine_orders.exclude(status="cancelled")
        paid_order_count = paid_orders.count()
        gross = gross_orders.aggregate(total=Sum("total"))["total"] or Decimal("0.00")
        revenue = paid_orders.exclude(payment_status="refunded").aggregate(total=Sum("total"))["total"] or Decimal("0.00")
        refunded = genuine_orders.filter(payment_status="refunded").aggregate(total=Sum("total"))["total"] or Decimal("0.00")
        order_count = genuine_orders.count()

        aggregated_sales = {
            row["day"]: row
            for row in paid_orders.annotate(day=TruncDate("created_at", tzinfo=local_tz)).values("day").annotate(
                revenue=Sum("total"), order_count=Count("id", distinct=True)
            )
        }
        local_end = timezone.localtime(timezone.now(), local_tz).date()
        local_start = local_end - timedelta(days=days - 1)
        sales_series = []
        for offset in range(days):
            day = local_start + timedelta(days=offset)
            row = aggregated_sales.get(day, {})
            sales_series.append({
                "date": day.isoformat(),
                "revenue": f"{row.get('revenue') or Decimal('0.00'):.2f}",
                "order_count": row.get("order_count", 0),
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
        recent = list(genuine_orders.filter(status__in=["pending_payment", "placed", "processing"]).order_by("-created_at").values("id", "order_number", "full_name", "total", "status", "payment_status", "created_at")[:8])
        total_products = Product.objects.count()
        active_products = Product.objects.filter(is_active=True).count()
        report = build_report(days)
        return Response({
            **report,
            "period": {"days": days, "since": since.isoformat(), "timezone": timezone.get_current_timezone_name()},
            "sales": {
                "revenue": str(revenue),
                "gross": str(gross),
                "paid": str(paid_orders.aggregate(total=Sum("total"))["total"] or Decimal("0.00")),
                "net": str(revenue),
                "refunded": str(refunded),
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
            "store_health": self._store_health(),
        })
