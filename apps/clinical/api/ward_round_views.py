from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.clinical.models import WardRound
from apps.clinical.serializers import WardRoundSerializer
from apps.clinical.services import emit_event


class WardRoundViewSet(viewsets.ModelViewSet):

    queryset = WardRound.objects.select_related(
        "admission",
        "clinician",
    )

    serializer_class = WardRoundSerializer

    permission_classes = [
        IsAuthenticated,
    ]

    def perform_create(self, serializer):

        round_note = serializer.save(
            clinician=self.request.user,
        )

        emit_event(
            "ward_round_created",
            {
                "round": round_note.id,
                "admission": round_note.admission.id,
                "clinician": str(self.request.user),
                "type": round_note.round_type,
                "assessment": round_note.assessment,
                "next_review": round_note.next_review,
            },
        )