from django.contrib.auth import authenticate
from apps.hr.models import Staff
from apps.core.models import UserAccessGrant

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken


@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    email = request.data.get("email")
    password = request.data.get("password")

    user = authenticate(
        username=email,
        password=password,
    )

    if not user:
        return Response(
            {"error": "Invalid credentials"},
            status=400,
        )

    refresh = RefreshToken.for_user(user)

    try:
        staff = Staff.objects.select_related("department").get(user=user)
    except Staff.DoesNotExist:
        staff = None

    return Response({
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "user": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role,
            "is_superuser": user.is_superuser,

            "staff": (
                {
                    "id": staff.id,
                    "staff_id": staff.staff_id,
                    "role": staff.role,
                    "department": (
                        {
                            "id": staff.department.id,
                            "name": staff.department.name,
                        }
                        if staff.department
                        else None
                    ),
                    "phone": staff.phone,
                    "is_active": staff.is_active,
                }
                if staff
                else None
            ),

            "facility": (
                {
                    "id": user.facility.id,
                    "name": user.facility.name,
                    "type": user.facility.type,
                    "location": user.facility.location,
                }
                if user.facility
                else None
            ),
        },
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    user = request.user

    access_grants = (
        UserAccessGrant.objects.filter(
            user=user,
            facility_id=user.facility_id,
        ).order_by("module", "action")
        if user.facility_id
        else []
    )


    try:
        staff = Staff.objects.select_related("department").get(user=user)
    except Staff.DoesNotExist:
        staff = None

    return Response({
        "user": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role,
            "is_superuser": user.is_superuser,

            "access_grants": [
                {
                    "module": grant.module,
                    "action": grant.action,
                }
                for grant in access_grants
            ],

            "staff": (
                {
                    "id": staff.id,
                    "staff_id": staff.staff_id,
                    "role": staff.role,
                    "department": (
                        {
                            "id": staff.department.id,
                            "name": staff.department.name,
                        }
                        if staff.department
                        else None
                    ),
                    "phone": staff.phone,
                    "is_active": staff.is_active,
                }
                if staff
                else None
            ),

            "facility": (
                {
                    "id": user.facility.id,
                    "name": user.facility.name,
                    "type": user.facility.type,
                    "location": user.facility.location,
                }
                if user.facility
                else None
            ),
        }
    })