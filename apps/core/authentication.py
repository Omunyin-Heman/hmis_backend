import uuid

from django.contrib.auth import authenticate, get_user_model
from django.db import transaction

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import SecurityEvent, UserSession
from apps.hr.models import Staff


User = get_user_model()


class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = "email"

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        request = self.context.get("request")
        ip_address = (
            request.META.get("REMOTE_ADDR")
            if request
            else None
        )

        user = authenticate(
            username=email,
            password=password,
        )

        if user is None:
            if isinstance(email, str) and email and ip_address:
                existing_user = User.objects.filter(
                    email__iexact=email
                ).first()

                if existing_user:
                    SecurityEvent.objects.create(
                        user=existing_user,
                        event_type="LOGIN_FAILED",
                        severity="WARNING",
                        ip_address=ip_address,
                        metadata={"reason": "invalid_credentials"},
                    )

            raise AuthenticationFailed("Invalid email or password.")

        # A session must exist before tokens can be issued.
        if not ip_address:
            raise AuthenticationFailed(
                "Unable to establish a secure login session."
            )

        device_id = (
            request.headers.get("X-Device-ID")
            if request
            else None
        ) or str(uuid.uuid4())

        device_id = device_id[:255]
        user_agent = request.META.get("HTTP_USER_AGENT", "")

        staff_data = None

        try:
            staff = Staff.objects.select_related(
                "department",
                "facility",
            ).get(user=user)

            staff_data = {
                "id": staff.id,
                "staff_id": staff.staff_id,
                "professional_role": staff.role,
                "department_id": staff.department_id,
                "department_name": (
                    staff.department.name
                    if staff.department
                    else None
                ),
                "facility_id": staff.facility_id,
                "is_active": staff.is_active,
            }
        except Staff.DoesNotExist:
            pass

        with transaction.atomic():
            session = UserSession.objects.create(
                user=user,
                device_id=device_id,
                ip_address=ip_address,
                user_agent=user_agent,
                is_active=True,
            )

            SecurityEvent.objects.create(
                user=user,
                event_type="LOGIN_SUCCESS",
                severity="INFO",
                ip_address=ip_address,
                metadata={
                    "device_id": device_id,
                    "session_id": session.pk,
                },
            )

            refresh = self.get_token(user)
            refresh["session_id"] = session.pk

            access = refresh.access_token

        self.user = user

        return {
            "access": str(access),
            "refresh": str(refresh),
            "user": {
                "id": user.id,
                "email": user.email,
                "role": getattr(user, "role", None),
                "first_name": getattr(user, "first_name", ""),
                "last_name": getattr(user, "last_name", ""),
                "facility_id": getattr(user, "facility_id", None),
                "staff": staff_data,
            },
        }


class SessionJWTAuthentication(JWTAuthentication):
    """
    Require every access token to belong to an active UserSession.
    """

    def authenticate(self, request):
        result = super().authenticate(request)

        if result is None:
            return None

        user, validated_token = result
        session_id = validated_token.get("session_id")

        if not session_id:
            raise AuthenticationFailed(
                "This token has no valid login session. Please log in again."
            )

        session_is_active = UserSession.objects.filter(
            pk=session_id,
            user=user,
            is_active=True,
        ).exists()

        if not session_is_active:
            raise AuthenticationFailed(
                "Your login session is no longer active. Please log in again."
            )

        if Staff.objects.filter(
            user=user,
            is_active=False,
        ).exists():
            raise AuthenticationFailed(
                "Your staff account is inactive."
            )

        return user, validated_token


class SessionTokenRefreshSerializer(TokenRefreshSerializer):
    """
    Permit refresh only while the original login session remains active.
    """

    def validate(self, attrs):
        try:
            refresh = RefreshToken(attrs["refresh"])
        except TokenError:
            raise InvalidToken("Token is invalid or expired.")

        user_id = refresh.get("user_id")
        session_id = refresh.get("session_id")

        if not user_id or not session_id:
            raise InvalidToken(
                "This refresh token has no valid login session."
            )

        user = User.objects.filter(
            pk=user_id,
            is_active=True,
        ).first()

        if user is None:
            raise InvalidToken("User account is inactive or unavailable.")

        session_is_active = UserSession.objects.filter(
            pk=session_id,
            user=user,
            is_active=True,
        ).exists()

        if not session_is_active:
            raise InvalidToken(
                "Your login session is no longer active. Please log in again."
            )

        if Staff.objects.filter(
            user=user,
            is_active=False,
        ).exists():
            raise InvalidToken("Your staff account is inactive.")

        # SimpleJWT retains its normal expiry, rotation and blacklist handling.
        # Custom claims such as session_id are carried into rotated tokens.
        return super().validate(attrs)


