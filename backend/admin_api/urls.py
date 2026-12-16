from django.urls import path

from .views import (
    AdminCategoryListAPIView, AdminCsrfAPIView, AdminDashboardAPIView,
    AdminInventoryHistoryAPIView, AdminInventoryVariantListAPIView,
    AdminLoginAPIView, AdminLogoutAPIView, AdminOrderListAPIView, AdminProductCreateAPIView, AdminProductDetailAPIView, AdminProductListAPIView,
    AdminSessionAPIView,
)

urlpatterns = [
    path("login/", AdminLoginAPIView.as_view(), name="admin-api-login"),
    path("session/", AdminSessionAPIView.as_view(), name="admin-api-session"),
    path("csrf/", AdminCsrfAPIView.as_view(), name="admin-api-csrf"),
    path("logout/", AdminLogoutAPIView.as_view(), name="admin-api-logout"),
    path("dashboard/", AdminDashboardAPIView.as_view(), name="admin-api-dashboard"),
    path("products/", AdminProductListAPIView.as_view(), name="admin-api-products"),
    path("products/create/", AdminProductCreateAPIView.as_view(), name="admin-api-product-create"),
    path("products/<slug:slug>/", AdminProductDetailAPIView.as_view(), name="admin-api-product-detail"),
    path("categories/", AdminCategoryListAPIView.as_view(), name="admin-api-categories"),
    path("orders/", AdminOrderListAPIView.as_view(), name="admin-api-orders"),
    path("inventory/variants/", AdminInventoryVariantListAPIView.as_view(), name="admin-api-inventory-variants"),
    path("inventory/history/", AdminInventoryHistoryAPIView.as_view(), name="admin-api-inventory-history"),
]
