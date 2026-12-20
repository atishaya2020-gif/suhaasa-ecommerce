from decimal import Decimal, ROUND_DOWN

from django.utils import timezone

from .models import OrderDiscountSnapshot, Promotion, PromotionRedemption


class PromotionRedemptionUnavailable(Exception):
    """The immutable coupon snapshot can no longer be redeemed."""

CENT = Decimal("0.01")


def validate_promotion(code, subtotal, *, now=None, lock=False):
    code = str(code or "").strip().upper()
    if not code:
        return None, Decimal("0.00"), ""
    qs = Promotion.objects
    if lock:
        qs = qs.select_for_update()
    promotion = qs.filter(code=code).first()
    if not promotion:
        return None, Decimal("0.00"), "Invalid coupon code."
    now = now or timezone.now()
    if not promotion.active or (promotion.starts_at and now < promotion.starts_at) or (promotion.expires_at and now >= promotion.expires_at):
        return None, Decimal("0.00"), "This coupon is not currently available."
    if promotion.usage_limit is not None:
        # Every redemption row is an active reservation until its order fails,
        # cancels, or expires. Counting rows while the promotion row is locked
        # prevents concurrent checkouts from oversubscribing a limited coupon.
        reserved = PromotionRedemption.objects.filter(promotion=promotion, confirmed_at__isnull=True).count()
        if promotion.usage_count + reserved >= promotion.usage_limit:
            return None, Decimal("0.00"), "This coupon has reached its usage limit."
    subtotal = Decimal(subtotal)
    if subtotal < promotion.minimum_subtotal:
        return None, Decimal("0.00"), f"A minimum subtotal of {promotion.minimum_subtotal} is required."
    if promotion.discount_type == Promotion.PERCENT:
        if promotion.value > 100:
            return None, Decimal("0.00"), "This coupon is misconfigured."
        discount = (subtotal * promotion.value / Decimal("100")).quantize(CENT, rounding=ROUND_DOWN)
    else:
        discount = promotion.value.quantize(CENT, rounding=ROUND_DOWN)
    discount = max(Decimal("0.00"), min(discount, subtotal))
    return promotion, discount, ""


def confirm_promotion_redemption(order):
    """Atomically consume a coupon only after a successful payment transition.

    The redemption row is created at checkout as a reservation, but usage_count
    is deliberately changed only here. Row locks make retries and concurrent
    callbacks idempotent.
    """
    snapshot = OrderDiscountSnapshot.objects.select_for_update().filter(order=order).first()
    redemption = PromotionRedemption.objects.select_for_update().filter(order=order).first()
    if not snapshot or not redemption:
        return False
    if redemption.confirmed_at:
        return False
    promotion = Promotion.objects.select_for_update().get(pk=redemption.promotion_id)
    if promotion.usage_limit is not None and promotion.usage_count >= promotion.usage_limit:
        raise PromotionRedemptionUnavailable("This coupon reached its usage limit before payment was captured.")
    redemption.confirmed_at = timezone.now()
    redemption.save(update_fields=["confirmed_at"])
    promotion.usage_count += 1
    promotion.save(update_fields=["usage_count"])
    return True


def release_promotion_redemption(order):
    """Release an unpaid coupon reservation; preserve the order snapshot."""
    redemption = PromotionRedemption.objects.select_for_update().filter(order=order).first()
    if redemption and redemption.confirmed_at:
        return False
    if redemption:
        redemption.delete()
        return True
    return False
