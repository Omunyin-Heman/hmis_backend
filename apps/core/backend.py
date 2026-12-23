# apps/core/backend.py

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from apps.hr.models import Staff

User = get_user_model()


class EmailBackend:
    def authenticate(self, request, username=None, password=None):
        if not username or not password:
            return None

        try:
            user = User.objects.get(email=username)
        except User.DoesNotExist:
            return None

        if not user.check_password(password):
            return None

        if not user.is_active:
            raise PermissionDenied

        if Staff.objects.filter(user=user, is_active=False).exists():
            raise PermissionDenied
        return user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None