from rest_framework.decorators import action
from rest_framework.response import Response

from apps.clinical.models import ShiftHandover, NursingTask
from apps.clinical.serializers import ShiftHandoverSerializer
from apps.clinical.services import emit_event
from apps.clinical.api.ward_views import (
    GrantProtectedModelViewSet,
    _facility_queryset,
    _require_grant,
)


class ShiftHandoverViewSet(GrantProtectedModelViewSet):
    permission_module = "clinical_nursing"
    serializer_class = ShiftHandoverSerializer

    def get_queryset(self):
        queryset = ShiftHandover.objects.select_related(
            "admission",
            "admission__encounter",
            "incoming_nurse",
            "outgoing_nurse",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    def perform_create(self, serializer):
        handover = serializer.save(outgoing_nurse=self.request.user)

        tasks = NursingTask.objects.filter(
            admission=handover.admission,
            status__in=["PENDING", "IN_PROGRESS"],
        )
        handover.pending_tasks = "\n".join(
            f"- {task.title} ({task.priority})" for task in tasks
        )
        handover.save(update_fields=["pending_tasks"])

        emit_event("shift_handover_created", {
            "handover": handover.id,
            "admission": handover.admission_id,
            "shift": handover.shift,
            "outgoing": str(handover.outgoing_nurse),
            "incoming": str(handover.incoming_nurse),
            "pending_tasks": tasks.count(),
        })

    @action(detail=True, methods=["get"])
    def pending_tasks(self, request, pk=None):
        _require_grant(request, "clinical_nursing", "view")
        handover = self.get_object()

        tasks = NursingTask.objects.filter(
            admission=handover.admission,
            status__in=["PENDING", "IN_PROGRESS"],
        )

        return Response([
            {
                "id": task.id,
                "title": task.title,
                "priority": task.priority,
                "status": task.status,
            }
            for task in tasks
        ])
