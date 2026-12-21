from rest_framework import viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrFinance
from .dashboard import get_dashboard_data
from .models import Bill, Payment
from .serializers import BillSerializer, PaymentSerializer


@api_view(["GET"])
@permission_classes([IsAdminOrFinance])
def finance_dashboard(request):
    facility_id = getattr(request.user, "facility_id", None)
    return Response(get_dashboard_data(facility_id))


class BillViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = BillSerializer
    permission_classes = [IsAdminOrFinance]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)
        if facility_id is None:
            return Bill.objects.none()
        return (
            Bill.objects.filter(facility_id=facility_id)
            .select_related("patient", "encounter")
            .prefetch_related("items", "payments")
            .order_by("-created_at")
        )


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAdminOrFinance]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)
        if facility_id is None:
            return Payment.objects.none()
        return (
            Payment.objects.filter(bill__facility_id=facility_id)
            .select_related("bill", "bill__patient")
            .order_by("-paid_at")
        )
