from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import (
    MedicationAdministration,
)
from apps.clinical.serializers import (
    MedicationAdministrationSerializer,
)
from apps.clinical.services import emit_event


class MedicationAdministrationViewSet(viewsets.ModelViewSet):
    """
    Medication Administration Record (MAR)
    """

    queryset = (
        MedicationAdministration.objects
        .select_related(
            "order",
            "order__encounter",
            "admission",
            "administered_by",
        )
        .all()
    )

    serializer_class = MedicationAdministrationSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=True, methods=["post"])
    def administer(self, request, pk=None):

        medication = self.get_object()

        if medication.status == "GIVEN":
            return Response(
                {"detail": "Medication has already been administered."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        medication.status = "GIVEN"
        medication.administered_time = timezone.now()
        medication.administered_by = request.user
        medication.remarks = request.data.get("remarks", "")
        medication.save()

        emit_event(
            "medication_administered",
            {
                "admission": medication.admission.id,
                "order": medication.order.id,
                "medication": medication.order.item_name,
                "status": medication.status,
                "nurse": str(request.user),
            },
        )

        return Response(
            MedicationAdministrationSerializer(medication).data
        )

    @action(detail=True, methods=["post"])
    def missed(self, request, pk=None):

        medication = self.get_object()

        medication.status = "MISSED"
        medication.administered_by = request.user
        medication.remarks = request.data.get("remarks", "")
        medication.save()

        emit_event(
            "medication_missed",
            {
                "admission": medication.admission.id,
                "order": medication.order.id,
                "medication": medication.order.item_name,
            },
        )

        return Response(
            MedicationAdministrationSerializer(medication).data
        )

    @action(detail=True, methods=["post"])
    def refused(self, request, pk=None):

        medication = self.get_object()

        medication.status = "REFUSED"
        medication.administered_by = request.user
        medication.remarks = request.data.get("remarks", "")
        medication.save()

        emit_event(
            "medication_refused",
            {
                "admission": medication.admission.id,
                "order": medication.order.id,
                "medication": medication.order.item_name,
            },
        )

        return Response(
            MedicationAdministrationSerializer(medication).data
        )

    @action(detail=True, methods=["post"])
    def held(self, request, pk=None):

        medication = self.get_object()

        medication.status = "HELD"
        medication.administered_by = request.user
        medication.remarks = request.data.get("remarks", "")
        medication.save()

        emit_event(
            "medication_held",
            {
                "admission": medication.admission.id,
                "order": medication.order.id,
                "medication": medication.order.item_name,
            },
        )

        return Response(
            MedicationAdministrationSerializer(medication).data
        )

    @action(detail=False, methods=["get"])
    def due(self, request):

        medications = MedicationAdministration.objects.filter(
            status="DUE",
            order__status="ACTIVE",
        ).select_related(
            "order",
            "admission",
        ).select_related(
            "order",
            "admission",
        )

        serializer = MedicationAdministrationSerializer(
            medications,
            many=True,
        )

        return Response(serializer.data)