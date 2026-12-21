from rest_framework.permissions import BasePermission


class IsDoctor(BasePermission):
    """
    Doctors can create laboratory orders.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "doctor"
        )


class IsLab(BasePermission):
    """
    Laboratory staff.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "lab"
        )


class IsLabAdmin(BasePermission):
    """
    Laboratory administrator.

    Currently mapped to the HMIS Admin role.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "admin"
        )


class IsDoctorOrLab(BasePermission):
    """
    Doctors and Laboratory staff.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role in [
                "doctor",
                "lab",
            ]
        )


class IsDoctorOrLabOrAdmin(BasePermission):
    """
    Doctors, Laboratory staff and Administrators.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role in [
                "doctor",
                "lab",
                "admin",
            ]
        )


class IsRadiology(BasePermission):
    """
    Radiology users.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "radiology"
        )


class IsNurse(BasePermission):
    """
    Nurses.
    """

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == "nurse"
        )

class IsLabConfigurationReadOnly(BasePermission):
    """
    Authenticated doctors, laboratory staff and administrators
    may read configuration. Only laboratory staff and admins
    may create or modify it.
    """

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        role = getattr(request.user, "role", None)

        if request.method in ("GET", "HEAD", "OPTIONS"):
            return role in ("doctor", "lab", "admin")

        return role in ("lab", "admin")
