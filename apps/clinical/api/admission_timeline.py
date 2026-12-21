from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import (
    Admission,
    BedAssignment,
    ClinicalEvent,
    WardRound,
    InpatientOrder,
)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admission_timeline(request, admission_id):

    admission = (
        Admission.objects
        .select_related(
            "encounter",
            "encounter__patient",
        )
        .prefetch_related(
            "orders",
            "ward_rounds",
            "bed_assignments",
        )
        .get(pk=admission_id)
    )

    timeline = []

    #
    # Admission
    #
    timeline.append(
        {
            "type": "admission",
            "title": "Patient admitted",
            "time": admission.admission_date,
            "data": {},
        }
    )

    #
    # Bed assignments
    #
    assignments = (
        BedAssignment.objects
        .filter(
            admission=admission,
        )
        .select_related(
            "bed",
            "bed__room",
            "bed__room__ward",
        )
    )

    for assignment in assignments:

        timeline.append(
            {
                "type": "bed_assignment",
                "title": f"Assigned to {assignment.bed.room.ward.name}",
                "time": assignment.assigned_at,
                "data": {
                    "room": assignment.bed.room.room_number,
                    "bed": assignment.bed.bed_number,
                    "reason": assignment.transfer_reason,
                },
            }
        )

    #
    # Clinical Events
    #
    events = ClinicalEvent.objects.filter(
        encounter=admission.encounter,
    )

    for event in events:

        timeline.append(
            {
                "type": event.event_type,
                "title": event.title,
                "time": event.created_at,
                "data": event.data,
            }
        )


        #
    # Inpatient Orders
    #
    orders = InpatientOrder.objects.filter(
        admission=admission,
    )

    for order in orders:

        timeline.append(
            {
                "type": "order",
                "title": order.title,
                "time": order.created_at,
                "data": {
                    "order_type": order.order_type,
                    "status": order.status,
                    "priority": order.priority,
                },
            }
        )

    #
    # Ward Rounds
    #
    rounds = WardRound.objects.filter(
        admission=admission,
    ).select_related(
        "clinician",
    )

    for round_note in rounds:

        timeline.append(
            {
                "type": "ward_round",
                "title": round_note.round_type,
                "time": round_note.created_at,
                "data": {
                    "clinician": str(round_note.clinician),
                    "assessment": round_note.assessment,
                    "plan": round_note.plan,
                    "next_review": round_note.next_review,
                },
            }
        )

    #
    # Sort
    #
    timeline.sort(
        key=lambda x: x["time"],
    )

    return Response(timeline)