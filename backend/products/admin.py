from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.forms import inlineformset_factory
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.core.paginator import Paginator

from .models import Category, InventoryAdjustment, Product, ProductImage, ProductVariant
from .services import adjust_inventory


class ProductVariantAdminForm(forms.ModelForm):
    class Meta:
        model = ProductVariant
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["stock_quantity"].disabled = True
            self.fields["stock_quantity"].help_text = (
                "Stock is read-only after creation. Use Inventory → adjustments "
                "so every stock change is recorded in the audit history."
            )


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class CategoryWorkspaceForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "slug", "description", "image_url", "is_active", "sort_order"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}


class ProductWorkspaceForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "sku", "slug", "category", "description", "fabric", "color",
            "care", "dimensions", "highlights", "price", "compare_at_price", "tag",
            "is_active", "is_featured", "is_new", "is_bestseller",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "care": forms.Textarea(attrs={"rows": 3}), "highlights": forms.Textarea(attrs={"rows": 3})}


class ProductVariantWorkspaceForm(forms.ModelForm):
    class Meta:
        model = ProductVariant
        fields = ["name", "sku", "stock_quantity", "low_stock_threshold", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["stock_quantity"].disabled = True
            self.fields["stock_quantity"].help_text = "Use Inventory to change stock so the adjustment is audited."


class ProductImageWorkspaceForm(forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ["url", "image", "alt_text", "sort_order", "is_primary"]


ProductVariantWorkspaceFormSet = inlineformset_factory(Product, ProductVariant, form=ProductVariantWorkspaceForm, extra=1, can_delete=True)
ProductImageWorkspaceFormSet = inlineformset_factory(Product, ProductImage, form=ProductImageWorkspaceForm, extra=1, can_delete=True)


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    form = ProductVariantAdminForm
    extra = 1
    fields = ["name", "sku", "stock_quantity", "low_stock_threshold", "is_active"]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("workspace/", self.admin_site.admin_view(self.workspace_list), name="products_category_workspace"),
            path("workspace/add/", self.admin_site.admin_view(self.workspace_edit), name="products_category_workspace_add"),
            path("workspace/<int:object_id>/", self.admin_site.admin_view(self.workspace_edit), name="products_category_workspace_edit"),
        ]
        return custom_urls + urls

    def workspace_list(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        queryset = Category.objects.prefetch_related("products").all()
        query = request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(Q(name__icontains=query) | Q(description__icontains=query))
        return TemplateResponse(request, "admin/products/category/workspace.html", {**self.admin_site.each_context(request), "opts": self.model._meta, "title": "Categories", "categories": queryset, "query": query})

    def workspace_edit(self, request, object_id=None):
        if object_id and not self.has_change_permission(request):
            raise PermissionDenied
        if not object_id and not self.has_add_permission(request):
            raise PermissionDenied
        category = get_object_or_404(Category, pk=object_id) if object_id else Category()
        form = CategoryWorkspaceForm(request.POST or None, instance=category)
        if request.method == "POST" and form.is_valid():
            category = form.save()
            self.message_user(request, "Category saved successfully.", messages.SUCCESS)
            return HttpResponseRedirect(reverse("admin:products_category_workspace_edit", args=[category.pk]))
        return TemplateResponse(request, "admin/products/category/workspace_edit.html", {**self.admin_site.each_context(request), "opts": self.model._meta, "title": "Edit category" if category.pk else "Add category", "category": category, "form": form})

    list_display = ["name", "slug", "is_active", "sort_order", "product_count"]
    list_editable = ["is_active", "sort_order"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]

    @admin.display(description="Products")
    def product_count(self, obj):
        return obj.products.count()


class ProductWorkspaceAdmin(admin.ModelAdmin):
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("workspace/", self.admin_site.admin_view(self.workspace_list), name="products_product_workspace"),
            path("workspace/add/", self.admin_site.admin_view(self.workspace_edit), name="products_product_workspace_add"),
            path("workspace/<int:object_id>/", self.admin_site.admin_view(self.workspace_edit), name="products_product_workspace_edit"),
        ]
        return custom_urls + urls

    def _workspace_context(self, request, **extra):
        return {**self.admin_site.each_context(request), "opts": self.model._meta, **extra}

    def workspace_list(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        queryset = Product.objects.select_related("category").prefetch_related("variants", "images").all()
        query = request.GET.get("q", "").strip()
        category = request.GET.get("category", "").strip()
        status = request.GET.get("status", "").strip()
        if query:
            queryset = queryset.filter(Q(name__icontains=query) | Q(sku__icontains=query))
        if category:
            queryset = queryset.filter(category_id=category)
        if status in {"published", "draft"}:
            queryset = queryset.filter(is_active=status == "published")
        paginator = Paginator(queryset.order_by("name"), 20)
        page_obj = paginator.get_page(request.GET.get("page", 1))
        return TemplateResponse(request, "admin/products/product/workspace_list.html", self._workspace_context(request, title="Products", products=page_obj, categories=Category.objects.order_by("name"), filters={"q": query, "category": category, "status": status}))

    @transaction.atomic
    def workspace_edit(self, request, object_id=None):
        if object_id and not self.has_change_permission(request):
            raise PermissionDenied
        if not object_id and not self.has_add_permission(request):
            raise PermissionDenied
        product = get_object_or_404(Product, pk=object_id) if object_id else Product()
        product_form = ProductWorkspaceForm(request.POST or None, instance=product)
        variant_formset = ProductVariantWorkspaceFormSet(request.POST or None, instance=product, prefix="variants")
        image_formset = ProductImageWorkspaceFormSet(request.POST or None, request.FILES or None, instance=product, prefix="images")
        if request.method == "POST" and product_form.is_valid() and variant_formset.is_valid() and image_formset.is_valid():
            product = product_form.save()
            variant_formset.instance = product
            image_formset.instance = product
            variant_formset.save()
            image_formset.save()
            self.message_user(request, "Product saved successfully.", messages.SUCCESS)
            return HttpResponseRedirect(reverse("admin:products_product_workspace_edit", args=[product.pk]))
        return TemplateResponse(request, "admin/products/product/workspace_edit.html", self._workspace_context(request, title="Edit product" if product.pk else "Add product", product=product, form=product_form, variants=variant_formset, images=image_formset))


@admin.register(Product)
class ProductAdmin(ProductWorkspaceAdmin):
    list_display = ["name", "sku", "category", "price", "inventory_units", "rating", "is_active", "is_featured", "is_new", "is_bestseller"]
    list_filter = ["category", "is_active", "is_featured", "is_new", "is_bestseller"]
    search_fields = ["name", "sku", "description", "fabric", "color"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["created_at", "updated_at"]
    inlines = [ProductVariantInline, ProductImageInline]

    @admin.display(description="Inventory")
    def inventory_units(self, obj):
        return sum(variant.stock_quantity for variant in obj.variants.all() if variant.is_active)


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    form = ProductVariantAdminForm
    list_display = ["product", "name", "sku", "stock_quantity", "low_stock_threshold", "stock_status_display", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["product__name", "product__sku", "sku", "name"]
    list_select_related = ["product"]

    @admin.display(description="Stock status")
    def stock_status_display(self, obj):
        return obj.stock_status


@admin.register(InventoryAdjustment)
class InventoryAdjustmentAdmin(admin.ModelAdmin):
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("workspace/", self.admin_site.admin_view(self.workspace_list), name="products_inventory_workspace"),
            path("adjust-stock/", self.admin_site.admin_view(self.adjust_stock_view), name="products_inventory_adjust_stock"),
        ]
        return custom_urls + urls

    def workspace_list(self, request):
        variants = ProductVariant.objects.select_related("product").prefetch_related("inventory_adjustments").filter(is_active=True).order_by("product__name", "name")
        query = request.GET.get("q", "").strip()
        low_stock = request.GET.get("low_stock", "")
        if query:
            variants = variants.filter(Q(product__name__icontains=query) | Q(name__icontains=query) | Q(sku__icontains=query))
        if low_stock == "1":
            variants = variants.filter(stock_quantity__lte=F("low_stock_threshold"))
        page_obj = Paginator(variants, 25).get_page(request.GET.get("page", 1))
        return TemplateResponse(request, "admin/products/inventory/workspace.html", {**self.admin_site.each_context(request), "opts": self.model._meta, "title": "Inventory", "variants": page_obj, "filters": {"q": query, "low_stock": low_stock}, "history": InventoryAdjustment.objects.select_related("variant", "variant__product", "adjusted_by")[:12]})

    def adjust_stock_view(self, request):
        variants = ProductVariant.objects.select_related("product").filter(is_active=True).order_by("product__name", "name")
        if request.method == "POST":
            try:
                variant_id = int(request.POST.get("variant_id", ""))
                quantity_change = int(request.POST.get("quantity_change", ""))
            except (TypeError, ValueError):
                self.message_user(request, "Choose a variant and enter a whole-number stock change.", messages.ERROR)
            else:
                reason = request.POST.get("reason", "")
                note = request.POST.get("note", "").strip()
                if not quantity_change:
                    self.message_user(request, "Stock change cannot be zero.", messages.ERROR)
                elif reason not in dict(InventoryAdjustment.REASON_CHOICES):
                    self.message_user(request, "Choose a valid adjustment reason.", messages.ERROR)
                else:
                    try:
                        adjust_inventory(variant_id=variant_id, quantity_change=quantity_change, reason=reason, note=note, adjusted_by=request.user)
                    except (ProductVariant.DoesNotExist, ValidationError) as exc:
                        self.message_user(request, str(exc), messages.ERROR)
                    else:
                        self.message_user(request, "Stock adjusted and recorded in the audit history.", messages.SUCCESS)
                        return HttpResponseRedirect(reverse("admin:products_inventory_workspace"))
        context = {**self.admin_site.each_context(request), "title": "Adjust inventory", "opts": self.model._meta, "variants": variants, "reasons": InventoryAdjustment.REASON_CHOICES}
        return TemplateResponse(request, "admin/products/inventory/adjust_form.html", context)

    list_display = ["created_at", "variant", "quantity_before", "quantity_change", "quantity_after", "reason", "adjusted_by"]
    list_filter = ["reason", "created_at"]
    search_fields = ["variant__product__name", "variant__product__sku", "variant__name", "variant__sku", "note", "adjusted_by__username"]
    readonly_fields = ["variant", "quantity_before", "quantity_change", "quantity_after", "reason", "note", "adjusted_by", "created_at"]
    list_select_related = ["variant", "variant__product", "adjusted_by"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ["product", "sort_order", "is_primary", "url"]
    list_filter = ["is_primary"]
    search_fields = ["product__name", "alt_text"]


admin.site.site_header = "SVAASA Store Admin"
admin.site.site_title = "SVAASA Admin"
admin.site.index_title = "Store overview"
admin.site.index_template = "admin/dashboard_index.html"
