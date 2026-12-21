from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.clinical.models import Admission


@api_view(["GET"])
def ward_list(request):

    admissions = Admission.objects.select_related(
        "encounter__patient"
    ).filter(
        status="ADMITTED"
    )

    results = []

    for admission in admissions:

        latest = admission.ward_rounds.first()

        results.append(
            {
                "admission": admission.id,
                "patient": str(admission.encounter.patient),
                "ward": str(admission.bed.room.ward) if admission.bed else None,
                "bed": str(admission.bed) if admission.bed else None,
                "last_round": latest.created_at if latest else None,
                "next_review": latest.next_review if latest else None,
            }
        )

    return Response(results)