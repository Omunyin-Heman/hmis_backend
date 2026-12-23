import uuid

from django.contrib.auth import authenticate, get_user_model
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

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
            # Record failed attempts only when the account exists.
            # The response remains identical for unknown accounts.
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
                        metadata={
                            "reason": "invalid_credentials",
                        },
                    )

            raise AuthenticationFailed("Invalid email or password.")

        self.user = user
        refresh = self.get_token(user)

        staff_data = None

        try:
            staff = (
                Staff.objects
                .select_related("department", "facility")
                .get(user=user)
            )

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

        # Record successful login and session together.
        if ip_address:
            device_id = (
                request.headers.get("X-Device-ID")
                if request
                else None
            ) or str(uuid.uuid4())

            device_id = device_id[:255]

            user_agent = request.META.get(
                "HTTP_USER_AGENT",
                "",
            )

            with transaction.atomic():
                SecurityEvent.objects.create(
                    user=user,
                    event_type="LOGIN_SUCCESS",
                    severity="INFO",
                    ip_address=ip_address,
                    metadata={
                        "device_id": device_id,
                    },
                )

                UserSession.objects.create(
                    user=user,
                    device_id=device_id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    is_active=True,
                )

        return {
            "access": str(refresh.access_token),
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
