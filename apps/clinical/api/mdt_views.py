from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.clinical.models import (
    MDTMeeting,
)

from apps.clinical.serializers import (
    MDTMeetingSerializer,
)

from apps.clinical.services import emit_event


class MDTMeetingViewSet(viewsets.ModelViewSet):

    queryset = MDTMeeting.objects.select_related(
        "admission",
        "chairperson",
    ).prefetch_related(
        "participants",
    )

    serializer_class = MDTMeetingSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):

        meeting = serializer.save(
            chairperson=self.request.user,
        )

        emit_event(
            "mdt_meeting_created",
            {
                "meeting": meeting.id,
                "admission": meeting.admission.id,
                "chairperson": str(self.request.user),
            },
        )