from rest_framework.permissions import BasePermission
from apps.core.models import UserAccessGrant

class IsAdmin(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "admin"
        )


class IsDoctor(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "doctor"
        )


class IsNurse(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "nurse"
        )


class IsLab(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "lab"
        )


class IsPharmacy(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "pharmacy"
        )


class IsFinance(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "finance"
        )

class IsAdminOrFinance(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role in ["admin", "finance"]
        )


class IsRadiology(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "radiology"
        )


class IsClaims(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "claims"
        )

class IsAdminOrReadOnly(BasePermission):
    """
    All authenticated users can read facilities.
    Only platform superusers can create, update or delete facilities.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True

        return request.user.is_superuser

class CanManageUserAccessGrants(BasePermission):
    """
    Superusers or users explicitly granted access_control.manage
    may administer grants within their own facility.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if not user.facility_id:
            return False

        return UserAccessGrant.objects.filter(
            facility_id=user.facility_id,
            user_id=user.id,
            module="access_control",
            action="manage",
        ).exists()
