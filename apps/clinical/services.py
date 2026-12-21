from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from django.db import transaction
from django.utils import timezone

from .models import (
    Admission,
    Bed,
    BedAssignment,
)

from apps.clinical.models import DischargeChecklist



def broadcast_event(encounter_id, data):
    channel_layer = get_channel_layer()

    async_to_sync(channel_layer.group_send)(
        f"icu_{encounter_id}",
        {
            "type": "clinical_event",
            "data": data
        }
    )


def emit_event(encounter, event_type, title, data=None):
    from .models import ClinicalEvent

    event = ClinicalEvent.objects.create(
        encounter=encounter,
        event_type=event_type,
        title=title,
        data=data or {}
    )

    # 🔥 send to websocket
    broadcast_event(encounter.id, {
        "type": event_type,
        "title": title,
        "data": data
    })

    return event

class BedAlreadyOccupied(Exception):
    pass


class NoActiveAdmission(Exception):
    pass


@transaction.atomic
def assign_bed_to_admission(admission: Admission, bed: Bed):

    if not admission.is_active:
        raise NoActiveAdmission("Admission is inactive.")

    if bed.is_occupied:
        raise BedAlreadyOccupied("Bed is already occupied.")

    # Release any previous active bed assignment
    active_assignment = (
        BedAssignment.objects.filter(
            admission=admission,
            is_active=True,
        )
        .select_related("bed")
        .first()
    )

    if active_assignment:
        old_bed = active_assignment.bed

        old_bed.is_occupied = False
        old_bed.status = "AVAILABLE"
        old_bed.save()

        active_assignment.is_active = False
        active_assignment.released_at = timezone.now()
        active_assignment.save()

    # Occupy the new bed
    bed.is_occupied = True
    bed.status = "OCCUPIED"
    bed.save()

    assignment = BedAssignment.objects.create(
        admission=admission,
        bed=bed,
    )

    return assignment


@transaction.atomic
def release_bed_from_admission(admission: Admission):

    assignment = (
        BedAssignment.objects.filter(
            admission=admission,
            is_active=True,
        )
        .select_related("bed")
        .first()
    )

    if assignment is None:
        return None

    assignment.is_active = False
    assignment.released_at = timezone.now()
    assignment.save()

    bed = assignment.bed
    bed.is_occupied = False
    bed.status = "AVAILABLE"
    bed.save()

    return assignment

def create_default_discharge_checklist(plan):
    """
    Automatically create the standard discharge checklist
    for every discharge plan.
    """

    checklist = [
        "Consultant approved discharge",
        "Nursing clearance completed",
        "Medication reconciliation completed",
        "Discharge prescription prepared",
        "Pharmacy dispensed medication",
        "Laboratory results reviewed",
        "Radiology results reviewed",
        "Nutrition counselling completed",
        "Physiotherapy review completed",
        "Billing cleared",
        "Insurance approved",
        "Follow-up appointment booked",
        "Patient education completed",
        "Discharge summary printed",
    ]

    for item in checklist:
        DischargeChecklist.objects.create(
            plan=plan,
            item=item,
        )