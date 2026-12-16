from django.contrib.auth import get_user_model
from django.core.files.images import get_image_dimensions
from django.db import transaction
from django.http import QueryDict
from django.utils.text import slugify
from PIL import Image as PillowImage
from rest_framework import serializers

from orders.models import Order
from products.models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant
from products.services import adjust_inventory


User = get_user_model()


class AdminIdentitySerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "display_name", "is_superuser"]

    def get_display_name(self, obj):
        return obj.get_full_name() or obj.username


class AdminCategorySerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "slug", "description", "image_url", "is_active", "sort_order", "product_count"]


class AdminProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    variant_count = serializers.IntegerField(read_only=True)
    stock_quantity = serializers.IntegerField(read_only=True)
    primary_image = serializers.SerializerMethodField()
    availability_status = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "sku", "name", "slug", "category", "category_name", "price",
            "compare_at_price", "is_active", "is_featured", "is_new", "is_bestseller",
            "variant_count", "stock_quantity", "primary_image", "availability_status",
            "created_at", "updated_at",
        ]

    def get_primary_image(self, obj):
        image = obj.images.filter(is_primary=True).first() or obj.images.first()
        if not image:
            return None
        if image.image:
            request = self.context.get("request")
            return request.build_absolute_uri(image.image.url) if request else image.image.url
        return image.url or None

    def get_availability_status(self, obj):
        if not obj.is_active:
            return "unpublished"
        if (getattr(obj, "stock_quantity", 0) or 0) == 0:
            return "out_of_stock"
        return "published"


class AdminProductCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=180)
    sku = serializers.CharField(max_length=50)
    description = serializers.CharField()
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.filter(is_active=True))
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    compare_at_price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True)
    is_active = serializers.BooleanField(default=True)
    variants = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)
    images = serializers.ListField(child=serializers.ImageField(), required=False, allow_empty=True, write_only=True)

    def to_internal_value(self, data):
        if isinstance(data, QueryDict):
            mutable = {key: data.getlist(key) for key in data}
        else:
            mutable = data.copy() if hasattr(data, "copy") else dict(data)
        for key in ("name", "sku", "description", "category", "price", "compare_at_price", "is_active", "variants"):
            if isinstance(mutable.get(key), list) and len(mutable[key]) == 1:
                mutable[key] = mutable[key][0]
        raw_variants = mutable.get("variants", "[]")
        if isinstance(raw_variants, (list, tuple)):
            raw_variants = raw_variants[0] if len(raw_variants) == 1 else raw_variants
        if isinstance(raw_variants, str):
            import json
            try:
                mutable["variants"] = json.loads(raw_variants)
            except json.JSONDecodeError:
                mutable["variants"] = []
        return super().to_internal_value(mutable)

    def validate_sku(self, value):
        if Product.objects.filter(sku=value).exists():
            raise serializers.ValidationError("A product with this SKU already exists.")
        return value

    def validate_name(self, value):
        return value.strip()

    def validate_variants(self, variants):
        seen = set()
        for variant in variants:
            name = str(variant.get("name", "")).strip()
            sku = str(variant.get("sku", "")).strip()
            if not name or len(name) > 80:
                raise serializers.ValidationError("Each variant needs a name up to 80 characters.")
            if not sku or len(sku) > 70:
                raise serializers.ValidationError("Each variant needs a SKU up to 70 characters.")
            if sku in seen or ProductVariant.objects.filter(sku=sku).exists():
                raise serializers.ValidationError(f"Variant SKU '{sku}' is already in use.")
            seen.add(sku)
            try:
                stock = int(variant.get("stock_quantity", 0))
                threshold = int(variant.get("low_stock_threshold", 5))
            except (TypeError, ValueError):
                raise serializers.ValidationError("Variant stock values must be whole numbers.")
            if stock < 0 or threshold < 0:
                raise serializers.ValidationError("Variant stock values cannot be negative.")
        return variants

    def validate_images(self, images):
        for image in images:
            if image.size > 5 * 1024 * 1024:
                raise serializers.ValidationError("Images must be 5 MB or smaller.")
            if image.content_type not in {"image/jpeg", "image/png", "image/webp"}:
                raise serializers.ValidationError("Use JPEG, PNG, or WebP images.")
            try:
                image.seek(0)
                PillowImage.open(image).verify()
                image.seek(0)
                get_image_dimensions(image)
            except Exception as exc:
                raise serializers.ValidationError("One or more image files are invalid.") from exc
        return images

    def create(self, validated_data):
        variants = validated_data.pop("variants", [])
        images = validated_data.pop("images", [])
        base_slug = slugify(validated_data["name"])
        slug = base_slug
        suffix = 2
        while Product.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        with transaction.atomic():
            product = Product.objects.create(slug=slug, **validated_data)
            for variant_data in variants:
                stock = int(variant_data.pop("stock_quantity", 0))
                variant = ProductVariant.objects.create(product=product, **variant_data, stock_quantity=0)
                if stock:
                    adjust_inventory(variant_id=variant.id, quantity_change=stock, reason="restock", note="Initial stock", adjusted_by=self.context["request"].user)
            for index, image in enumerate(images):
                ProductImage.objects.create(product=product, image=image, alt_text=product.name, sort_order=index, is_primary=index == 0)
        return product


class AdminVariantSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    stock_status = serializers.CharField(read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)
    is_out_of_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            "id", "product_name", "product_sku", "name", "sku", "stock_quantity",
            "low_stock_threshold", "stock_status", "is_low_stock", "is_out_of_stock", "is_active",
        ]


class AdminInventoryAdjustmentSerializer(serializers.ModelSerializer):
    product = serializers.CharField(source="variant.product.name", read_only=True)
    variant_name = serializers.CharField(source="variant.name", read_only=True)
    sku = serializers.CharField(source="variant.sku", read_only=True)
    adjusted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = InventoryAdjustment
        fields = [
            "id", "product", "variant_name", "sku", "quantity_before", "quantity_change",
            "quantity_after", "reason", "note", "adjusted_by_name", "created_at",
        ]

    def get_adjusted_by_name(self, obj):
        return obj.adjusted_by.get_full_name() or obj.adjusted_by.username if obj.adjusted_by else None


class AdminOrderListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = [
            "id", "order_number", "full_name", "email", "total", "status",
            "payment_status", "is_demo_order", "created_at", "updated_at",
        ]
