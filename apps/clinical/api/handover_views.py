from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.clinical.models import (
    ShiftHandover,
    NursingTask,
)

from apps.clinical.serializers import (
    ShiftHandoverSerializer,
)

from apps.clinical.services import emit_event


class ShiftHandoverViewSet(viewsets.ModelViewSet):

    queryset = ShiftHandover.objects.select_related(
        "admission",
        "incoming_nurse",
        "outgoing_nurse",
    )

    serializer_class = ShiftHandoverSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):

        handover = serializer.save(
            outgoing_nurse=self.request.user,
        )

        tasks = NursingTask.objects.filter(
            admission=handover.admission,
            status__in=[
                "PENDING",
                "IN_PROGRESS",
            ],
        )

        handover.pending_tasks = "\n".join(
            [
                f"• {task.title} ({task.priority})"
                for task in tasks
            ]
        )

        handover.save(update_fields=["pending_tasks"])

        emit_event(
            "shift_handover_created",
            {
                "handover": handover.id,
                "admission": handover.admission.id,
                "shift": handover.shift,
                "outgoing": str(handover.outgoing_nurse),
                "incoming": str(handover.incoming_nurse),
                "pending_tasks": tasks.count(),
            },
        )

    @action(detail=True, methods=["get"])
    def pending_tasks(self, request, pk=None):

        handover = self.get_object()

        tasks = NursingTask.objects.filter(
            admission=handover.admission,
            status__in=[
                "PENDING",
                "IN_PROGRESS",
            ],
        )

        return Response(
            [
                {
                    "id": task.id,
                    "title": task.title,
                    "priority": task.priority,
                    "status": task.status,
                }
                for task in tasks
            ]
        )