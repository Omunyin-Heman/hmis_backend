from django.shortcuts import get_object_or_404, render
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import transaction
from django.db.models import Count, Q

from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.views import APIView

from apps.core.permissions import IsDoctor, IsAdminOrFinance
from apps.realtime.utils import send_dashboard_event
from .services.medication_safety import MedicationSafetyEngine
from .services.pharmacy_intelligence import PharmacyIntelligence
from .services.who_icd11 import search_who_icd11, WHOICD11Error


from apps.clinical.models import (
    Encounter,
    Vital,
    Diagnosis,
    Treatment,
    ClinicalNote,
    Procedure,
    Referral,
    NursingAssessment,
    Immunization,
    ClinicalAttachment,
    FollowUp,
    Admission,
    Bed,
    BedAssignment,
    ClinicalEvent,
    ICD10,
    Prescription,
)

from apps.patients.models import Patient, Allergy
from apps.pharmacy.models import DrugInteraction

from .serializers import (
    EncounterSerializer,
    VitalSerializer,
    DiagnosisSerializer,
    TreatmentSerializer,
    ClinicalNoteSerializer,
    ProcedureSerializer,
    ReferralSerializer,
    NursingAssessmentSerializer,
    ImmunizationSerializer,
    ClinicalAttachmentSerializer,
    FollowUpSerializer,
    PrescriptionSerializer,
)

from .services import (
    assign_bed_to_admission,
    release_bed_from_admission,
    emit_event,
    broadcast_event,
)

from .intelligence.engine import run_clinical_intelligence
from apps.core.events import send_dashboard_event
from .services import transfer_patient_to_bed
from django.shortcuts import get_object_or_404
from apps.clinical.models import Admission, Bed
from .serializers import BedAssignmentHistorySerializer
from .models import BedAssignment
from rest_framework import viewsets

from apps.clinical.models import DischargePlan
from apps.clinical.serializers import DischargePlanSerializer
from apps.clinical.services import create_default_discharge_checklist
from apps.clinical.api.ward_views import _require_grant



# ======================================================
# ICD SEARCH
# ======================================================

@api_view(["GET"])
def icd10_search(request):
    q = request.GET.get("q", "")

    results = ICD10.objects.filter(
        name__icontains=q
    )[:10]

    return Response([
        {
            "code": i.code,
            "name": i.name,
        }
        for i in results
    ])


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def icd11_search(request):
    query = (request.query_params.get("q") or "").strip()

    if not query:
        return Response(
            {"detail": "Enter at least 1 character to search ICD-11."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if len(query) > 120:
        return Response(
            {"detail": "Search query must not exceed 120 characters."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        results = search_who_icd11(query)
    except WHOICD11Error as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return Response({
        "classification": "ICD-11 MMS",
        "release": __import__("django.conf", fromlist=["settings"]).settings.WHO_ICD_RELEASE,
        "results": results,
    })


# ======================================================
# START CONSULTATION
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def start_consultation(request):

    patient = get_object_or_404(
        Patient,
        id=request.data.get("patient_id"),
    )

    facility_id = getattr(request.user, "facility_id", None)
    if not facility_id:
        return Response(
            {"detail": "Your account is not assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    encounter = Encounter.objects.create(
        patient=patient,
        doctor=request.user,
        facility_id=facility_id,
        created_by=request.user,
        encounter_type="OPD",
        status="CONSULTATION",
    )

    send_dashboard_event(
        "consultation_started",
        {
            "encounter": encounter.id,
            "patient": str(patient),
        },
    )

    return Response({
        "encounter_id": encounter.id
    })

# ======================================================
# END CONSULTATION
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def end_consultation(request, encounter_id):

    encounter_queryset = Encounter.objects.filter(
        id=encounter_id
    )
    if not request.user.is_superuser:
        facility_id = getattr(request.user, "facility_id", None)
        if not facility_id:
            encounter_queryset = encounter_queryset.none()
        else:
            encounter_queryset = encounter_queryset.filter(
                facility_id=facility_id
            )

    encounter = get_object_or_404(encounter_queryset)

    encounter.status = "CLOSED"
    encounter.end_time = timezone.now()
    encounter.save()

    send_dashboard_event(
        "consultation_closed",
        {
            "encounter": encounter.id,
            "patient": str(encounter.patient),
        },
    )

    return Response({
        "message": "Consultation Closed"
    })


# ======================================================
# TIMELINE
# ======================================================

@api_view(["GET"])
def encounter_timeline(request, encounter_id):

    events = ClinicalEvent.objects.filter(
        encounter_id=encounter_id
    ).order_by("-created_at")

    return Response([
        {
            "type": e.event_type,
            "title": e.title,
            "data": e.data,
            "time": e.created_at,
        }
        for e in events
    ])


# ======================================================
# DOCTOR DASHBOARD
# ======================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def doctor_dashboard(request):

    encounters = Encounter.objects.filter(
        doctor=request.user,
        status__in=["WAITING", "TRIAGE", "CONSULTATION"],
    ).select_related("patient")

    if not request.user.is_superuser:
        if not request.user.facility_id:
            encounters = encounters.none()
        else:
            encounters = encounters.filter(
                facility_id=request.user.facility_id,
            )

    return Response([
        {
            "encounter_id": e.id,
            "visit_number": e.visit_number,
            "patient_id": e.patient_id,
            "patient_number": e.patient.patient_number,
            "patient_name": " ".join(
                part for part in [
                    e.patient.first_name,
                    getattr(e.patient, "middle_name", ""),
                    e.patient.last_name,
                ] if part
            ),
            "encounter_type": e.encounter_type,
            "status": e.status,
            "visit_date": e.visit_date,
            "alert_count": ClinicalEvent.objects.filter(
                encounter=e,
                event_type="ALERT",
            ).count(),
        }
        for e in encounters
    ])


# ======================================================
# VITALS
# ======================================================

class VitalCreateView(generics.CreateAPIView):

    queryset = Vital.objects.all()
    serializer_class = VitalSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        _require_grant(request, "clinical_vitals", "create")

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        encounter = serializer.validated_data["encounter"]
        if not request.user.is_superuser:
            facility_id = getattr(request.user, "facility_id", None)
            if not facility_id or encounter.facility_id != facility_id:
                return Response(
                    {"detail": "Encounter not found in your facility."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        vital = serializer.save(
            recorded_by=request.user
        )

        send_dashboard_event(
            "vitals_recorded",
            {
                "encounter": vital.encounter.id,
            },
        )

        return Response(
            VitalSerializer(vital).data,
            status=status.HTTP_201_CREATED,
        )


# ======================================================
# DIAGNOSIS
# ======================================================
class DiagnosisCreateView(generics.ListCreateAPIView):

    queryset = Diagnosis.objects.all()
    serializer_class = DiagnosisSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Diagnosis.objects.all()

        if not self.request.user.is_superuser:
            facility_id = getattr(self.request.user, "facility_id", None)
            if not facility_id:
                return queryset.none()
            queryset = queryset.filter(encounter__facility_id=facility_id)

        encounter_id = self.request.query_params.get("encounter")
        if encounter_id:
            if not encounter_id.isdigit():
                return queryset.none()
            queryset = queryset.filter(encounter_id=encounter_id)

        return queryset.order_by("-created_at")

    def _validate_encounter_facility(self, encounter):
        user = self.request.user
        if user.is_superuser:
            return
        if not user.facility_id:
            raise PermissionDenied("Your account is not assigned to a facility.")
        if encounter.facility_id != user.facility_id:
            raise PermissionDenied("You may only manage diagnoses at your facility.")

    def perform_create(self, serializer):
        self._validate_encounter_facility(serializer.validated_data["encounter"])
        diagnosis = serializer.save()

        emit_event(
            "DIAGNOSIS",
            {
                "encounter": diagnosis.encounter.id,
                "code": diagnosis.code,
                "name": diagnosis.name,
                "is_primary": diagnosis.is_primary,
            },
        )

        broadcast_event(
            diagnosis.encounter.id,
            {
                "type": "DIAGNOSIS",
                "code": diagnosis.code,
                "name": diagnosis.name,
            },
        )

        send_dashboard_event(
            "diagnosis_added",
            {
                "encounter": diagnosis.encounter.id,
                "patient": str(diagnosis.encounter.patient),
                "diagnosis": diagnosis.name,
            },
        )

    def perform_update(self, serializer):
        encounter = serializer.validated_data.get(
            "encounter", serializer.instance.encounter
        )
        self._validate_encounter_facility(encounter)
        serializer.save()


class DiagnosisDetailView(generics.RetrieveUpdateDestroyAPIView):

    queryset = Diagnosis.objects.all()
    serializer_class = DiagnosisSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = Diagnosis.objects.all()
        user = self.request.user
        if user.is_superuser:
            return queryset
        if not user.facility_id:
            return queryset.none()
        return queryset.filter(encounter__facility_id=user.facility_id)


# ======================================================
# TREATMENT
# ======================================================
# ======================================================
# TREATMENT
# ======================================================


    def perform_update(self, serializer):
        encounter = serializer.validated_data.get(
            "encounter", serializer.instance.encounter
        )
        user = self.request.user
        if not user.is_superuser:
            if not user.facility_id:
                raise PermissionDenied("Your account is not assigned to a facility.")
            if encounter.facility_id != user.facility_id:
                raise PermissionDenied("You may only manage diagnoses at your facility.")
        serializer.save()

class TreatmentCreateView(generics.CreateAPIView):

    queryset = Treatment.objects.all()
    serializer_class = TreatmentSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):

        encounter = get_object_or_404(
            Encounter,
            id=request.data.get("encounter"),
        )

        drug_id = request.data.get("drug")

        allergies = Allergy.objects.filter(
            patient=encounter.patient
        )

        for allergy in allergies:

            if str(drug_id).lower() in allergy.allergen.lower():

                return Response(
                    {
                        "error": "Drug allergy detected"
                    },
                    status=400,
                )

        for treatment in Treatment.objects.filter(
            encounter=encounter
        ):

            interaction = DrugInteraction.objects.filter(
                drug_a=treatment.drug,
                drug_b_id=drug_id,
            ).first()

            if interaction:

                return Response(
                    {
                        "error": "Drug interaction detected",
                        "severity": interaction.severity,
                    },
                    status=400,
                )

        response = super().create(
            request,
            *args,
            **kwargs,
        )

        send_dashboard_event(
            "treatment_added",
            {
                "encounter": encounter.id,
                "patient": str(encounter.patient),
            },
        )

        return response

# ======================================================
# PATIENT TREATMENTS
# ======================================================

class PatientTreatmentListView(generics.ListAPIView):

    serializer_class = TreatmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        patient_id = self.kwargs["patient_id"]

        return Treatment.objects.filter(
            encounter__patient_id=patient_id
        ).select_related(
            "encounter"
        ).order_by(
            "-prescribed_at"
        )


# ======================================================
# CREATE ENCOUNTER
# ======================================================


@api_view(["POST"])
@permission_classes([IsAdminOrFinance])
def set_encounter_payer(request, pk):
    from apps.insurance.models import InsuranceProvider, InsurancePlan, InsurancePolicy
    from apps.finance.models import Bill
    from apps.pharmacy.models import Dispensing

    facility_id = getattr(request.user, "facility_id", None)
    if not facility_id:
        return Response(
            {"error": "Your account is not assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    category = request.data.get("payer_category")
    valid_categories = dict(Encounter.PayerCategory.choices)
    if category not in valid_categories:
        return Response(
            {"error": "A valid payer_category is required.", "valid_choices": list(valid_categories)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    def optional_id(field):
        value = request.data.get(field)
        if value in (None, ""):
            return None
        if isinstance(value, bool):
            raise ValueError(field)
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise ValueError(field)
        if parsed <= 0:
            raise ValueError(field)
        return parsed

    try:
        provider_id = optional_id("insurance_provider")
        plan_id = optional_id("insurance_plan")
        policy_id = optional_id("insurance_policy")
    except ValueError as exc:
        return Response(
            {"error": f"{exc.args[0]} must be a positive integer or blank."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if category == Encounter.PayerCategory.CASH_PRIVATE and any(
        (provider_id, plan_id, policy_id)
    ):
        return Response(
            {"error": "Cash / Private payer selection cannot include insurance references."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    sha_categories = {
        Encounter.PayerCategory.SHA_STANDARD,
        Encounter.PayerCategory.SHA_PHC,
        Encounter.PayerCategory.SHA_COMPREHENSIVE,
    }
    if category in sha_categories and any(
        (provider_id, plan_id, policy_id)
    ):
        return Response(
            {"error": "SHA payer selection cannot include commercial insurance provider, plan or policy references."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    insurer_categories = {
        Encounter.PayerCategory.PRIVATE_INSURANCE,
        Encounter.PayerCategory.OTHER_INSURANCE,
        Encounter.PayerCategory.CORPORATE,
    }
    if category in insurer_categories and not provider_id:
        return Response(
            {"error": "An insurance provider is required for this payer category."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if category in {
        Encounter.PayerCategory.PRIVATE_INSURANCE,
        Encounter.PayerCategory.OTHER_INSURANCE,
    } and not policy_id:
        return Response(
            {"error": "An active patient insurance policy is required for this payer category."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        encounter = Encounter.objects.select_for_update().filter(
            pk=pk,
            facility_id=facility_id,
        ).select_related("patient").first()

        if encounter is None:
            return Response(
                {"error": "Encounter not found in your facility."},
                status=status.HTTP_404_NOT_FOUND,
            )

        provider = None
        plan = None
        policy = None

        if provider_id:
            provider = InsuranceProvider.objects.filter(
                pk=provider_id,
                facility_id=facility_id,
                is_active=True,
            ).first()
            if provider is None:
                return Response(
                    {"error": "Insurance provider is inactive or outside your facility."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if plan_id:
            plan = InsurancePlan.objects.filter(
                pk=plan_id,
                facility_id=facility_id,
                is_active=True,
                provider_id=provider_id,
            ).first()
            if plan is None or provider is None:
                return Response(
                    {"error": "Insurance plan must be active and belong to the selected provider and facility."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if policy_id:
            policy = InsurancePolicy.objects.filter(
                pk=policy_id,
                facility_id=facility_id,
                patient_id=encounter.patient_id,
                status=InsurancePolicy.Status.ACTIVE,
            ).select_related("provider", "plan").first()

            today = timezone.localdate()
            if (
                policy is None
                or policy.start_date > today
                or policy.end_date < today
                or provider is None
                or policy.provider_id != provider.id
                or (plan_id and policy.plan_id != plan_id)
            ):
                return Response(
                    {"error": "Policy must be active, valid today, belong to this patient and match the selected provider and plan."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if policy.plan_id and not plan_id:
                plan = InsurancePlan.objects.filter(
                    pk=policy.plan_id,
                    facility_id=facility_id,
                    is_active=True,
                    provider_id=provider.id,
                ).first()
                if plan is None:
                    return Response(
                        {"error": "The policy's linked insurance plan is inactive or invalid for this facility."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        new_values = {
            "payer_category": category,
            "insurance_provider_id": provider.id if provider else None,
            "insurance_plan_id": plan.id if plan else None,
            "insurance_policy_id": policy.id if policy else None,
        }

        changed = any(
            getattr(encounter, field) != value
            for field, value in new_values.items()
        )

        if changed:
            has_bill = Bill.objects.filter(encounter=encounter).exists()
            has_prescription_dispensing = Dispensing.objects.filter(
                prescription__encounter=encounter
            ).exists()
            has_treatment_dispensing = Dispensing.objects.filter(
                treatment_id__in=encounter.treatments.values("id")
            ).exists()
            has_dispensing = (
                has_prescription_dispensing or has_treatment_dispensing
            )

            if has_bill or has_dispensing:
                return Response(
                    {"error": "Payer cannot be changed after billing or dispensing has started."},
                    status=status.HTTP_409_CONFLICT,
                )

            for field, value in new_values.items():
                setattr(encounter, field, value)

            encounter.save(update_fields=[
                "payer_category",
                "insurance_provider",
                "insurance_plan",
                "insurance_policy",
                "updated_at",
            ])

    return Response(EncounterSerializer(encounter).data, status=status.HTTP_200_OK)


class EncounterCreateView(generics.CreateAPIView):

    queryset = Encounter.objects.all()
    serializer_class = EncounterSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        facility_id = getattr(self.request.user, "facility_id", None)
        if not facility_id:
            raise ValidationError(
                {"facility": "Your user account is not assigned to a facility."}
            )

        encounter = serializer.save(
            status="WAITING",
            facility_id=facility_id,
            created_by=self.request.user,
        )

        send_dashboard_event(
            "encounter_created",
            {
                "encounter": encounter.id,
                "patient": str(encounter.patient),
            },
        )

# ======================================================
# RETRIEVE ENCOUNTER
# ======================================================

class EncounterDetailView(generics.RetrieveAPIView):

    serializer_class = EncounterSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)
        if not facility_id:
            return Encounter.objects.none()

        return Encounter.objects.filter(
            facility_id=facility_id
        ).select_related(
            "patient",
            "doctor",
            "facility",
        )

# ======================================================
# CLOSE ENCOUNTER
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def close_encounter(request, pk):

    facility_id = getattr(request.user, "facility_id", None)
    if not facility_id:
        return Response(
            {"error": "Your user account is not assigned to a facility."},
            status=403,
        )

    encounter = get_object_or_404(
        Encounter,
        pk=pk,
        facility_id=facility_id,
    )

    if encounter.status == "CLOSED":

        return Response(
            {
                "error": "Encounter already closed"
            },
            status=400,
        )

    encounter.status = "CLOSED"
    encounter.end_time = timezone.now()
    encounter.save()

    send_dashboard_event(
        "encounter_completed",
        {
            "encounter": encounter.id,
            "patient": str(encounter.patient),
        },
    )

    return Response(
        {
            "message": "Encounter closed"
        }
    )


# ======================================================
# ADMIT PATIENT
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def admit_patient(request):
    user = request.user

    if not user.is_superuser and getattr(user, "role", None) != "doctor":
        raise PermissionDenied(
            "Only an authorized doctor may submit an admission request."
        )

    encounter_id = request.data.get("encounter")
    if not encounter_id:
        raise ValidationError({"encounter": "Encounter ID is required."})

    placement_fields = ("bed", "bed_id", "room", "room_id", "ward", "ward_id")
    supplied_placement_fields = [
        field for field in placement_fields if field in request.data
    ]
    if supplied_placement_fields:
        raise ValidationError({
            field: "Ward, room and bed allocation is performed by authorized receiving ward staff."
            for field in supplied_placement_fields
        })

    encounter = get_object_or_404(
        Encounter.objects.select_for_update(),
        pk=encounter_id,
    )

    if not encounter.facility_id:
        raise ValidationError({
            "encounter": "The encounter has no verified facility."
        })

    if not user.is_superuser:
        if not user.facility_id or user.facility_id != encounter.facility_id:
            raise PermissionDenied(
                "You may only request admission for encounters at your facility."
            )

        from apps.core.models import UserAccessGrant

        if not UserAccessGrant.objects.filter(
            facility_id=encounter.facility_id,
            user_id=user.id,
            module="clinical_admissions",
            action="create",
        ).exists():
            raise PermissionDenied(
                "You do not have permission to submit admission requests."
            )

    if encounter.status in ("ADMITTED", "DISCHARGED", "COMPLETED", "CLOSED"):
        raise ValidationError({
            "encounter": "This encounter is not eligible for a new admission request."
        })

    if encounter.end_time is not None:
        raise ValidationError({
            "encounter": "This encounter has already ended."
        })

    if Admission.objects.filter(encounter=encounter).exists():
        raise ValidationError({
            "encounter": "An admission record already exists for this encounter."
        })

    admission_type = request.data.get("admission_type")
    if not isinstance(admission_type, str):
        raise ValidationError({"admission_type": "A valid admission type is required."})

    admission_type = admission_type.strip().upper()
    valid_types = {value for value, label in Admission.ADMISSION_TYPES}

    if admission_type not in valid_types:
        raise ValidationError({"admission_type": "Select a valid admission type."})

    clinical_indication = request.data.get("clinical_indication", "")
    if not isinstance(clinical_indication, str) or not clinical_indication.strip():
        raise ValidationError({
            "clinical_indication": "Clinical indication is required."
        })

    diagnosis_id = request.data.get("admission_diagnosis")
    if not diagnosis_id:
        raise ValidationError({
            "admission_diagnosis": "Admission diagnosis is required."
        })

    diagnosis = get_object_or_404(
        Diagnosis,
        pk=diagnosis_id,
        encounter=encounter,
    )

    optional_text = {}
    for field in ("nursing_instructions", "precautions", "notes"):
        value = request.data.get(field, "")
        if not isinstance(value, str):
            raise ValidationError({field: "This field must be text."})
        optional_text[field] = value.strip()

    admission = Admission.objects.create(
        encounter=encounter,
        requested_by=user,
        admission_type=admission_type,
        clinical_indication=clinical_indication.strip(),
        admission_diagnosis=diagnosis,
        nursing_instructions=optional_text["nursing_instructions"],
        precautions=optional_text["precautions"],
        notes=optional_text["notes"],
        status="REQUESTED",
        is_active=True,
    )

    from apps.core.models import AuditLog

    AuditLog.objects.create(
        facility_id=encounter.facility_id,
        user=user,
        action="admission_requested",
        model="Admission",
        object_id=str(admission.pk),
        metadata={
            "encounter_id": encounter.pk,
            "status": "REQUESTED",
            "admission_type": admission_type,
        },
    )

    return Response(
        {
            "message": "Admission request submitted successfully.",
            "encounter": encounter.pk,
            "admission_id": admission.pk,
            "requested_by": user.pk,
            "requested_at": admission.requested_at,
            "admission_type": admission.admission_type,
            "status": admission.status,
            "bed_allocation_pending": True,
        },
        status=status.HTTP_201_CREATED,
    )




@api_view(["POST"])
@permission_classes([IsAuthenticated])
def discharge_patient(request):

    admission = get_object_or_404(
        Admission,
        pk=request.data.get("admission"),
    )

    encounter = admission.encounter

    release_bed_from_admission(admission)

    admission.status = "DISCHARGED"
    admission.is_active = False
    admission.discharge_date = timezone.now()
    admission.save()

    encounter.status = "DISCHARGED"
    encounter.end_time = timezone.now()
    encounter.save()

    emit_event(
        "DISCHARGE",
        {
            "encounter": encounter.id,
            "admission": admission.id,
            "patient": str(encounter.patient),
        },
    )

    send_dashboard_event(
        "patient_discharged",
        {
            "admission": admission.id,
            "patient": str(encounter.patient),
        },
    )

    return Response(
        {
            "message": "Patient discharged successfully."
        }
    )

# ======================================================
# ASSIGN BED
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def assign_bed(request):

    admission = get_object_or_404(
        Admission,
        id=request.data.get("admission"),
    )

    bed = get_object_or_404(
        Bed,
        id=request.data.get("bed"),
    )

    try:
        assignment = assign_bed_to_admission(
            admission,
            bed,
        )
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    emit_event(
        "BED_ASSIGNED",
        {
            "encounter": admission.encounter_id,
            "admission": admission.id,
            "bed": bed.bed_number,
            "room": bed.room.room_number,
            "ward": bed.room.ward.name,
        },
    )

    send_dashboard_event(
        "bed_assigned",
        {
            "patient": str(admission.encounter.patient),
            "bed": bed.bed_number,
            "room": bed.room.room_number,
            "ward": bed.room.ward.name,
        },
    )

    return Response(
        {
            "message": "Bed assigned successfully.",
            "assignment": assignment.id,
        }
    )

# ======================================================
# PATIENT VITALS API
# ======================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def get_vitals(request, encounter_id):
    # Explicit permission required to view patient vitals.
    _require_grant(request, "clinical_vitals", "view")

    vitals_queryset = Vital.objects.filter(
        encounter_id=encounter_id
    )

    if not request.user.is_superuser:
        facility_id = getattr(request.user, "facility_id", None)

        if not facility_id:
            vitals_queryset = vitals_queryset.none()
        else:
            vitals_queryset = vitals_queryset.filter(
                encounter__facility_id=facility_id
            )

    vitals = vitals_queryset.last()

    if not vitals:
        return Response({
            "message": "No vitals recorded"
        })

    return Response(VitalSerializer(vitals).data)


# ======================================================
# PATIENT VITALS CHART
# ======================================================

class PatientVitalsChartView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):
        # Explicit permission required to view the vitals chart.
        _require_grant(request, "clinical_vitals", "view")

        vitals_queryset = Vital.objects.filter(
            encounter__patient_id=patient_id
        )

        if not request.user.is_superuser:
            facility_id = getattr(request.user, "facility_id", None)

            if not facility_id:
                vitals_queryset = vitals_queryset.none()
            else:
                vitals_queryset = vitals_queryset.filter(
                    encounter__facility_id=facility_id
                )

        vitals = vitals_queryset.order_by("recorded_at")

        return Response([
            {
                "id": v.id,
                "date": v.recorded_at,
                "temperature": v.temperature,
                "pulse": v.pulse_rate,
                "respiratory_rate": v.respiratory_rate,
                "systolic": v.systolic_bp,
                "diastolic": v.diastolic_bp,
                "spo2": v.spo2,
                "weight": v.weight,
                "height": v.height,
                "bmi": v.bmi,
                "blood_sugar": v.blood_sugar,
                "pain_score": v.pain_score,
                "chief_complaint": v.chief_complaint,
                "allergies": v.allergies,
                "nurse_notes": v.nurse_notes,
            }
            for v in vitals
        ])
# ======================================================
# PATIENT DASHBOARD
# ======================================================

@login_required
def patient_dashboard(request, patient_id):

    patient = get_object_or_404(
        Patient,
        id=patient_id,
    )

    encounters = Encounter.objects.filter(
        patient=patient
    )
    if not request.user.is_superuser:
        facility_id = getattr(request.user, "facility_id", None)
        if not facility_id:
            encounters = encounters.none()
        else:
            encounters = encounters.filter(
                facility_id=facility_id
            )

    vitals = Vital.objects.filter(
        encounter__in=encounters
    ).order_by("-recorded_at")[:10]

    return render(
        request,
        "clinical/patient_dashboard.html",
        {
            "patient": patient,
            "vitals": vitals,
            "latest": vitals.first(),
        },
    )


# ======================================================
# ICU MONITOR
# ======================================================

@permission_classes([IsAuthenticated])
def icu_monitor(request, encounter_id):

    return render(
        request,
        "clinical/icu_monitor.html",
        {
            "encounter_id": encounter_id,
        },
    )


# ======================================================
# SIMPLE ICD SEARCH
# ======================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_icd10(request):

    q = request.GET.get("q", "")

    results = ICD10.objects.filter(
        name__icontains=q
    )[:20]

    return Response(
        [
            {
                "code": item.code,
                "name": item.name,
            }
            for item in results
        ]
    )


# ======================================================
# CLINICAL NOTE
# ======================================================


class ClinicalNoteListCreateView(generics.ListCreateAPIView):

    queryset = ClinicalNote.objects.all().order_by("-created_at")
    serializer_class = ClinicalNoteSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = ClinicalNote.objects.all().order_by("-created_at")
        user = self.request.user

        if not user.is_superuser:
            if not user.facility_id:
                return queryset.none()
            queryset = queryset.filter(encounter__facility_id=user.facility_id)

        encounter_id = self.request.query_params.get("encounter")
        if encounter_id:
            if not encounter_id.isdigit():
                return queryset.none()
            queryset = queryset.filter(encounter_id=encounter_id)

        return queryset

    def _validate_encounter_facility(self, encounter):
        user = self.request.user
        if user.is_superuser:
            return
        if not user.facility_id:
            raise PermissionDenied("Your account is not assigned to a facility.")
        if encounter.facility_id != user.facility_id:
            raise PermissionDenied("You may only manage clinical notes at your facility.")

    def perform_create(self, serializer):
        self._validate_encounter_facility(serializer.validated_data["encounter"])
        note = serializer.save(author=self.request.user)

        send_dashboard_event(
            "clinical_note_created",
            {
                "encounter": note.encounter.id,
                "patient": str(note.encounter.patient),
            },
        )

    def perform_update(self, serializer):
        encounter = serializer.validated_data.get(
            "encounter", serializer.instance.encounter
        )
        self._validate_encounter_facility(encounter)
        serializer.save()


class ClinicalNoteDetailView(generics.RetrieveUpdateAPIView):

    queryset = ClinicalNote.objects.all()
    serializer_class = ClinicalNoteSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = ClinicalNote.objects.all()
        user = self.request.user
        if user.is_superuser:
            return queryset
        if not user.facility_id:
            return queryset.none()
        return queryset.filter(encounter__facility_id=user.facility_id)


    def perform_update(self, serializer):
        encounter = serializer.validated_data.get(
            "encounter", serializer.instance.encounter
        )
        user = self.request.user
        if not user.is_superuser:
            if not user.facility_id:
                raise PermissionDenied("Your account is not assigned to a facility.")
            if encounter.facility_id != user.facility_id:
                raise PermissionDenied("You may only manage clinical notes at your facility.")
        serializer.save()

class ProcedureCreateView(generics.CreateAPIView):

    queryset = Procedure.objects.all()
    serializer_class = ProcedureSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        procedure = serializer.save()

        send_dashboard_event(
            "procedure_added",
            {
                "encounter": procedure.encounter.id,
                "patient": str(procedure.encounter.patient),
                "procedure": procedure.name,
            },
        )


# ======================================================
# REFERRAL
# ======================================================

class ReferralCreateView(generics.CreateAPIView):

    queryset = Referral.objects.all()
    serializer_class = ReferralSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        referral = serializer.save()

        send_dashboard_event(
            "patient_referred",
            {
                "encounter": referral.encounter.id,
                "patient": str(referral.encounter.patient),
            },
        )



# ======================================================
# OPD DOCTOR DIRECTORY AND ENCOUNTER ASSIGNMENT
# ======================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def active_doctors(request):
    user = request.user

    if not user.is_superuser and user.role not in ("nurse", "admin"):
        raise PermissionDenied(
            "Only nurses, facility admins, and superusers may view the doctor directory."
        )

    User = get_user_model()
    doctors = User.objects.filter(role="doctor", is_active=True)

    if not user.is_superuser:
        if not user.facility_id:
            raise PermissionDenied("Your account is not assigned to a facility.")
        doctors = doctors.filter(facility_id=user.facility_id)

    doctors = doctors.order_by("first_name", "last_name", "email")

    return Response([
        {
            "id": doctor.pk,
            "email": doctor.email,
            "first_name": doctor.first_name,
            "last_name": doctor.last_name,
            "display_name": (
                f"{doctor.first_name} {doctor.last_name}".strip()
                or doctor.email
            ),
        }
        for doctor in doctors
    ])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def assign_encounter_doctor(request, pk):
    user = request.user

    if not user.is_superuser and user.role not in ("nurse", "admin"):
        raise PermissionDenied(
            "Only nurses, facility admins, and superusers may assign doctors."
        )

    if not user.is_superuser and not user.facility_id:
        raise PermissionDenied("Your account is not assigned to a facility.")

    raw_doctor_id = request.data.get("doctor_id")
    if isinstance(raw_doctor_id, bool):
        raise ValidationError({"doctor_id": "A valid doctor_id is required."})

    try:
        doctor_id = int(raw_doctor_id)
    except (TypeError, ValueError):
        raise ValidationError({"doctor_id": "A valid doctor_id is required."})

    User = get_user_model()
    from apps.core.models import AuditLog

    with transaction.atomic():
        encounter_query = Encounter.objects.select_for_update()

        if user.is_superuser:
            encounter = get_object_or_404(encounter_query, pk=pk)
        else:
            encounter = get_object_or_404(
                encounter_query,
                pk=pk,
                facility_id=user.facility_id,
            )

        if encounter.status in ("COMPLETED", "CLOSED"):
            raise ValidationError(
                {"detail": "A completed or closed encounter cannot be reassigned."}
            )

        doctor = User.objects.filter(
            pk=doctor_id,
            role="doctor",
            is_active=True,
            facility_id=encounter.facility_id,
        ).first()

        if doctor is None:
            raise ValidationError(
                {"doctor_id": "Select an active doctor from this encounter's facility."}
            )

        previous_doctor_id = encounter.doctor_id

        if previous_doctor_id == doctor.pk:
            return Response({
                "detail": "This doctor is already assigned to the encounter.",
                "encounter_id": encounter.pk,
                "doctor": {
                    "id": doctor.pk,
                    "email": doctor.email,
                    "first_name": doctor.first_name,
                    "last_name": doctor.last_name,
                },
                "reassigned": False,
            })

        encounter.doctor = doctor
        encounter.save(update_fields=["doctor", "updated_at"])

        AuditLog.objects.create(
            facility=encounter.facility,
            user=user,
            action=(
                "Doctor reassigned on encounter"
                if previous_doctor_id
                else "Doctor assigned to encounter"
            ),
            model="Encounter",
            object_id=str(encounter.pk),
            metadata={
                "encounter_id": encounter.pk,
                "previous_doctor_id": previous_doctor_id,
                "new_doctor_id": doctor.pk,
                "assigned_by_user_id": user.pk,
            },
        )

    return Response({
        "detail": "Doctor assigned successfully.",
        "encounter_id": encounter.pk,
        "doctor": {
            "id": doctor.pk,
            "email": doctor.email,
            "first_name": doctor.first_name,
            "last_name": doctor.last_name,
        },
        "previous_doctor_id": previous_doctor_id,
        "reassigned": previous_doctor_id is not None,
    })


# ======================================================
# NURSING ASSESSMENT
# ======================================================
class NursingAssessmentCreateView(generics.CreateAPIView):
    queryset = NursingAssessment.objects.all()
    serializer_class = NursingAssessmentSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        user = self.request.user

        # Retain the existing role restriction.
        if not user.is_superuser and user.role not in ("nurse", "admin"):
            raise PermissionDenied(
                "Only nurses, facility admins, and superusers may create nursing assessments."
            )

        # Explicit facility-level permission.
        _require_grant(
            self.request,
            "clinical_nursing",
            "create",
        )

        encounter = serializer.validated_data["encounter"]

        # Retain facility isolation.
        if not user.is_superuser:
            if not user.facility_id:
                raise PermissionDenied(
                    "Your account is not assigned to a facility."
                )

            if encounter.facility_id != user.facility_id:
                raise PermissionDenied(
                    "You may only assess patients at your facility."
                )

        assessment = serializer.save(
            assessed_by=user,
        )

        send_dashboard_event(
            "nursing_assessment",
            {
                "encounter": assessment.encounter.id,
            },
        )


class NursingAssessmentEncounterView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_assessment_context(self, request, encounter_id):
        user = request.user

        # Retain the existing role restriction.
        if not user.is_superuser and user.role not in ("nurse", "admin"):
            raise PermissionDenied(
                "Only nurses, facility admins, and superusers may access nursing assessments."
            )

        encounter = get_object_or_404(
            Encounter,
            pk=encounter_id,
        )

        # Retain facility isolation.
        if not user.is_superuser:
            if not user.facility_id:
                raise PermissionDenied(
                    "Your account is not assigned to a facility."
                )

            if encounter.facility_id != user.facility_id:
                raise PermissionDenied(
                    "You may only access patients at your facility."
                )

        assessment = NursingAssessment.objects.filter(
            encounter=encounter
        ).first()

        return encounter, assessment

    def get(self, request, encounter_id):
        # Viewing requires the view grant.
        _require_grant(
            request,
            "clinical_nursing",
            "view",
        )

        encounter, assessment = self._get_assessment_context(
            request,
            encounter_id,
        )

        return Response({
            "assessment": (
                NursingAssessmentSerializer(assessment).data
                if assessment else None
            )
        })

    def patch(self, request, encounter_id):
        # Updating requires the update grant.
        _require_grant(
            request,
            "clinical_nursing",
            "update",
        )

        encounter, assessment = self._get_assessment_context(
            request,
            encounter_id,
        )

        if assessment is None:
            return Response(
                {
                    "detail": "No nursing assessment exists for this encounter."
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        data = request.data.copy()

        # The client cannot change the assessment's encounter.
        data.pop("encounter", None)

        serializer = NursingAssessmentSerializer(
            assessment,
            data=data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)

        # Preserve the original encounter, assessor and assessed_at.
        updated = serializer.save()

        send_dashboard_event(
            "nursing_assessment",
            {
                "encounter": encounter.id,
            },
        )

        return Response(
            NursingAssessmentSerializer(updated).data
        )


# ======================================================
# IMMUNIZATION
# ======================================================

class ImmunizationCreateView(generics.CreateAPIView):

    queryset = Immunization.objects.all()
    serializer_class = ImmunizationSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        immunization = serializer.save()

        send_dashboard_event(
            "immunization_recorded",
            {
                "encounter": immunization.encounter.id,
                "vaccine": immunization.vaccine_name,
            },
        )


# ======================================================
# ATTACHMENTS
# ======================================================

class ClinicalAttachmentCreateView(generics.CreateAPIView):

    queryset = ClinicalAttachment.objects.all()
    serializer_class = ClinicalAttachmentSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        attachment = serializer.save()

        send_dashboard_event(
            "attachment_uploaded",
            {
                "encounter": attachment.encounter.id,
                "filename": attachment.file.name,
            },
        )


# ======================================================
# FOLLOW UP
# ======================================================

class FollowUpCreateView(generics.CreateAPIView):

    queryset = FollowUp.objects.all()
    serializer_class = FollowUpSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        followup = serializer.save()

        send_dashboard_event(
            "followup_created",
            {
                "encounter": followup.encounter.id,
                "patient": str(followup.encounter.patient),
            },
        )


# ======================================================
# AI CLINICAL INTELLIGENCE
# ======================================================

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def run_ai_engine(request, encounter_id):

    encounter = get_object_or_404(
        Encounter,
        pk=encounter_id,
    )

    results = run_clinical_intelligence(encounter)

    send_dashboard_event(
        "ai_analysis_completed",
        {
            "encounter": encounter.id,
        },
    )

    return Response(results)


# ======================================================
# SECURITY HELPER
# ======================================================

def detect_threats(user, request):

    ip = request.META.get("REMOTE_ADDR")

    return {
        "status": "OK",
        "ip_address": ip,
        "user": user.username,
    }


# ======================================================
# HEALTH CHECK
# ======================================================

@api_view(["GET"])
def health_check(request):

    return Response(
        {
            "service": "Clinical API",
            "status": "Healthy",
            "time": timezone.now(),
        }
    )

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def medication_check(request):

    encounter = get_object_or_404(
        Encounter,
        id=request.data["encounter"],
    )

    warnings = MedicationSafetyEngine.check(

        patient=encounter.patient,

        drug_name=request.data["drug"],

    )

    return Response({

        "warnings": warnings

    })

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def check_pharmacy_stock(request):

    return Response(

        PharmacyIntelligence.stock_status(

            request.data["drug"]

        )

    )

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def transfer_bed(request):
    """Reserve a destination bed for a pending two-stage transfer."""

    admission_id = request.data.get("admission")
    bed_id = request.data.get("bed")

    if admission_id in (None, ""):
        return Response(
            {"error": "Admission ID is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if bed_id in (None, ""):
        return Response(
            {"error": "Bed ID is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        admission_id = int(admission_id)
        bed_id = int(bed_id)
        if admission_id <= 0 or bed_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return Response(
            {"error": "Admission ID and bed ID must be positive integers."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    admission = get_object_or_404(
        Admission.objects.select_related("encounter"),
        pk=admission_id,
    )
    new_bed = get_object_or_404(Bed, pk=bed_id)

    facility_id = admission.encounter.facility_id
    user = request.user

    if not facility_id:
        raise ValidationError(
            {"admission": "The admission encounter has no verified facility."}
        )

    if not user.is_superuser:
        if not user.facility_id or user.facility_id != facility_id:
            raise PermissionDenied(
                "You may only transfer admissions at your facility."
            )

        from apps.core.models import UserAccessGrant

        if not UserAccessGrant.objects.filter(
            facility_id=facility_id,
            user_id=user.id,
            module="clinical_beds",
            action="transfer",
        ).exists():
            raise PermissionDenied(
                "You do not have permission to allocate a transfer bed."
            )

    reason = request.data.get("reason", "")
    if not isinstance(reason, str):
        raise ValidationError({"reason": "Transfer reason must be text."})

    assignment = transfer_patient_to_bed(
        admission=admission,
        new_bed=new_bed,
        assigned_by=user,
        reason=reason,
    )

    assignment = BedAssignment.objects.select_related(
        "bed__room"
    ).get(pk=assignment.pk)

    return Response(
        {
            "message": "Destination bed reserved; awaiting receiving-ward confirmation.",
            "assignment": assignment.pk,
            "status": "RESERVED",
            "bed": assignment.bed.bed_number,
            "room": assignment.bed.room.room_number,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def confirm_bed_transfer(request, admission_id):
    """Confirm physical arrival before releasing the previous bed."""

    raw_assignment_id = request.data.get("assignment")

    if raw_assignment_id in (None, ""):
        return Response(
            {"error": "Pending transfer assignment ID is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        assignment_id = int(raw_assignment_id)
        if assignment_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return Response(
            {"error": "Assignment ID must be a positive integer."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    admission = get_object_or_404(
        Admission.objects.select_related("encounter"),
        pk=admission_id,
    )

    facility_id = admission.encounter.facility_id
    user = request.user

    if not facility_id:
        raise ValidationError(
            {"admission": "The admission encounter has no verified facility."}
        )

    if not user.is_superuser:
        if not user.facility_id or user.facility_id != facility_id:
            raise PermissionDenied(
                "You may only confirm placements at your facility."
            )

        from apps.core.models import UserAccessGrant

        if not UserAccessGrant.objects.filter(
            facility_id=facility_id,
            user_id=user.id,
            module="clinical_admissions",
            action="confirm_placement",
        ).exists():
            raise PermissionDenied(
                "You do not have permission to confirm bed placement."
            )

    from .services.bed_transfer import confirm_bed_transfer as confirm_transfer

    assignment = confirm_transfer(
        admission=admission,
        assignment_id=assignment_id,
        confirmed_by=user,
    )

    assignment = BedAssignment.objects.select_related(
        "bed__room"
    ).get(pk=assignment.pk)

    return Response(
        {
            "message": "Transfer placement confirmed; previous bed released.",
            "assignment": assignment.pk,
            "status": "PLACED",
            "bed": assignment.bed.bed_number,
            "room": assignment.bed.room.room_number,
        },
        status=status.HTTP_200_OK,
    )

class DischargePlanViewSet(viewsets.ModelViewSet):

    queryset = DischargePlan.objects.select_related(
        "admission",
        "created_by",
        "approved_by",
    )

    serializer_class = DischargePlanSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(
            created_by=self.request.user,
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admission_bed_history(request, admission_id):
    """
    Return bed assignment history only to users authorized
    to view admissions at the admission's facility.
    """
    admission = get_object_or_404(
        Admission.objects.select_related("encounter"),
        pk=admission_id,
    )

    user = request.user

    if not user.is_superuser:
        facility_id = user.facility_id

        # Do not disclose whether another facility's admission exists.
        if (
            not facility_id
            or admission.encounter.facility_id != facility_id
        ):
            from rest_framework.exceptions import NotFound
            raise NotFound("Admission not found.")

        from apps.core.models import UserAccessGrant

        has_view_grant = UserAccessGrant.objects.filter(
            facility_id=facility_id,
            user_id=user.id,
            module="clinical_admissions",
            action="view",
        ).exists()

        if not has_view_grant:
            raise PermissionDenied(
                "You do not have permission to view admission history."
            )

    assignments = (
        BedAssignment.objects
        .filter(admission=admission)
        .select_related(
            "bed",
            "bed__room",
            "bed__room__ward",
            "assigned_by",
            "placed_by",
        )
        .order_by("-assigned_at")
    )

    serializer = BedAssignmentHistorySerializer(
        assignments,
        many=True,
    )

    return Response(serializer.data)





class DoctorPrescriptionListCreateView(generics.ListCreateAPIView):
    """
    Doctors can list and create prescriptions within their assigned facility.
    """

    serializer_class = PrescriptionSerializer
    permission_classes = [IsAuthenticated, IsDoctor]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            return Prescription.objects.none()

        queryset = (
            Prescription.objects
            .filter(facility_id=facility_id)
            .select_related(
                "encounter",
                "patient",
                "facility",
                "prescribed_by",
            )
        )

        encounter_id = self.request.query_params.get("encounter")
        if encounter_id:
            if not encounter_id.isdigit():
                return queryset.none()
            queryset = queryset.filter(encounter_id=encounter_id)

        return queryset

    def perform_create(self, serializer):
        if not getattr(self.request.user, "facility_id", None):
            raise ValidationError({
                "facility": "Your user account must be assigned to a facility before prescribing."
            })

        serializer.save()
