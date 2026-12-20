from django.urls import path
from .views import CreateRazorpayOrderAPIView, VerifyRazorpayPaymentAPIView, RazorpayWebhookAPIView
from .owner_api import OwnerPaymentListAPIView, OwnerPaymentDetailAPIView, OwnerRefundListAPIView

urlpatterns = [
    path("create/", CreateRazorpayOrderAPIView.as_view(), name="payment-create"),
    path("verify/", VerifyRazorpayPaymentAPIView.as_view(), name="payment-verify"),
    path("webhook/", RazorpayWebhookAPIView.as_view(), name="payment-webhook"),
    path("owner/payments/", OwnerPaymentListAPIView.as_view(), name="owner-payment-list"),
    path("owner/payments/<int:pk>/", OwnerPaymentDetailAPIView.as_view(), name="owner-payment-detail"),
    path("owner/refunds/", OwnerRefundListAPIView.as_view(), name="owner-refund-list"),
]
