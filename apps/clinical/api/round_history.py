from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.clinical.models import Admission


@api_view(["GET"])
def ward_round_history(request, admission_id):

    admission = Admission.objects.get(pk=admission_id)

    rounds = admission.ward_rounds.select_related(
        "clinician"
    )

    data = []

    for round_note in rounds:

        data.append(
            {
                "id": round_note.id,
                "type": round_note.round_type,
                "clinician": str(round_note.clinician),
                "assessment": round_note.assessment,
                "plan": round_note.plan,
                "orders": round_note.orders,
                "next_review": round_note.next_review,
                "created_at": round_note.created_at,
            }
        )

    return Response(data)