from django.contrib.auth import authenticate
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.hr.models import Staff


class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = "email"

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        user = authenticate(
            username=email,
            password=password,
        )

        if user is None:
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
