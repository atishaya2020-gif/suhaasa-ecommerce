from django.urls import path

from .views import csrf_token, dashboard_data, track_page_view

urlpatterns = [
    path("csrf/", csrf_token, name="analytics-csrf"),
    path("track/", track_page_view, name="analytics-track"),
    path("dashboard/", dashboard_data, name="analytics-dashboard"),
]
