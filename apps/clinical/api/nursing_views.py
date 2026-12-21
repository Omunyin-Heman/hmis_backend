from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import NursingTask
from apps.clinical.serializers import NursingTaskSerializer
from apps.clinical.services import emit_event


class NursingTaskViewSet(viewsets.ModelViewSet):

    queryset = NursingTask.objects.select_related(
        "admission",
        "assigned_to",
        "completed_by",
    )

    serializer_class = NursingTaskSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):

        task = serializer.save()

        emit_event(
            "nursing_task_created",
            {
                "task": task.id,
                "title": task.title,
                "admission": task.admission.id,
                "priority": task.priority,
            },
        )

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):

        task = self.get_object()

        task.status = "IN_PROGRESS"

        task.assigned_to = request.user

        task.save()

        emit_event(
            "nursing_task_started",
            {
                "task": task.id,
                "title": task.title,
                "nurse": str(request.user),
            },
        )

        return Response(
            NursingTaskSerializer(task).data
        )

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):

        task = self.get_object()

        task.status = "DONE"

        task.completed_by = request.user

        task.completed_at = timezone.now()

        task.save()

        emit_event(
            "nursing_task_completed",
            {
                "task": task.id,
                "title": task.title,
                "nurse": str(request.user),
            },
        )

        return Response(
            NursingTaskSerializer(task).data
        )

    @action(detail=False, methods=["get"])
    def my_tasks(self, request):

        tasks = NursingTask.objects.filter(
            assigned_to=request.user,
            status__in=[
                "PENDING",
                "IN_PROGRESS",
            ],
        )

        serializer = NursingTaskSerializer(
            tasks,
            many=True,
        )

        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def pending(self, request):

        tasks = NursingTask.objects.filter(
            status="PENDING",
        )

        serializer = NursingTaskSerializer(
            tasks,
            many=True,
        )

        return Response(serializer.data)