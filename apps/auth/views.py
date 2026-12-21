from django.contrib.auth import authenticate
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from apps.core.models import AuditLog

@api_view(["POST"])
def login(request):
    email = request.data.get("email")
    password = request.data.get("password")

    user = authenticate(username=email, password=password)

    if not user:
        return Response({"error": "Invalid credentials"}, status=400)

    refresh = RefreshToken.for_user(user)

    AuditLog.objects.create(
        facility=user.facility,
        user=user,
        action="LOGIN",
        model="User",
        object_id=str(user.id),
        metadata={"ip": request.META.get("REMOTE_ADDR")}
    )

    return Response({
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    })


@api_view(["GET"])
def me(request):
    return Response({"user": str(request.user)})