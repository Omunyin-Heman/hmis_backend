from django.db.models import Q
from rest_framework import viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrFinance, IsClaims
from .models import Claim, InsuranceProvider, InsurancePlan
from .serializers import (
    ClaimSerializer,
    InsuranceProviderSerializer,
    InsurancePlanSerializer,
)
from .analytics import get_insurance_analytics
from .services import (
    get_overdue_claims,
    insurer_performance,
    expected_payout,
    get_avg_settlement_time,
)


INSURANCE_ANALYTICS_PERMISSIONS = [IsAdminOrFinance | IsClaims]


# =========================
# CLAIM VIEWSET (NOT ROUTED)
# =========================
class ClaimViewSet(viewsets.ModelViewSet):
    queryset = Claim.objects.all()
    serializer_class = ClaimSerializer


class InsuranceConfigurationPermission(BasePermission):
    """Facility users may read visible records; only authorized users configure."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if not user.facility_id:
            return False
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return user.role in ("admin", "finance")


class InsuranceProviderViewSet(viewsets.ModelViewSet):
    serializer_class = InsuranceProviderSerializer
    permission_classes = [InsuranceConfigurationPermission]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            queryset = InsuranceProvider.objects.all()
        elif self.action in ("update", "partial_update", "destroy"):
            queryset = InsuranceProvider.objects.filter(facility_id=user.facility_id)
        else:
            queryset = InsuranceProvider.objects.filter(
                Q(facility_id=user.facility_id) | Q(facility__isnull=True)
            )

        if self.action == "list":
            queryset = queryset.filter(is_active=True)
        return queryset.order_by("name")

    def perform_create(self, serializer):
        facility = None if self.request.user.is_superuser else self.request.user.facility
        serializer.save(facility=facility)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])


class InsurancePlanViewSet(viewsets.ModelViewSet):
    serializer_class = InsurancePlanSerializer
    permission_classes = [InsuranceConfigurationPermission]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            queryset = InsurancePlan.objects.all()
        elif self.action in ("update", "partial_update", "destroy"):
            queryset = InsurancePlan.objects.filter(
                facility_id=user.facility_id,
                provider__facility_id=user.facility_id,
            )
        else:
            queryset = InsurancePlan.objects.filter(
                Q(
                    facility_id=user.facility_id,
                    provider__facility_id=user.facility_id,
                )
                | Q(facility__isnull=True, provider__facility__isnull=True)
            )

        queryset = queryset.select_related("provider")
        if self.action == "list":
            queryset = queryset.filter(is_active=True)

        provider_id = self.request.query_params.get("provider")
        if provider_id:
            queryset = queryset.filter(provider_id=provider_id)
        return queryset.order_by("provider__name", "name")

    def perform_create(self, serializer):
        facility = None if self.request.user.is_superuser else self.request.user.facility
        serializer.save(facility=facility)

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])


@api_view(["GET"])
@permission_classes(INSURANCE_ANALYTICS_PERMISSIONS)
def insurance_dashboard(request):
    """
    Return insurance analytics for the authenticated user's facility.
    """
    data = get_insurance_analytics(
        facility_id=request.user.facility_id
    )
    return Response(data)


# =========================
# ADVANCED ANALYTICS DASHBOARD
# =========================
@api_view(["GET"])
@permission_classes(INSURANCE_ANALYTICS_PERMISSIONS)
def insurance_analytics_dashboard(request):
    """
    Return detailed insurance performance for the user's facility.
    """
    facility_id = request.user.facility_id

    overdue = get_overdue_claims(facility_id=facility_id)
    performance = insurer_performance(facility_id=facility_id)
    payout = expected_payout(facility_id=facility_id)
    avg_time = get_avg_settlement_time(facility_id=facility_id)

    return Response({
        "overdue_claims": overdue.count(),
        "expected_payout": payout,
        "insurer_performance": list(performance),
        "avg_settlement_time": avg_time,
    })
