from django.db.models import Exists, OuterRef
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.clinical.models import Bed, BedAssignment


@api_view(["GET"])
def available_beds(request):
    user = request.user

    beds = Bed.objects.filter(
        status="AVAILABLE",
        is_occupied=False,
        room__is_active=True,
        room__ward__is_active=True,
    )

    # Restrict ordinary users to their own facility.
    if not user.is_superuser:
        if not user.facility_id:
            return Response([])
        beds = beds.filter(room__ward__facility_id=user.facility_id)

    ward_id = request.query_params.get("ward")
    room_id = request.query_params.get("room")

    if ward_id:
        beds = beds.filter(room__ward_id=ward_id)

    if room_id:
        beds = beds.filter(room_id=room_id)

    active_assignments = BedAssignment.objects.filter(
        bed_id=OuterRef("pk"),
        is_active=True,
    )

    beds = (
        beds.annotate(
            has_active_assignment=Exists(active_assignments)
        )
        .filter(has_active_assignment=False)
        .select_related("room", "room__ward")
        .order_by("room__ward__name", "room__room_number", "bed_number")
    )

    data = [
        {
            "id": bed.id,
            "ward": bed.room.ward.name,
            "room": bed.room.room_number,
            "bed": bed.bed_number,
            "type": bed.bed_type,
        }
        for bed in beds
    ]

    return Response(data)