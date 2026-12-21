# apps/clinical/api/views.py
from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.clinical.services.admission import release_bed_from_admission
from apps.clinical.models import (
    Encounter,
    ClinicalOrder,
    Admission,
    Bed,
    BedAssignment
)

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def start_consultation(request):
    encounter_id = request.data.get("encounter")

    encounter_queryset = Encounter.objects.filter(id=encounter_id)
    if not request.user.is_superuser:
        facility_id = getattr(request.user, "facility_id", None)
        if not facility_id:
            encounter_queryset = encounter_queryset.none()
        else:
            encounter_queryset = encounter_queryset.filter(
                facility_id=facility_id
            )

    encounter = get_object_or_404(encounter_queryset)

    encounter.status = "CONSULTATION"
    encounter.save()

    return Response({"message": "Consultation started"})

@api_view(["POST"])
def create_order(request):
    ClinicalOrder.objects.create(
        encounter_id=request.data.get("encounter"),
        order_type=request.data.get("type"),
        item_name=request.data.get("item"),
    )

    return Response({"message": "Order created"})

@api_view(["POST"])
def admit_patient(request):
    encounter = get_object_or_404(
        Encounter, id=request.data.get("encounter")
    )

    if hasattr(encounter, "admission"):
        return Response({"error": "Already admitted"}, status=400)

    admission = Admission.objects.create(encounter=encounter)

    encounter.status = "ADMITTED"
    encounter.save()

    return Response({
        "message": "Patient admitted",
        "admission_id": admission.id
    })

@api_view(["POST"])
def assign_bed(request):
    admission = get_object_or_404(
        Admission, id=request.data.get("admission")
    )

    bed = get_object_or_404(Bed, id=request.data.get("bed"))

    if bed.is_occupied:
        return Response({"error": "Bed occupied"}, status=400)

    BedAssignment.objects.create(
        admission=admission,
        bed=bed
    )

    bed.is_occupied = True
    bed.save()

    return Response({"message": "Bed assigned"})

@api_view(["POST"])
def generate_bill(request):
    encounter_id = request.data.get("encounter")

    # Placeholder
    return Response({
        "message": "Billing triggered",
        "encounter": encounter_id
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def discharge_patient(request):
    from rest_framework.exceptions import PermissionDenied
    from apps.core.models import AuditLog, UserAccessGrant
    from apps.clinical.models import DietOrder, DischargePlan
    from apps.clinical.services.discharge import DEFAULT_CHECKLIST

    encounter = get_object_or_404(
        Encounter.objects.select_for_update(),
        id=request.data.get("encounter"),
    )

    facility_id = encounter.facility_id
    if not facility_id:
        raise PermissionDenied(
            "Discharge requires verified encounter facility ownership."
        )

    user = request.user
    if not user.is_superuser:
        if getattr(user, "facility_id", None) != facility_id:
            raise PermissionDenied(
                "You may only discharge patients at your assigned facility."
            )

        allowed = UserAccessGrant.objects.filter(
            facility_id=facility_id,
            user_id=user.pk,
            module="clinical_admissions",
            action="discharge",
        ).exists()

        if not allowed:
            raise PermissionDenied(
                "You do not have the clinical_admissions.discharge permission."
            )

    admission = (
        Admission.objects.select_for_update()
        .filter(encounter=encounter)
        .first()
    )

    if admission is None:
        return Response(
            {"error": "No admission exists for this encounter."},
            status=400,
        )

    if not admission.is_active or admission.status != "PLACED":
        return Response(
            {"error": "Only an active, physically placed admission can be discharged."},
            status=400,
        )

    if encounter.status != "ADMITTED":
        return Response(
            {"error": "Encounter is not in the admitted state."},
            status=400,
        )

    from apps.clinical.models import (
        DischargeChecklist,
        DischargeBarrier,
        MedicationReconciliation,
    )

    # A discharge plan must be explicitly reviewed and marked READY.
    plan = (
        DischargePlan.objects.select_for_update()
        .filter(admission=admission)
        .first()
    )

    if plan is None:
        return Response(
            {"error": "A discharge plan must be created before discharge."},
            status=400,
        )

    if plan.status != "READY":
        return Response(
            {"error": "The discharge plan must be marked READY before discharge."},
            status=400,
        )

    # All required checklist items must be completed.
    required_items = [
        item for item in DEFAULT_CHECKLIST
        if plan.transport_required or item != "Transport arranged"
    ]

    checklist_rows = list(
        DischargeChecklist.objects.filter(
            plan=plan,
            item__in=required_items,
        ).values("item", "completed")
    )

    existing_items = {row["item"] for row in checklist_rows}
    missing_items = [
        item for item in required_items
        if item not in existing_items
    ]
    incomplete_items = [
        row["item"] for row in checklist_rows
        if not row["completed"]
    ]

    if missing_items or incomplete_items:
        return Response(
            {
                "error": "Every required discharge checklist item must exist and be completed.",
                "missing_items": missing_items,
                "incomplete_items": incomplete_items,
            },
            status=400,
        )
    # No unresolved clinical or operational barriers may remain.
    if DischargeBarrier.objects.filter(
        plan=plan,
        resolved=False,
    ).exists():
        return Response(
            {"error": "Resolve all discharge barriers before discharging the patient."},
            status=400,
        )

    # Medication reconciliation must be completed and approved.
    reconciliation = MedicationReconciliation.objects.filter(
        admission=admission,
    ).first()

    if reconciliation is None or reconciliation.status != "APPROVED":
        return Response(
            {"error": "Medication reconciliation must be approved before discharge."},
            status=400,
        )
    discharge_time = timezone.now()

    release_bed_from_admission(admission)

    admission.status = "DISCHARGED"
    admission.is_active = False
    admission.discharge_date = discharge_time
    admission.save(
        update_fields=["status", "is_active", "discharge_date"]
    )

    encounter.status = "CLOSED"
    encounter.end_time = discharge_time
    encounter.save(update_fields=["status", "end_time", "updated_at"])

    stopped_diet_orders = DietOrder.objects.filter(
        admission=admission,
        status="ACTIVE",
    ).update(status="STOPPED")

    DischargePlan.objects.filter(admission=admission).update(
        status="DISCHARGED"
    )

    AuditLog.objects.create(
        facility_id=facility_id,
        user=user,
        action="patient_discharged",
        model="Admission",
        object_id=str(admission.pk),
        metadata={
            "encounter_id": encounter.pk,
            "admission_id": admission.pk,
            "status": "DISCHARGED",
            "stopped_diet_orders": stopped_diet_orders,
        },
    )

    return Response({
        "message": "Patient discharged successfully.",
        "admission_id": admission.pk,
        "status": "DISCHARGED",
    })
