from decimal import Decimal
import hashlib
import json

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commerce.views import get_guest_session, session_payload
from products.models import InventoryAdjustment, ProductVariant

from .models import Order, OrderItem, OrderStatusHistory
from .serializers import OrderSerializer
from .services import _transition_locked_order
from marketing.models import OrderDiscountSnapshot, PromotionRedemption
from marketing.services import validate_promotion


FREE_SHIPPING_THRESHOLD = Decimal("1499.00")
STANDARD_SHIPPING = Decimal("99.00")
EXPRESS_SHIPPING = Decimal("149.00")


def _validate_payload(request):
    required = ["name", "email", "phone", "address", "city", "state", "pincode", "shipping_method"]
    missing = [key for key in required if not str(request.data.get(key, "")).strip()]
    if missing:
        return None, {"detail": f"Missing required fields: {', '.join(missing)}."}
    method = str(request.data.get("shipping_method", "")).strip().lower()
    if method not in {"standard", "express"}:
        return None, {"detail": "shipping_method must be standard or express."}
    return method, None


def _checkout_key(request):
    return str(request.META.get("HTTP_IDEMPOTENCY_KEY", "")).strip()


def _cart_fingerprint(cart_items):
    payload = sorted((item.variant_id, item.quantity) for item in cart_items)
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def _checkout_matches(order, request, shipping_method, cart_fingerprint):
    return all([
        order.email == str(request.data["email"]).strip().lower(),
        order.full_name == str(request.data["name"]).strip(),
        order.phone == str(request.data["phone"]).strip(),
        order.address_line1 == str(request.data["address"]).strip(),
        order.address_line2 == str(request.data.get("address_line2", "")).strip(),
        order.city == str(request.data["city"]).strip(),
        order.state == str(request.data["state"]).strip(),
        order.pincode == str(request.data["pincode"]).strip(),
        order.shipping_method == shipping_method,
        (getattr(getattr(order, "discount_snapshot", None), "code", "") or "")
        == str(request.data.get("coupon_code", request.data.get("coupon", "")) or "").strip().upper(),
        order.checkout_cart_fingerprint == cart_fingerprint,
    ])


class CreateOrderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if getattr(settings, "SVAASA_DEMO_MODE", False):
            return self._create_demo_order(request)

        return self._create_order(request, is_demo_order=False)

    def _create_demo_order(self, request):
        order = self._create_order(request, is_demo_order=True)
        return order

    def _create_order(self, request, *, is_demo_order):
        shipping_method, error = _validate_payload(request)
        if error:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)

        checkout_key = _checkout_key(request)
        if len(checkout_key) > 128:
            return Response({"detail": "Idempotency-Key is too long."}, status=status.HTTP_400_BAD_REQUEST)

        session = get_guest_session(request)
        cart_items = list(session.cart_items.select_related("variant__product").all())
        if not cart_items:
            return Response({"detail": "Your cart is empty."}, status=status.HTTP_400_BAD_REQUEST)
        if not checkout_key:
            return Response({"detail": "Idempotency-Key header is required."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            cart_fingerprint = _cart_fingerprint(cart_items)
            # Merge locks the authenticated user before cart rows. Acquire the
            # same lock here so checkout and merge cannot cycle on cart rows.
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            existing_order = Order.objects.select_for_update().filter(
                user=request.user,
                checkout_idempotency_key=checkout_key,
            ).first()
            if existing_order:
                if not _checkout_matches(existing_order, request, shipping_method, cart_fingerprint):
                    return Response(
                        {"detail": "This Idempotency-Key was already used with different checkout details."},
                        status=status.HTTP_409_CONFLICT,
                    )
                return Response(OrderSerializer(existing_order).data, status=status.HTTP_200_OK)

            # Lock cart rows and variants in deterministic primary-key order. The
            # checkout calculations below retain the cart's original order, while
            # concurrent checkouts acquire shared variant locks consistently.
            cart_item_ids = [cart_item.pk for cart_item in cart_items]
            locked_cart_items = {
                item.pk: item
                for item in session.cart_items.select_related("variant__product")
                .select_for_update()
                .filter(pk__in=cart_item_ids)
                .order_by("pk")
            }
            variant_ids = sorted(item.variant_id for item in locked_cart_items.values())
            locked_variants = {
                variant.pk: variant
                for variant in ProductVariant.objects.select_related("product")
                .select_for_update()
                .filter(pk__in=variant_ids)
                .order_by("pk")
            }

            locked_items = []
            subtotal = Decimal("0.00")
            for cart_item in cart_items:
                locked_cart_item = locked_cart_items.get(cart_item.pk)
                if not locked_cart_item:
                    return Response({"detail": "Your cart changed while checkout was starting."}, status=status.HTTP_409_CONFLICT)
                variant = locked_variants[locked_cart_item.variant_id]

                if not variant.is_active or not variant.product.is_active:
                    return Response({"detail": f"{variant.product.name} is no longer available."}, status=status.HTTP_409_CONFLICT)

                if locked_cart_item.quantity > variant.stock_quantity:
                    return Response({"detail": f"Only {variant.stock_quantity} units are available for {variant.name}."}, status=status.HTTP_409_CONFLICT)

                line_total = variant.product.price * locked_cart_item.quantity
                subtotal += line_total
                locked_items.append((locked_cart_item, variant, line_total))

            shipping_amount = (
                EXPRESS_SHIPPING
                if shipping_method == "express"
                else (Decimal("0.00") if subtotal >= FREE_SHIPPING_THRESHOLD else STANDARD_SHIPPING)
            )
            promotion = discount = None
            coupon_code = request.data.get("coupon_code", request.data.get("coupon", ""))
            if coupon_code:
                promotion, discount, coupon_error = validate_promotion(coupon_code, subtotal, lock=True)
                if coupon_error:
                    return Response({"detail": coupon_error}, status=status.HTTP_400_BAD_REQUEST)

            order = Order.objects.create(
                user=request.user,
                session=session,
                checkout_idempotency_key=checkout_key,
                checkout_cart_fingerprint=cart_fingerprint,
                email=str(request.data["email"]).strip().lower(),
                full_name=str(request.data["name"]).strip(),
                phone=str(request.data["phone"]).strip(),
                address_line1=str(request.data["address"]).strip(),
                address_line2=str(request.data.get("address_line2", "")).strip(),
                city=str(request.data["city"]).strip(),
                state=str(request.data["state"]).strip(),
                pincode=str(request.data["pincode"]).strip(),
                shipping_method=shipping_method,
                shipping_amount=shipping_amount,
                subtotal=subtotal,
                total=subtotal - (discount or Decimal("0.00")) + shipping_amount,
                status="placed" if is_demo_order else "pending_payment",
                payment_status="pending",
                # Demo orders are informational only: they must never create a
                # reservation against the genuine inventory ledger.
                stock_reserved=not is_demo_order,
                is_demo_order=is_demo_order,
            )

            if promotion:
                OrderDiscountSnapshot.objects.create(order=order, promotion=promotion, code=promotion.code, discount_type=promotion.discount_type, value=promotion.value, subtotal_before=subtotal, discount_amount=discount, subtotal_after=subtotal - discount)
                if not is_demo_order:
                    PromotionRedemption.objects.create(promotion=promotion, order=order, user=request.user, discount_amount=discount, code_snapshot=promotion.code)

            OrderStatusHistory.objects.create(
                order=order,
                previous_status="",
                new_status=order.status,
                changed_by=request.user,
                note=(
                    "Demonstration order created. No payment was collected."
                    if is_demo_order
                    else "Order created and awaiting payment."
                ),
            )

            for cart_item, variant, line_total in locked_items:
                primary_image = variant.product.images.filter(is_primary=True).first() or variant.product.images.first()
                image_url = ""
                if primary_image:
                    image_url = primary_image.url or (primary_image.image.url if primary_image.image else "")

                OrderItem.objects.create(
                    order=order,
                    product=variant.product,
                    variant=variant,
                    product_name=variant.product.name,
                    product_sku=variant.product.sku,
                    variant_name=variant.name,
                    image_url=image_url,
                    unit_price=variant.product.price,
                    quantity=cart_item.quantity,
                    line_total=line_total,
                )

                if not is_demo_order:
                    before = variant.stock_quantity
                    variant.stock_quantity = before - cart_item.quantity
                    variant.save(update_fields=["stock_quantity"])

                    InventoryAdjustment.objects.create(
                        variant=variant,
                        quantity_before=before,
                        quantity_change=-cart_item.quantity,
                        quantity_after=variant.stock_quantity,
                        reason="order_adjustment",
                        note=f"Reserved stock for pending-payment order {order.order_number}",
                    )

        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)


class CancelPendingOrderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_number):
        with transaction.atomic():
            order = Order.objects.select_for_update().filter(
                user=request.user,
                order_number=order_number,
            ).first()

            if not order:
                return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

            if order.status == "cancelled":
                return Response(OrderSerializer(order).data)

            if order.status != "pending_payment" or order.payment_status != "pending":
                return Response({"detail": "Only pending-payment orders can be cancelled."}, status=status.HTTP_409_CONFLICT)

            _transition_locked_order(
                order,
                "cancelled",
                changed_by=request.user,
                note="Customer cancelled the pending payment order.",
            )

        return Response(OrderSerializer(order).data)


class OrderListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        orders = (
            Order.objects
            .filter(user=request.user)
            .prefetch_related("items", "status_history")
            .select_related("payment")
        )
        return Response(OrderSerializer(orders, many=True).data)


class OrderDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_number):
        order = (
            Order.objects
            .filter(user=request.user, order_number=order_number)
            .prefetch_related("items", "status_history")
            .select_related("payment")
            .first()
        )

        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

        return Response(OrderSerializer(order).data)


class ReorderAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_number):
        order = Order.objects.filter(user=request.user, order_number=order_number).prefetch_related("items").first()
        if not order:
            return Response({"detail": "Order not found."}, status=status.HTTP_404_NOT_FOUND)

        session = get_guest_session(request)
        added = []
        skipped = []

        with transaction.atomic():
            for old_item in order.items.all():
                variant = old_item.variant

                if not variant or not variant.is_active or not variant.product.is_active:
                    skipped.append({"name": old_item.product_name, "variant": old_item.variant_name, "reason": "No longer available"})
                    continue

                existing = session.cart_items.select_for_update().filter(variant=variant).first()
                current = existing.quantity if existing else 0
                available = max(0, variant.stock_quantity - current)

                if available <= 0:
                    skipped.append({"name": old_item.product_name, "variant": variant.name, "reason": "Out of stock"})
                    continue

                quantity = min(old_item.quantity, available)

                if existing:
                    existing.quantity += quantity
                    existing.save(update_fields=["quantity", "updated_at"])
                else:
                    from commerce.models import CartItem
                    CartItem.objects.create(session=session, variant=variant, quantity=quantity)

                added.append({"name": variant.product.name, "variant": variant.name, "quantity": quantity})

        return Response({"commerce": session_payload(session), "added": added, "skipped": skipped})
