from django.conf import settings
from rest_framework.permissions import BasePermission


class IsAdminOwner(BasePermission):
    """Allow only the explicitly configured owner account."""

    message = "The configured admin owner account is required."

    def has_permission(self, request, view):
        user = request.user
        owner_username = getattr(settings, "SVAASA_ADMIN_OWNER_USERNAME", "")
        return bool(
            owner_username
            and user
            and user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.username == owner_username
        )


class IsStaffAdmin(BasePermission):
    """Require owner access and the view's declared Django model permission."""

    message = "The configured admin owner account and permission are required."

    def has_permission(self, request, view):
        if not IsAdminOwner().has_permission(request, view):
            return False
        required = getattr(view, "required_permission", None)
        return bool(required and (request.user.is_superuser or request.user.has_perm(required)))
