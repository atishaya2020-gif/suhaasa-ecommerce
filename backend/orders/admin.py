import logging

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.core.paginator import Paginator
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from .models import Order, OrderItem, OrderStatusHistory
from .services import ALLOWED_STATUS_TRANSITIONS, transition_order_status


logger = logging.getLogger(__name__)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_name", "product_sku", "variant_name", "unit_price", "quantity", "line_total")


class OrderStatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    can_delete = False
    fields = ("previous_status", "new_status", "changed_by", "note", "created_at")
    readonly_fields = fields
    ordering = ("created_at", "id")


class OrderAdminForm(forms.ModelForm):
    status_note = forms.CharField(
        required=False,
        label="Status note",
        help_text="Optional note recorded in the order status history.",
        max_length=OrderStatusHistory._meta.get_field("note").max_length,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": "500"}),
    )

    class Meta:
        model = Order
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_status = self.instance.status if self.instance.pk else None
        self.fields["payment_status"].disabled = True
        self.fields["payment_status"].help_text = (
            "Payment and refund state is managed by the payment workflow, not order status actions."
        )

        if self.instance.pk:
            allowed = ALLOWED_STATUS_TRANSITIONS.get(self.instance.status, set())
            choices = [(self.instance.status, dict(Order.STATUS_CHOICES)[self.instance.status])]
            choices += [
                (value, label)
                for value, label in Order.STATUS_CHOICES
                if value in allowed and self._is_manual_transition_allowed(value)
            ]
            self.fields["status"].choices = choices
            self.fields["status"].help_text = self._status_help_text()

    def _is_manual_transition_allowed(self, new_status):
        return not (
            self.instance.status == "pending_payment"
            and new_status == "placed"
            and self.instance.payment_status != "paid"
        )

    def _status_help_text(self):
        if self.instance.status == "pending_payment" and self.instance.payment_status != "paid":
            return "Placed is available after payment is confirmed."
        return "Only valid next statuses are available. Paid cancellations do not process refunds."

    def clean_status_note(self):
        return self.cleaned_data.get("status_note", "").strip()

    def clean_status(self):
        new_status = self.cleaned_data["status"]
        if self.instance.pk and new_status != self._original_status:
            allowed = ALLOWED_STATUS_TRANSITIONS.get(self._original_status, set())
            if new_status not in allowed or not self._is_manual_transition_allowed(new_status):
                raise ValidationError(
                    f"Invalid status transition: {self._original_status} -> {new_status}."
                )
        return new_status


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    change_list_template = "admin/orders/order/change_list.html"
    change_form_template = "admin/orders/order/change_form.html"
    form = OrderAdminForm

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path("workspace/", self.admin_site.admin_view(self.workspace_list), name="orders_order_workspace"),
            path("workspace/<int:object_id>/", self.admin_site.admin_view(self.workspace_detail), name="orders_order_workspace_detail"),
            path("<path:object_id>/status-action/", self.admin_site.admin_view(self.status_action_view), name="orders_order_status_action"),
        ]
        return custom_urls + urls

    def workspace_list(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        queryset = Order.objects.select_related("user").all()
        query = request.GET.get("q", "").strip()
        status = request.GET.get("status", "").strip()
        payment = request.GET.get("payment", "").strip()
        if query:
            queryset = queryset.filter(Q(order_number__icontains=query) | Q(full_name__icontains=query) | Q(email__icontains=query))
        if status in dict(Order.STATUS_CHOICES): queryset = queryset.filter(status=status)
        if payment in dict(Order.PAYMENT_STATUS_CHOICES): queryset = queryset.filter(payment_status=payment)
        page_obj = Paginator(queryset, 25).get_page(request.GET.get("page", 1))
        return TemplateResponse(request, "admin/orders/order/workspace_list.html", {**self.admin_site.each_context(request), "opts": self.model._meta, "title": "Orders", "orders": page_obj, "filters": {"q": query, "status": status, "payment": payment}, "status_choices": Order.STATUS_CHOICES, "payment_choices": Order.PAYMENT_STATUS_CHOICES})

    def workspace_detail(self, request, object_id):
        if not self.has_view_permission(request):
            raise PermissionDenied
        order = get_object_or_404(Order.objects.prefetch_related("items", "status_history"), pk=object_id)
        return TemplateResponse(request, "admin/orders/order/workspace_detail.html", {**self.admin_site.each_context(request), "opts": self.model._meta, "title": order.order_number, "order": order, "actions": self._manual_allowed_targets(order), "changelist_url": reverse("admin:orders_order_workspace")})
    list_display = (
        "order_number", "full_name", "total", "demo_order_display", "status_display", "payment_status_display",
        "status_actions", "created_at",
    )
    list_filter = ("is_demo_order", "status", "payment_status", "shipping_method", "created_at")
    search_fields = ("order_number", "email", "full_name", "phone")
    readonly_fields = (
        "order_number", "created_at", "updated_at", "subtotal", "shipping_amount", "total",
    )
    inlines = [OrderStatusHistoryInline, OrderItemInline]

    action_labels = {
        "expired": "Expire payment reservation",
        "placed": "Mark placed",
        "processing": "Mark processing",
        "shipped": "Mark shipped",
        "delivered": "Mark delivered",
        "cancelled": "Cancel order",
    }

    @admin.display(description="Demo order", ordering="is_demo_order")
    def demo_order_display(self, obj):
        if not obj.is_demo_order:
            return "—"
        return format_html('<strong class="svaasa-demo-label">{}</strong>', 'DEMO — NO PAYMENT')

    @admin.display(description="Order status", ordering="status")
    def status_display(self, obj):
        return format_html(
            '<span class="svaasa-order-status svaasa-order-status--{}">{}</span>',
            obj.status,
            obj.get_status_display(),
        )

    @admin.display(description="Payment status", ordering="payment_status")
    def payment_status_display(self, obj):
        return format_html(
            '<span class="svaasa-payment-status svaasa-payment-status--{}">{}</span>',
            obj.payment_status,
            obj.get_payment_status_display(),
        )

    def _manual_allowed_targets(self, obj):
        allowed = ALLOWED_STATUS_TRANSITIONS.get(obj.status, set()) - {"expired"}
        if obj.status == "pending_payment" and obj.payment_status != "paid":
            allowed = allowed - {"placed"}
        return [
            (value, self.action_labels[value], value == "cancelled")
            for value, _label in Order.STATUS_CHOICES
            if value in allowed
        ]

    @admin.display(description="Available next actions")
    def status_actions(self, obj):
        targets = self._manual_allowed_targets(obj)
        if not targets:
            return format_html(
                '<span class="svaasa-no-order-action">{}</span>',
                "No further actions",
            )
        links = []
        for target, label, destructive in targets:
            url = reverse(
                "admin:orders_order_status_action",
                args=[obj.pk],
                current_app=self.admin_site.name,
            )
            classes = "svaasa-order-action svaasa-order-action--danger" if destructive else "svaasa-order-action"
            links.append((classes, url, target, label))
        action_links = format_html_join(
            " ",
            '<a class="{}" href="{}?target={}">{}</a>',
            links,
        )
        return format_html(
            '<span class="svaasa-order-actions">{}</span>',
            action_links,
        )

    def status_action_view(self, request, object_id):
        try:
            order = Order.objects.get(pk=object_id)
        except Order.DoesNotExist:
            self.message_user(request, "Order not found.", messages.ERROR)
            return HttpResponseRedirect(reverse("admin:orders_order_changelist"))

        if not self.has_change_permission(request, order):
            return self._permission_denied(request)

        target = str(request.GET.get("target", "")).strip() if request.method == "GET" else str(request.POST.get("target", "")).strip()
        if request.method == "GET":
            if not self._is_manual_target_allowed(order, target):
                self.message_user(request, "That status action is no longer available for this order.", messages.ERROR)
                return HttpResponseRedirect(reverse("admin:orders_order_changelist"))
            context = {
                **self.admin_site.each_context(request),
                "opts": self.model._meta,
                "title": "Confirm order status change",
                "order": order,
                "target": target,
                "expected_status": order.status,
                "target_label": self.action_labels[target],
                "is_cancellation": target == "cancelled",
                "changelist_url": reverse("admin:orders_order_changelist"),
            }
            return TemplateResponse(request, "admin/orders/order/status_action_confirm.html", context)

        if request.method != "POST":
            return HttpResponseNotAllowed(["GET", "POST"])

        note = str(request.POST.get("note", "")).strip()
        expected_status = str(request.POST.get("expected_status", "")).strip()
        if len(note) > OrderStatusHistory._meta.get_field("note").max_length:
            self.message_user(request, "The transition note must be 500 characters or fewer.", messages.ERROR)
            return HttpResponseRedirect(reverse("admin:orders_order_changelist"))

        try:
            if expected_status != order.status:
                raise ValidationError("This order changed before confirmation. Refresh the Orders list and try again.")
            if not self._is_manual_target_allowed(order, target):
                raise ValidationError("That status action is no longer valid for the current order state.")
            transition_order_status(order, target, changed_by=request.user, note=note)
        except (ValidationError, ObjectDoesNotExist) as exc:
            self.message_user(request, f"Order status was not changed: {exc}", messages.ERROR)
        except Exception:
            logger.exception(
                "Unexpected exception during admin order status transition",
                extra={
                    "order_id": order.pk,
                    "order_number": order.order_number,
                    "target_status": target,
                    "user_id": request.user.pk,
                },
            )
            self.message_user(
                request,
                "Order status could not be changed because of an unexpected error.",
                messages.ERROR,
            )
        else:
            self.message_user(
                request,
                f"{order.order_number} moved to {dict(Order.STATUS_CHOICES)[target]}.",
                messages.SUCCESS,
            )
        return HttpResponseRedirect(reverse("admin:orders_order_changelist"))

    def _is_manual_target_allowed(self, order, target):
        return any(value == target for value, _label, _destructive in self._manual_allowed_targets(order))

    def _permission_denied(self, request):
        raise PermissionDenied

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if not change or not obj.pk or form.cleaned_data.get("status") == form._original_status:
            super().save_model(request, obj, form, change)
            return

        new_status = form.cleaned_data["status"]
        note = form.cleaned_data.get("status_note", "").strip()

        obj.status = form._original_status
        super().save_model(request, obj, form, change)

        transition_order_status(
            obj,
            new_status,
            changed_by=request.user,
            note=note,
        )


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product_name", "variant_name", "quantity", "line_total")
    search_fields = ("order__order_number", "product_name", "product_sku")


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "order", "previous_status", "new_status", "changed_by")
    list_filter = ("previous_status", "new_status", "created_at")
    search_fields = ("order__order_number", "order__email", "note", "changed_by__username")
    readonly_fields = ("order", "previous_status", "new_status", "changed_by", "note", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
