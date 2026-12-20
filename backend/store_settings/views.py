from django.db import transaction
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_api.permissions import IsStaffAdmin
from .models import StoreSetting, StoreSettingAudit
from .registry import SETTING_DEFINITIONS
from .serializers import StoreSettingAuditSerializer, StoreSettingSerializer


class OwnerStoreSettingListAPIView(generics.ListCreateAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "store_settings.view_storesetting"
    serializer_class = StoreSettingSerializer

    def get_queryset(self):
        return StoreSetting.objects.select_related("updated_by").all()

    def get_permissions(self):
        self.required_permission = "store_settings.add_storesetting" if self.request.method == "POST" else "store_settings.view_storesetting"
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        key = request.data.get("key")
        payload = request.data.copy()
        if key in SETTING_DEFINITIONS and "value" not in payload:
            payload["value"] = SETTING_DEFINITIONS[key]["default"]
        request._full_data = payload
        self.required_permission = "store_settings.add_storesetting"
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        with transaction.atomic():
            setting = serializer.save(updated_by=self.request.user)
            StoreSettingAudit.objects.create(setting=setting, key=setting.key, new_value=setting.value, changed_by=self.request.user)


class OwnerStoreSettingDetailAPIView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsStaffAdmin]
    serializer_class = StoreSettingSerializer
    lookup_field = "key"

    def get_queryset(self):
        return StoreSetting.objects.all()

    def get_permissions(self):
        self.required_permission = "store_settings.change_storesetting" if self.request.method in {"PUT", "PATCH"} else "store_settings.view_storesetting"
        return super().get_permissions()

    def update(self, request, *args, **kwargs):
        setting = self.get_object()
        expected = request.data.get("version")
        if expected is not None:
            try:
                expected = int(expected)
            except (TypeError, ValueError):
                return Response({"detail": "version must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
            if expected != setting.version:
                return Response({"detail": "This setting changed; reload before saving.", "code": "stale_setting"}, status=status.HTTP_409_CONFLICT)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        old = serializer.instance.value
        with transaction.atomic():
            locked = StoreSetting.objects.select_for_update().get(pk=serializer.instance.pk)
            if self.request.data.get("version") is not None and int(self.request.data["version"]) != locked.version:
                from rest_framework.exceptions import APIException
                error = APIException("This setting changed; reload before saving.")
                error.status_code = status.HTTP_409_CONFLICT
                error.default_code = "stale_setting"
                raise error
            
            # Manually update the version and save
            instance = serializer.save(updated_by=self.request.user)
            instance.version = locked.version + 1
            instance.save(update_fields=["value", "version", "updated_by", "updated_at"])
            
            if old != instance.value:
                StoreSettingAudit.objects.create(setting=instance, key=instance.key, old_value=old, new_value=instance.value, changed_by=self.request.user)


class OwnerStoreSettingAuditListAPIView(generics.ListAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "store_settings.view_storesettingaudit"
    serializer_class = StoreSettingAuditSerializer

    def get_queryset(self):
        return StoreSettingAudit.objects.select_related("changed_by").all()
