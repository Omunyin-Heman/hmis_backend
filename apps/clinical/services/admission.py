from django.db import transaction
from django.utils import timezone

from apps.clinical.models import Admission, Bed, BedAssignment


@transaction.atomic
def assign_bed_to_admission(
    admission: Admission,
    bed: Bed,
    assigned_by=None,
):
    """Reserve an available bed for an approved admission."""

    locked_admission = (
        Admission.objects.select_for_update()
        .select_related("encounter")
        .get(pk=admission.pk)
    )
    locked_bed = (
        Bed.objects.select_for_update(of=("self",))
        .select_related("room__ward")
        .get(pk=bed.pk)
    )

    if not locked_admission.is_active:
        raise ValueError("Cannot allocate a bed to an inactive admission.")

    if locked_admission.status != "APPROVED":
        raise ValueError("Only approved admission requests can receive a bed allocation.")

    if locked_bed.room_id is None or locked_bed.room.ward_id is None:
        raise ValueError("Cannot allocate a bed without a room and ward.")

    encounter_facility_id = locked_admission.encounter.facility_id
    ward_facility_id = locked_bed.room.ward.facility_id

    if not encounter_facility_id or not ward_facility_id:
        raise ValueError("Admission and ward must have verified facility ownership.")

    if encounter_facility_id != ward_facility_id:
        raise ValueError("The destination bed must belong to the encounter facility.")

    if locked_bed.is_occupied or locked_bed.status != "AVAILABLE":
        raise ValueError("Bed is not available for allocation.")

    if BedAssignment.objects.select_for_update().filter(
        bed=locked_bed,
        is_active=True,
    ).exists():
        raise ValueError("Bed already has an active allocation.")

    if BedAssignment.objects.select_for_update().filter(
        admission=locked_admission,
        is_active=True,
    ).exists():
        raise ValueError(
            "Admission already has an active bed allocation; "
            "use the transfer workflow."
        )

    assignment = BedAssignment.objects.create(
        admission=locked_admission,
        bed=locked_bed,
        assigned_by=assigned_by,
        is_active=True,
    )

    locked_bed.status = "RESERVED"
    locked_bed.is_occupied = False
    locked_bed.save(update_fields=["status", "is_occupied"])

    locked_admission.room = locked_bed.room
    locked_admission.status = "ALLOCATED"
    locked_admission.save(update_fields=["room", "status"])

    bed.status = "RESERVED"
    bed.is_occupied = False
    admission.room = locked_bed.room
    admission.status = "ALLOCATED"

    return assignment


@transaction.atomic
def confirm_bed_placement(
    admission: Admission,
    confirmed_by=None,
):
    """Record the patient's physical arrival at the allocated bed."""

    locked_admission = (
        Admission.objects.select_for_update()
        .select_related("encounter")
        .get(pk=admission.pk)
    )

    if not locked_admission.is_active:
        raise ValueError("Cannot place a patient under an inactive admission.")

    if locked_admission.status != "ALLOCATED":
        raise ValueError("Only an allocated admission can be marked as placed.")

    assignment = (
        BedAssignment.objects.select_for_update(of=("self",))
        .filter(admission=locked_admission, is_active=True)
        .select_related("bed__room__ward")
        .order_by("-assigned_at")
        .first()
    )

    if assignment is None:
        raise ValueError("No active bed allocation exists for this admission.")

    bed = Bed.objects.select_for_update().get(pk=assignment.bed_id)
    if bed.room_id is None or bed.room.ward.facility_id is None:
        raise ValueError("The allocated bed has unresolved facility ownership.")

    if (
        not locked_admission.encounter.facility_id
        or bed.room.ward.facility_id != locked_admission.encounter.facility_id
    ):
        raise ValueError("The allocated bed does not belong to the encounter facility.")

    if bed.status != "RESERVED" or bed.is_occupied:
        raise ValueError("The allocated bed is not in a valid reserved state.")

    now = timezone.now()
    assignment.placed_at = now
    assignment.placed_by = confirmed_by
    assignment.save(update_fields=["placed_at", "placed_by"])

    bed.status = "OCCUPIED"
    bed.is_occupied = True
    bed.save(update_fields=["status", "is_occupied"])

    locked_admission.status = "PLACED"
    locked_admission.admission_date = now
    locked_admission.save(update_fields=["status", "admission_date"])

    encounter = locked_admission.encounter
    encounter.status = "ADMITTED"
    encounter.save(update_fields=["status", "updated_at"])

    admission.status = "PLACED"
    admission.admission_date = now
    return assignment


@transaction.atomic
def release_bed_from_admission(admission: Admission):
    """Release every active bed allocation and record its release time."""

    locked_admission = Admission.objects.select_for_update().get(
        pk=admission.pk
    )

    assignments = list(
        BedAssignment.objects.select_for_update()
        .filter(admission=locked_admission, is_active=True)
        .order_by("pk")
    )

    if not assignments:
        return None

    first_released_bed = None

    for assignment in assignments:
        bed = Bed.objects.select_for_update().get(pk=assignment.bed_id)

        assignment.is_active = False
        assignment.released_at = timezone.now()
        assignment.save(update_fields=["is_active", "released_at"])

        bed.is_occupied = False

        # A released reservation or occupied bed becomes available.
        # Preserve cleaning, maintenance and out-of-service states.
        if bed.status in ("OCCUPIED", "RESERVED"):
            bed.status = "AVAILABLE"

        bed.save(update_fields=["is_occupied", "status"])

        if first_released_bed is None:
            first_released_bed = bed

    return first_released_bed
