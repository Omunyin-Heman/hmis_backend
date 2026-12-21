from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.clinical.models import ClinicalOrder
from apps.clinical.serializers import ClinicalOrderSerializer
from apps.clinical.services import generate_mar_schedule


class ClinicalOrderViewSet(viewsets.ModelViewSet):
    queryset = ClinicalOrder.objects.select_related(
        "encounter",
        "admission",
        "ordered_by",
    )

    serializer_class = ClinicalOrderSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):
        order = serializer.save(
            ordered_by=self.request.user,
        )

        # Automatically generate Medication Administration Records
        # for medication orders.
        generate_mar_schedule(order)