from django.urls import path
from .views import OwnerPromotionDetailAPIView, OwnerPromotionListAPIView, PromotionValidationAPIView

urlpatterns = [
    path("validate/", PromotionValidationAPIView.as_view(), name="promotion-validate"),
    path("owner/promotions/", OwnerPromotionListAPIView.as_view(), name="owner-promotions"),
    path("owner/promotions/<int:pk>/", OwnerPromotionDetailAPIView.as_view(), name="owner-promotion-detail"),
]
