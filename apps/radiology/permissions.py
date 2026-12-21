from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsRadiologyStaff(BasePermission):
    """
    Authenticated users may read study types.
    Admin and radiology users may manage the catalogue.
    Superusers retain full access.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return True

        return user.role in ("admin", "radiology")


class CanCreateRadiologyOrders(BasePermission):
    """
    Authenticated users may view orders.
    Doctors, radiology staff and admins may create orders.
    Radiology staff and admins may update or delete orders.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return True

        if request.method == "POST":
            return user.role in ("doctor", "radiology", "admin")

        return user.role in ("radiology", "admin")


class CanUploadRadiologyImages(BasePermission):
    """
    Authenticated users may view images.
    Radiology staff and admins may upload or manage images.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return True

        return user.role in ("radiology", "admin")


class CanReportRadiology(BasePermission):
    """
    Authenticated users may view reports.
    Radiology staff and admins may create, update or manage reports.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return True

        return user.role in ("radiology", "admin")
