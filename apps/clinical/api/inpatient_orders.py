from django.utils import timezone

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import InpatientOrder
from apps.clinical.serializers import InpatientOrderSerializer

from apps.clinical.services import emit_event


class InpatientOrderViewSet(viewsets.ModelViewSet):

    queryset = (
        InpatientOrder.objects
        .select_related(
            "ordered_by",
            "completed_by",
            "admission",
            "encounter",
        )
        .all()
    )

    serializer_class = InpatientOrderSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):

        order = serializer.save(
            ordered_by=self.request.user,
        )

        emit_event(
            "order_created",
            {
                "order": order.id,
                "type": order.order_type,
                "title": order.title,
            },
        )

    @action(
        detail=True,
        methods=["post"],
    )
    def complete(self, request, pk=None):

        order = self.get_object()

        order.status = "COMPLETED"

        order.completed_by = request.user

        order.completed_at = timezone.now()

        order.save()

        emit_event(
            "order_completed",
            {
                "order": order.id,
                "type": order.order_type,
                "title": order.title,
            },
        )

        return Response(
            {
                "message": "Order completed."
            }
        )

    @action(
        detail=True,
        methods=["post"],
    )
    def cancel(self, request, pk=None):

        order = self.get_object()

        order.status = "CANCELLED"

        order.save()

        emit_event(
            "order_cancelled",
            {
                "order": order.id,
                "title": order.title,
            },
        )

        return Response(
            {
                "message": "Order cancelled."
            }
        )