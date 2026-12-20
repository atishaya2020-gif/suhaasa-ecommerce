import time
import uuid

from django.contrib.auth import get_user_model
from django.db import IntegrityError, OperationalError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from products.models import Product, ProductVariant

from .models import CartItem, GuestSession, WishlistItem
from .serializers import CartItemSerializer, WishlistItemSerializer

TOKEN_HEADER = "HTTP_X_SUHAASA_GUEST_TOKEN"
MERGE_RETRY_ATTEMPTS = 3
MERGE_RETRY_BACKOFF_SECONDS = 0.05


def _is_retryable_database_error(error):
    """Recognize PostgreSQL deadlocks/serialization failures through Django wrappers."""
    seen = set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if getattr(current, "sqlstate", None) in {"40P01", "40001"}:
            return True
        if getattr(current, "pgcode", None) in {"40P01", "40001"}:
            return True
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
    return False


def get_guest_session(request, create=True):
    if getattr(request, "user", None) is not None and request.user.is_authenticated:
        session = GuestSession.objects.filter(user=request.user).first()
        if session:
            return session
        if create:
            return get_or_create_user_session(request.user)
        return None
    raw_token = request.META.get(TOKEN_HEADER, "").strip()
    try:
        token = uuid.UUID(raw_token)
    except (ValueError, AttributeError):
        token = None

    if token:
        session = GuestSession.objects.filter(token=token).first()
        if session:
            return session

    if not create:
        return None
    return GuestSession.objects.create()


def _is_sqlite_lock_error(error):
    current = error
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        message = str(current).lower()
        if "database is locked" in message or "database table is locked" in message:
            return True
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
    return False


def get_or_create_user_session(user):
    """Create the user's one-to-one commerce session without SQLite lock amplification."""
    from django.db import connections, close_old_connections

    is_sqlite = connections["default"].vendor == "sqlite"
    attempts = 5 if is_sqlite else 1
    for attempt in range(attempts):
        try:
            session = GuestSession.objects.filter(user_id=user.pk).first()
            if session:
                return session
            if is_sqlite:
                # SQLite has database-wide write locks; wrapping the lookup and
                # insert in an explicit transaction turns harmless parallel
                # first-loads into immediate lock upgrades.
                return GuestSession.objects.create(user_id=user.pk)
            with transaction.atomic():
                locked_user = get_user_model().objects.select_for_update().get(pk=user.pk)
                session = GuestSession.objects.filter(user=locked_user).first()
                return session or GuestSession.objects.create(user=locked_user)
        except IntegrityError:
            session = GuestSession.objects.filter(user_id=user.pk).first()
            if session is not None:
                return session
            if attempt == attempts - 1:
                raise
        except OperationalError as error:
            if not is_sqlite or not _is_sqlite_lock_error(error) or attempt == attempts - 1:
                raise
            close_old_connections()
            time.sleep(0.05 * (attempt + 1))
    return GuestSession.objects.get(user_id=user.pk)


def _merge_guest_into_user_once(user, guest_token=None, return_details=False):
    merge_details = {"skipped": [], "merge_status": "no_guest_token"}

    def result(session):
        return (session, merge_details) if return_details else session

    if guest_token is None:
        return result(get_or_create_user_session(user))

    try:
        guest_uuid = uuid.UUID(guest_token)
    except (ValueError, AttributeError, TypeError):
        merge_details["merge_status"] = "invalid_guest_token"
        return result(get_or_create_user_session(user))

    from orders.models import Order

    with transaction.atomic():
        # Lock the user first, then both session rows by primary key. This is
        # the same order for concurrent logins, registrations, and direct
        # merge calls targeting the same authenticated cart.
        locked_user = get_user_model().objects.select_for_update().get(pk=user.pk)
        user_session = GuestSession.objects.select_for_update().filter(user=locked_user).first()
        supplied_session = GuestSession.objects.select_for_update().filter(token=guest_uuid).first()

        if not supplied_session:
            merge_details["merge_status"] = "guest_session_not_found"
            if not user_session:
                user_session = GuestSession.objects.create(user=locked_user)
            return result(user_session)
        if supplied_session.user_id is not None:
            merge_details["merge_status"] = "guest_session_already_authenticated"
            if supplied_session.user_id == locked_user.pk:
                return result(supplied_session)
            if not user_session:
                user_session = get_or_create_user_session(locked_user)
            return result(user_session)

        guest_session = supplied_session
        if user_session is None:
            has_cart = guest_session.cart_items.exists()
            has_wishlist = guest_session.wishlist_items.exists()
            guest_items = list(
                guest_session.cart_items.select_related("variant", "variant__product").order_by("variant_id", "pk")
            )
            variant_ids = sorted({item.variant_id for item in guest_items})
            locked_variants = {
                variant.pk: variant
                for variant in ProductVariant.objects.select_related("product").select_for_update().filter(
                    pk__in=variant_ids
                ).order_by("pk")
            }
            for guest_item in guest_items:
                variant = locked_variants.get(guest_item.variant_id)
                if not variant or not variant.is_active or not variant.product.is_active or variant.stock_quantity < 1:
                    merge_details["skipped"].append({
                        "variant_id": guest_item.variant_id,
                        "variant_name": guest_item.variant.name if variant else "Unavailable variant",
                        "quantity": guest_item.quantity,
                        "reason": "This item is no longer available.",
                    })
                    guest_item.delete()
                    continue
                if guest_item.quantity > variant.stock_quantity:
                    merge_details["skipped"].append({
                        "variant_id": variant.id,
                        "variant_name": variant.name,
                        "quantity": guest_item.quantity - variant.stock_quantity,
                        "reason": f"Only {variant.stock_quantity} units are available.",
                    })
                    guest_item.quantity = variant.stock_quantity
                    guest_item.save(update_fields=["quantity", "updated_at"])

            guest_session.user = locked_user
            guest_session.save(update_fields=["user", "updated_at"])
            Order.objects.filter(session=guest_session, user__isnull=True).update(user=locked_user)
            merge_details["merge_status"] = "guest_session_empty" if not (has_cart or has_wishlist) else "linked"
            if merge_details["skipped"]:
                merge_details["merge_status"] = "linked_with_skips"
            return result(guest_session)

        if guest_session.pk == user_session.pk:
            return result(user_session)

        has_cart = guest_session.cart_items.exists()
        has_wishlist = guest_session.wishlist_items.exists()
        guest_items = list(
            guest_session.cart_items.select_related("variant", "variant__product").order_by("variant_id", "pk")
        )
        variant_ids = sorted({item.variant_id for item in guest_items})
        # Match checkout's global order: target cart rows before variant rows.
        existing_items = {
            item.variant_id: item
            for item in user_session.cart_items.select_for_update().filter(variant_id__in=variant_ids).order_by("variant_id")
        }
        locked_variants = {
            variant.pk: variant
            for variant in ProductVariant.objects.select_related("product").select_for_update().filter(
                pk__in=variant_ids
            ).order_by("pk")
        }

        Order.objects.filter(session=guest_session, user__isnull=True).update(user=locked_user, session=user_session)
        for guest_item in guest_items:
            variant = locked_variants.get(guest_item.variant_id)
            if not variant or not variant.is_active or not variant.product.is_active or variant.stock_quantity < 1:
                merge_details["skipped"].append({
                    "variant_id": guest_item.variant_id,
                    "variant_name": guest_item.variant.name if variant else "Unavailable variant",
                    "quantity": guest_item.quantity,
                    "reason": "This item is no longer available.",
                })
                continue

            item = existing_items.get(guest_item.variant_id)
            existing_quantity = item.quantity if item else 0
            requested_quantity = existing_quantity + guest_item.quantity
            merged_quantity = min(requested_quantity, variant.stock_quantity)
            if merged_quantity < requested_quantity:
                merge_details["skipped"].append({
                    "variant_id": variant.id,
                    "variant_name": variant.name,
                    "quantity": requested_quantity - merged_quantity,
                    "reason": f"Only {variant.stock_quantity} units are available.",
                })
            if item:
                item.quantity = merged_quantity
                item.save(update_fields=["quantity", "updated_at"])
            else:
                CartItem.objects.create(session=user_session, variant=variant, quantity=merged_quantity)

        for guest_item in guest_session.wishlist_items.select_for_update().order_by("product_id"):
            WishlistItem.objects.get_or_create(session=user_session, product=guest_item.product)
        guest_session.delete()
        merge_details["merge_status"] = "merged" if (has_cart or has_wishlist) else "guest_session_empty"
        if merge_details["skipped"]:
            merge_details["merge_status"] = "merged_with_skips"

    return result(user_session)


def merge_guest_into_user(user, guest_token=None, return_details=False):
    for attempt in range(MERGE_RETRY_ATTEMPTS):
        try:
            return _merge_guest_into_user_once(user, guest_token, return_details)
        except OperationalError as error:
            if not _is_retryable_database_error(error) or attempt == MERGE_RETRY_ATTEMPTS - 1:
                raise
            time.sleep(MERGE_RETRY_BACKOFF_SECONDS * (attempt + 1))


def session_payload(session):
    cart_items = session.cart_items.select_related("variant__product").prefetch_related("variant__product__images")
    wishlist_items = session.wishlist_items.select_related("product", "product__category").prefetch_related("product__images", "product__variants")
    cart_data = CartItemSerializer(cart_items, many=True).data
    wishlist_data = WishlistItemSerializer(wishlist_items, many=True).data
    subtotal = sum(item["line_total"] for item in cart_data)
    quantity = sum(item["quantity"] for item in cart_data)
    return {
        "token": str(session.token),
        "cart": cart_data,
        "cart_count": quantity,
        "subtotal": subtotal,
        "wishlist": wishlist_data,
        "wishlist_product_ids": [item["product"]["id"] for item in wishlist_data],
    }


class CommerceStateAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        session = get_guest_session(request)
        return Response(session_payload(session))


class CartItemsAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        session = get_guest_session(request)
        variant_id = request.data.get("variant_id")
        quantity = request.data.get("quantity", 1)
        try:
            variant_id = int(variant_id)
            quantity = int(quantity)
        except (TypeError, ValueError):
            return Response({"detail": "variant_id and quantity must be integers."}, status=status.HTTP_400_BAD_REQUEST)
        if quantity < 1:
            return Response({"detail": "quantity must be at least 1."}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            session = GuestSession.objects.select_for_update().get(pk=session.pk)
            # Keep cart-row acquisition ahead of the variant lock, matching
            # checkout and merge. The session lock serializes first-time row
            # creation for this authenticated or guest cart.
            item = CartItem.objects.select_for_update().filter(
                session=session, variant_id=variant_id
            ).first()
            variant = get_object_or_404(
                ProductVariant.objects.select_related("product").select_for_update(),
                pk=variant_id,
                is_active=True,
                product__is_active=True,
            )
            if not variant.is_active or not variant.product.is_active:
                return Response({"detail": "This item is no longer available."}, status=status.HTTP_409_CONFLICT)
            created = item is None
            if created:
                item = CartItem(session=session, variant=variant)
            # Add-to-bag is an explicit user action. If the exact same request is
            # retried while the previous request is still being processed, the
            # frontend lock prevents a duplicate submission. Once an item exists,
            # subsequent intentional Add-to-bag actions add the selected quantity.
            new_quantity = quantity if created else item.quantity + quantity
            if new_quantity > variant.stock_quantity:
                return Response({"detail": f"Only {variant.stock_quantity} units are available for {variant.name}."}, status=status.HTTP_409_CONFLICT)
            item.quantity = new_quantity
            if created:
                item.save()
            else:
                item.save(update_fields=["quantity", "updated_at"])
        return Response(session_payload(session), status=status.HTTP_200_OK)

    def patch(self, request, item_id):
        session = get_guest_session(request, create=False)
        if not session:
            return Response({"detail": "Cart session not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            quantity = int(request.data.get("quantity"))
        except (TypeError, ValueError):
            return Response({"detail": "quantity must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            session = GuestSession.objects.select_for_update().get(pk=session.pk)
            item = get_object_or_404(
                CartItem.objects.select_for_update().select_related("variant"), pk=item_id, session=session
            )
            variant = ProductVariant.objects.select_for_update().get(pk=item.variant_id)
            if quantity < 1:
                item.delete()
            elif quantity > variant.stock_quantity:
                return Response({"detail": f"Only {variant.stock_quantity} units are available."}, status=status.HTTP_409_CONFLICT)
            else:
                item.quantity = quantity
                item.save(update_fields=["quantity", "updated_at"])
        return Response(session_payload(session))

    def delete(self, request, item_id):
        session = get_guest_session(request, create=False)
        if not session:
            return Response({"detail": "Cart session not found."}, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            session = GuestSession.objects.select_for_update().get(pk=session.pk)
            CartItem.objects.select_for_update().filter(pk=item_id, session=session).delete()
        return Response(session_payload(session))


class WishlistItemsAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        session = get_guest_session(request)
        product_id = request.data.get("product_id")
        try:
            product_id = int(product_id)
        except (TypeError, ValueError):
            return Response({"detail": "product_id must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        product = get_object_or_404(Product, pk=product_id, is_active=True)
        with transaction.atomic():
            session = GuestSession.objects.select_for_update().get(pk=session.pk)
            product = Product.objects.select_for_update().get(pk=product.pk)
            if not product.is_active:
                return Response({"detail": "This product is no longer available."}, status=status.HTTP_409_CONFLICT)
            WishlistItem.objects.select_for_update().get_or_create(session=session, product=product)
        return Response(session_payload(session))

    def delete(self, request, product_id):
        session = get_guest_session(request, create=False)
        if not session:
            return Response({"detail": "Wishlist session not found."}, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            session = GuestSession.objects.select_for_update().get(pk=session.pk)
            WishlistItem.objects.select_for_update().filter(session=session, product_id=product_id).delete()
        return Response(session_payload(session))
