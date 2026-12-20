from django.urls import path
from .views import OwnerStoreSettingAuditListAPIView, OwnerStoreSettingDetailAPIView, OwnerStoreSettingListAPIView

urlpatterns = [
    path("settings/", OwnerStoreSettingListAPIView.as_view(), name="owner-store-settings"),
    path("settings/audit/", OwnerStoreSettingAuditListAPIView.as_view(), name="owner-store-setting-audit"),
    path("settings/<str:key>/", OwnerStoreSettingDetailAPIView.as_view(), name="owner-store-setting-detail"),
]
