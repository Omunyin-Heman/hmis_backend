from rest_framework.exceptions import ValidationError
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.utils import timezone

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework.viewsets import ModelViewSet

from rest_framework.permissions import IsAuthenticated
from .permissions import IsAdmin, IsAdminOrReadOnly

from .models import Facility, SecurityEvent, UserSession, AuditLog
from .serializers import (
    FacilitySerializer,
    CustomTokenSerializer,
    AuditLogSerializer,
    UserSerializer,
)
from .authentication import EmailTokenObtainPairSerializer

from apps.core.events import send_dashboard_event
from apps.core.permissions import IsAdmin

from apps.core.services import (
    broadcast_security_event,
    detect_threats,
)


from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework.exceptions import PermissionDenied
from rest_framework.views import APIView

from .models import UserAccessGrant
from .permissions import CanManageUserAccessGrants

from .serializers import (
    UserAccessGrantCreateSerializer,
    UserAccessGrantSerializer,
)

User = get_user_model()

class UserViewSet(ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        return User.objects.filter(
            facility=self.request.user.facility
        ).order_by("first_name", "last_name", "email")

    def perform_create(self, serializer):
        serializer.save(facility=self.request.user.facility)

class UserAccessGrantView(APIView):
    permission_classes = [
        IsAuthenticated,
        CanManageUserAccessGrants,
    ]

    def get_target_user(self, request, user_id):
        if not request.user.facility_id:
            raise PermissionDenied(
                "Your account is not assigned to a facility."
            )

        return get_object_or_404(
            User.objects.filter(
                facility_id=request.user.facility_id
            ),
            pk=user_id,
        )

    def get(self, request, user_id):
        target = self.get_target_user(request, user_id)

        grants = UserAccessGrant.objects.filter(
            facility_id=request.user.facility_id,
            user=target,
        ).select_related("granted_by")

        return Response(
            UserAccessGrantSerializer(
                grants,
                many=True,
            ).data
        )

    def post(self, request, user_id):
        target = self.get_target_user(request, user_id)

        serializer = UserAccessGrantCreateSerializer(
            data=request.data
        )
        serializer.is_valid(raise_exception=True)

        module = serializer.validated_data["module"]
        action = serializer.validated_data["action"]

        if (
            module == "access_control"
            and action == "manage"
            and not request.user.is_superuser
        ):
            raise PermissionDenied(
                "Only a superuser may delegate grant-management authority."
            )

        with transaction.atomic():
            grant, created = UserAccessGrant.objects.get_or_create(
                facility_id=request.user.facility_id,
                user=target,
                module=module,
                action=action,
                defaults={
                    "granted_by": request.user,
                },
            )

            if created:
                AuditLog.objects.create(
                    facility_id=request.user.facility_id,
                    user=request.user,
                    action="access_grant_created",
                    model="UserAccessGrant",
                    object_id=str(grant.id),
                    metadata={
                        "target_user_id": target.id,
                        "target_email": target.email,
                        "module": module,
                        "action": action,
                    },
                )

        response_status = (
            status.HTTP_201_CREATED
            if created
            else status.HTTP_200_OK
        )

        return Response(
            UserAccessGrantSerializer(grant).data,
            status=response_status,
        )

    def delete(self, request, user_id, grant_id):
        target = self.get_target_user(request, user_id)

        with transaction.atomic():
            grant = get_object_or_404(
                UserAccessGrant.objects.select_for_update().filter(
                    facility_id=request.user.facility_id,
                    user=target,
                ),
                pk=grant_id,
            )

            if (
                grant.module == "access_control"
                and grant.action == "manage"
                and not request.user.is_superuser
            ):
                raise PermissionDenied(
                    "Only a superuser may revoke grant-management authority."
                )

            AuditLog.objects.create(
                facility_id=request.user.facility_id,
                user=request.user,
                action="access_grant_revoked",
                model="UserAccessGrant",
                object_id=str(grant.id),
                metadata={
                    "target_user_id": target.id,
                    "target_email": target.email,
                    "module": grant.module,
                    "action": grant.action,
                    "grant_id": grant.id,
                },
            )

            grant.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)

class UserAccessGrantBulkView(UserAccessGrantView):
    """Create multiple permissions for one module in a single atomic operation."""

    def post(self, request, user_id):
        target = self.get_target_user(request, user_id)

        module = request.data.get("module")
        actions = request.data.get("actions")

        if not isinstance(actions, list) or not actions:
            raise ValidationError({
                "actions": "Provide a non-empty list of actions."
            })

        if any(not isinstance(action, str) for action in actions):
            raise ValidationError({
                "actions": "Every action must be a string."
            })

        if len(actions) != len(set(actions)):
            raise ValidationError({
                "actions": "Duplicate actions are not allowed."
            })

        validated_actions = []
        for action in actions:
            serializer = UserAccessGrantCreateSerializer(
                data={"module": module, "action": action}
            )
            serializer.is_valid(raise_exception=True)
            validated_actions.append(serializer.validated_data["action"])

        if (
            module == "access_control"
            and "manage" in validated_actions
            and not request.user.is_superuser
        ):
            raise PermissionDenied(
                "Only a superuser may delegate grant-management authority."
            )

        created_grants = []
        existing_grants = []

        with transaction.atomic():
            for action in validated_actions:
                grant, created = UserAccessGrant.objects.get_or_create(
                    facility_id=request.user.facility_id,
                    user=target,
                    module=module,
                    action=action,
                    defaults={"granted_by": request.user},
                )

                if created:
                    AuditLog.objects.create(
                        facility_id=request.user.facility_id,
                        user=request.user,
                        action="access_grant_created",
                        model="UserAccessGrant",
                        object_id=str(grant.id),
                        metadata={
                            "target_user_id": target.id,
                            "target_email": target.email,
                            "module": module,
                            "action": action,
                            "bulk": True,
                        },
                    )
                    created_grants.append(grant)
                else:
                    existing_grants.append(grant)

        all_grants = created_grants + existing_grants

        return Response(
            {
                "module": module,
                "created_count": len(created_grants),
                "existing_count": len(existing_grants),
                "created": UserAccessGrantSerializer(
                    created_grants, many=True
                ).data,
                "existing": UserAccessGrantSerializer(
                    existing_grants, many=True
                ).data,
                "grants": UserAccessGrantSerializer(
                    all_grants, many=True
                ).data,
            },
            status=(
                status.HTTP_201_CREATED
                if created_grants
                else status.HTTP_200_OK
            ),
        )

class UserAccessGrantDetailView(UserAccessGrantView):
    """
    Detail endpoint supports revocation only.
    """

    http_method_names = ["delete", "options"]

# =====================================================
# JWT LOGIN USING EMAIL
# =====================================================

class EmailLoginView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer


# =====================================================
# FACILITY VIEWSET
# =====================================================

class FacilityViewSet(ModelViewSet):
    queryset = Facility.objects.all()
    serializer_class = FacilitySerializer
    permission_classes = [IsAdminOrReadOnly]


# =====================================================
# CUSTOM LOGIN (OPTIONAL)
# =====================================================

@api_view(["POST"])
def login_view(request):
    email = request.data.get("email")
    password = request.data.get("password")

    user = authenticate(
        username=email,
        password=password,
    )

    if not user:
        broadcast_security_event({
            "type": "LOGIN_FAILED",
            "user": email,
            "ip": request.META.get("REMOTE_ADDR"),
            "time": str(timezone.now()),
        })

        return Response(
            {"error": "Invalid credentials"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    threat = detect_threats(user, request)

    if threat:
        broadcast_security_event(threat)

    broadcast_security_event({
        "type": "LOGIN_SUCCESS",
        "user": user.email,
        "ip": request.META.get("REMOTE_ADDR"),
        "time": str(timezone.now()),
    })

    refresh = RefreshToken.for_user(user)

    return Response({
        "access_token": str(refresh.access_token),
        "refresh_token": str(refresh),
        "user": {
            "id": user.id,
            "email": user.email,
            "role": getattr(user, "role", None),
        },
    })


# =====================================================
# OPTIONAL STANDARD JWT LOGIN
# =====================================================

class CustomLoginView(TokenObtainPairView):
    serializer_class = CustomTokenSerializer


# =====================================================
# SOC DASHBOARD METRICS
# =====================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def soc_metrics(request):
    user = request.user

    # Only facility administrators and platform superusers
    # can access SOC metrics.
    if not (user.is_superuser or user.role == "admin"):
        return Response(
            {"detail": "You do not have permission to access SOC metrics."},
            status=status.HTTP_403_FORBIDDEN,
        )

    events = SecurityEvent.objects.all()
    sessions = UserSession.objects.all()

    # Facility administrators can only view their own facility.
    # Platform superusers retain system-wide access.
    if not user.is_superuser:
        if not user.facility_id:
            return Response(
                {"detail": "Your account is not assigned to a facility."},
                status=status.HTTP_403_FORBIDDEN,
            )

        events = events.filter(user__facility_id=user.facility_id)
        sessions = sessions.filter(user__facility_id=user.facility_id)

    return Response({
        "logins_today": events.filter(
            event_type="LOGIN_SUCCESS"
        ).count(),

        "failed_logins": events.filter(
            event_type="LOGIN_FAILED"
        ).count(),

        "active_users": sessions.filter(
            is_active=True
        ).count(),
    })
# =====================================================
# AUDIT LOGS
# =====================================================
@api_view(["GET"])
@permission_classes([IsAdmin])
def audit_logs(request):
    facility = request.user.facility

    if facility is None:
        return Response(
            {
                "error": "Your user account is not assigned to a facility."
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    logs = (
        AuditLog.objects
        .select_related("user", "facility")
        .filter(facility=facility)
        .order_by("-timestamp")
    )

    serializer = AuditLogSerializer(logs, many=True)

    return Response(serializer.data)

from .access_catalogue import get_access_catalogue


@api_view(["GET"])
@permission_classes([IsAuthenticated, CanManageUserAccessGrants])
def access_catalogue(request):
    return Response(get_access_catalogue())
