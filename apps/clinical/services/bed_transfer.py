from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.clinical.models import Admission, Bed, BedAssignment, Encounter
from apps.core.models import AuditLog

from .events import emit_event


def _require_transfer_actor(actor):
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise ValidationError("An authenticated staff member is required.")


def _get_admission_facility_id(admission):
    encounter = Encounter.objects.only("id", "facility_id").get(
        pk=admission.encounter_id
    )
    if not encounter.facility_id:
        raise ValidationError(
            "The admission encounter has no verified facility ownership."
        )
    return encounter.facility_id


def _get_bed_facility_id(bed):
    if not bed.room_id or bed.room is None:
        raise ValidationError("The selected bed has no room.")

    ward = bed.room.ward
    if ward is None or not ward.facility_id:
        raise ValidationError(
            "The bed's ward has no verified facility ownership."
        )

    return ward.facility_id


def _validate_bed_facility(bed, facility_id):
    if _get_bed_facility_id(bed) != facility_id:
        raise ValidationError(
            "The bed must belong to the admission's facility."
        )


def _lock_beds(bed_ids):
    return {
        bed.pk: bed
        for bed in (
            Bed.objects.select_for_update(of=("self",))
            .select_related("room__ward")
            .filter(pk__in=bed_ids)
            .order_by("pk")
        )
    }


@transaction.atomic
def transfer_patient_to_bed(
    admission: Admission,
    new_bed: Bed,
    assigned_by=None,
    reason: str = "",
):
    """Reserve a destination bed without releasing the patient's current bed."""

    _require_transfer_actor(assigned_by)

    if not isinstance(reason, str):
        raise ValidationError("Transfer reason must be text.")

    reason = reason.strip()
    if len(reason) > 255:
        raise ValidationError("Transfer reason cannot exceed 255 characters.")

    locked_admission = Admission.objects.select_for_update().get(
        pk=admission.pk
    )

    if not locked_admission.is_active:
        raise ValidationError("Admission is not active.")

    if locked_admission.status != "PLACED":
        raise ValidationError(
            "Only a patient with a confirmed placement can be transferred."
        )

    facility_id = _get_admission_facility_id(locked_admission)

    active_assignments = list(
        BedAssignment.objects.select_for_update()
        .filter(admission=locked_admission, is_active=True)
        .order_by("pk")
    )

    placed_assignments = [
        item for item in active_assignments if item.placed_at is not None
    ]
    pending_assignments = [
        item for item in active_assignments if item.placed_at is None
    ]

    if pending_assignments:
        raise ValidationError(
            "A bed transfer is already awaiting placement confirmation."
        )

    if len(placed_assignments) != 1 or len(active_assignments) != 1:
        raise ValidationError(
            "Transfer requires exactly one active, confirmed bed assignment."
        )

    source_assignment = placed_assignments[0]

    locked_beds = _lock_beds({source_assignment.bed_id, new_bed.pk})
    source_bed = locked_beds.get(source_assignment.bed_id)
    destination = locked_beds.get(new_bed.pk)

    if source_bed is None:
        raise ValidationError("The current assigned bed no longer exists.")

    if destination is None:
        raise ValidationError("Selected destination bed does not exist.")

    _validate_bed_facility(source_bed, facility_id)
    _validate_bed_facility(destination, facility_id)

    if not source_bed.is_occupied or source_bed.status != "OCCUPIED":
        raise ValidationError(
            "The patient's current bed is not in a confirmed occupied state."
        )

    if destination.is_occupied or destination.status != "AVAILABLE":
        raise ValidationError("Selected destination bed is not available.")

    if BedAssignment.objects.filter(
        bed=destination, is_active=True
    ).exists():
        raise ValidationError(
            "The destination bed already has an active allocation."
        )

    assignment = BedAssignment.objects.create(
        admission=locked_admission,
        bed=destination,
        assigned_by=assigned_by,
        transfer_reason=reason,
        is_active=True,
    )

    destination.status = "RESERVED"
    destination.is_occupied = False
    destination.save(update_fields=["status", "is_occupied"])

    AuditLog.objects.create(
        facility_id=facility_id,
        user=assigned_by,
        action="bed_transfer_allocated",
        model="BedAssignment",
        object_id=str(assignment.pk),
        metadata={
            "admission_id": locked_admission.pk,
            "source_assignment_id": source_assignment.pk,
            "source_bed_id": source_bed.pk,
            "destination_bed_id": destination.pk,
            "status": "RESERVED",
        },
    )

    emit_event(
        "bed_transfer_allocated",
        {
            "admission": locked_admission.pk,
            "assignment": assignment.pk,
            "source_bed": source_bed.pk,
            "destination_bed": destination.pk,
            "status": "RESERVED",
        },
    )

    return assignment


@transaction.atomic
def confirm_bed_transfer(
    admission: Admission,
    assignment_id: int,
    confirmed_by=None,
):
    """Confirm physical arrival, then release the source bed."""

    _require_transfer_actor(confirmed_by)

    locked_admission = Admission.objects.select_for_update().get(
        pk=admission.pk
    )

    if not locked_admission.is_active:
        raise ValidationError("Admission is not active.")

    if locked_admission.status != "PLACED":
        raise ValidationError(
            "Only an actively placed admission can confirm a bed transfer."
        )

    facility_id = _get_admission_facility_id(locked_admission)

    active_assignments = list(
        BedAssignment.objects.select_for_update()
        .filter(admission=locked_admission, is_active=True)
        .order_by("pk")
    )

    pending_assignments = [
        item for item in active_assignments if item.placed_at is None
    ]
    placed_assignments = [
        item for item in active_assignments if item.placed_at is not None
    ]

    if len(pending_assignments) != 1 or len(placed_assignments) != 1:
        raise ValidationError(
            "Confirmation requires one pending destination and one current placement."
        )

    destination_assignment = pending_assignments[0]
    source_assignment = placed_assignments[0]

    if destination_assignment.pk != assignment_id:
        raise ValidationError(
            "The specified assignment is not the pending transfer destination."
        )

    locked_beds = _lock_beds({
        source_assignment.bed_id,
        destination_assignment.bed_id,
    })

    source_bed = locked_beds.get(source_assignment.bed_id)
    destination = locked_beds.get(destination_assignment.bed_id)

    if source_bed is None or destination is None:
        raise ValidationError("A source or destination bed no longer exists.")

    _validate_bed_facility(source_bed, facility_id)
    _validate_bed_facility(destination, facility_id)

    if not source_bed.is_occupied or source_bed.status != "OCCUPIED":
        raise ValidationError(
            "The source bed is not in a confirmed occupied state."
        )

    if destination.is_occupied or destination.status != "RESERVED":
        raise ValidationError(
            "The destination bed is not reserved and ready for placement."
        )

    now = timezone.now()

    destination_assignment.placed_at = now
    destination_assignment.placed_by = confirmed_by
    destination_assignment.save(
        update_fields=["placed_at", "placed_by"]
    )

    source_assignment.is_active = False
    source_assignment.released_at = now
    source_assignment.save(update_fields=["is_active", "released_at"])

    source_bed.is_occupied = False
    source_bed.status = "AVAILABLE"
    source_bed.save(update_fields=["is_occupied", "status"])

    destination.is_occupied = True
    destination.status = "OCCUPIED"
    destination.save(update_fields=["is_occupied", "status"])

    locked_admission.room = destination.room
    locked_admission.save(update_fields=["room"])

    AuditLog.objects.create(
        facility_id=facility_id,
        user=confirmed_by,
        action="bed_transfer_confirmed",
        model="BedAssignment",
        object_id=str(destination_assignment.pk),
        metadata={
            "admission_id": locked_admission.pk,
            "source_assignment_id": source_assignment.pk,
            "source_bed_id": source_bed.pk,
            "destination_assignment_id": destination_assignment.pk,
            "destination_bed_id": destination.pk,
            "status": "PLACED",
        },
    )

    emit_event(
        "bed_transfer_confirmed",
        {
            "admission": locked_admission.pk,
            "source_bed": source_bed.pk,
            "destination_bed": destination.pk,
            "status": "PLACED",
        },
    )

    return destination_assignment
