from django.db import transaction
from django.utils import timezone

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.clinical.models import NursingTask
from apps.clinical.serializers import NursingTaskSerializer
from apps.clinical.services import emit_event
from apps.clinical.api.ward_views import (
    GrantProtectedModelViewSet,
    _facility_queryset,
    _require_grant,
)


class NursingTaskViewSet(GrantProtectedModelViewSet):
    permission_module = "clinical_nursing"

    def get_queryset(self):
        queryset = NursingTask.objects.select_related(
            "admission",
            "admission__encounter",
            "assigned_to",
            "completed_by",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    serializer_class = NursingTaskSerializer

    def perform_create(self, serializer):
        task = serializer.save()
        emit_event("nursing_task_created", {
            "task": task.id,
            "title": task.title,
            "admission": task.admission_id,
            "priority": task.priority,
        })

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def start(self, request, pk=None):
        _require_grant(request, "clinical_nursing", "update")
        task = self.get_object()
        task = NursingTask.objects.select_for_update().get(pk=task.pk)

        if task.status != "PENDING":
            raise ValidationError({
                "status": "Only pending nursing tasks can be started."
            })

        task.status = "IN_PROGRESS"
        task.assigned_to = request.user
        task.save(update_fields=["status", "assigned_to"])

        emit_event("nursing_task_started", {
            "task": task.id,
            "title": task.title,
            "nurse": str(request.user),
        })
        return Response(self.get_serializer(task).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def complete(self, request, pk=None):
        _require_grant(request, "clinical_nursing", "update")
        task = self.get_object()
        task = NursingTask.objects.select_for_update().get(pk=task.pk)

        if task.status != "IN_PROGRESS":
            raise ValidationError({
                "status": "Only in-progress nursing tasks can be completed."
            })

        task.status = "DONE"
        task.completed_by = request.user
        task.completed_at = timezone.now()
        task.save(update_fields=[
            "status", "completed_by", "completed_at",
        ])

        emit_event("nursing_task_completed", {
            "task": task.id,
            "title": task.title,
            "nurse": str(request.user),
        })
        return Response(self.get_serializer(task).data)

    @action(detail=False, methods=["get"])
    def my_tasks(self, request):
        _require_grant(request, "clinical_nursing", "view")
        tasks = self.get_queryset().filter(
            assigned_to=request.user,
            status__in=["PENDING", "IN_PROGRESS"],
        )
        return Response(self.get_serializer(tasks, many=True).data)

    @action(detail=False, methods=["get"])
    def pending(self, request):
        _require_grant(request, "clinical_nursing", "view")
        tasks = self.get_queryset().filter(status="PENDING")
        return Response(self.get_serializer(tasks, many=True).data)
