from rest_framework import serializers

from apps.clinical.services.nursing import is_eligible_nurse

from apps.laboratory.models import LabOrder
from apps.laboratory.serializers import LabOrderSerializer

from .models import (
    Encounter,
    Vital,
    ClinicalNote,
    Diagnosis,
    Treatment,
    Admission,
    Bed,
    BedAssignment,
    Procedure,
    Referral,
    ClinicalOrder,
    MedicationAdministration,
    NursingAssessment,
    NutritionAssessment,
    DietOrder,
    KitchenProduction,
    MealTicket,
    MealIntake,
    Immunization,
    ClinicalAttachment,
    FollowUp,
    Ward,
    Room,

    # NEW
    InpatientOrder,
    NursingTask,
    ShiftHandover,
    WardRound,
    NutritionDiagnosis,
    NutritionIntervention,
    NutritionMonitoring,
    DischargePlan,
    DischargeBarrier,
    DischargeChecklist,
    MedicationReconciliation,
    MedicationChange,
    Prescription,
    MDTMeeting,
    MDTParticipant,
)

# Ã°Å¸â€Â¥ ENCOUNTER SERIALIZER
class EncounterSerializer(serializers.ModelSerializer):
    lab_orders = serializers.SerializerMethodField()
    patient_details = serializers.SerializerMethodField()
    doctor_details = serializers.SerializerMethodField()

    class Meta:
        model = Encounter
        fields = "__all__"
        read_only_fields = [
            "status", "end_time", "facility", "created_by",
            "payer_category", "insurance_provider",
            "insurance_plan", "insurance_policy",
        ]

    def get_patient_details(self, obj):
        from apps.patients.serializers import PatientSerializer

        if not obj.patient:
            return None

        return PatientSerializer(obj.patient).data

    def get_doctor_details(self, obj):
        if not obj.doctor:
            return None

        return {
            "id": obj.doctor.id,
            "email": obj.doctor.email,
            "first_name": obj.doctor.first_name,
            "last_name": obj.doctor.last_name,
            "role": obj.doctor.role,
        }

    def get_lab_orders(self, obj):
        orders = LabOrder.objects.filter(encounter=obj)
        return LabOrderSerializer(orders, many=True).data


# Ã°Å¸Â«â‚¬ VITAL SIGNS
class VitalSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Vital
        fields = "__all__"
        read_only_fields = ["bmi", "recorded_at", "recorded_by"]

    def get_recorded_by_name(self, obj):
        if not obj.recorded_by:
            return None

        full_name = obj.recorded_by.get_full_name().strip()
        return full_name or obj.recorded_by.email


# Ã°Å¸Â§Â  DIAGNOSIS
class DiagnosisSerializer(serializers.ModelSerializer):

    class Meta:
        model = Diagnosis
        fields = "__all__"
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        attrs = super().validate(attrs)

        coding_system = attrs.get(
            "coding_system",
            getattr(self.instance, "coding_system", Diagnosis.CodingSystem.ICD10),
        )

        if coding_system != Diagnosis.CodingSystem.ICD11_MMS:
            return attrs

        from django.conf import settings
        from rest_framework.exceptions import APIException
        from .services.who_icd11 import get_who_icd11_entity, WHOICD11Error

        code = attrs.get("code", getattr(self.instance, "code", ""))
        name = attrs.get("name", getattr(self.instance, "name", ""))
        uri = attrs.get("coding_uri", getattr(self.instance, "coding_uri", ""))
        release = attrs.get(
            "coding_release",
            getattr(self.instance, "coding_release", ""),
        )

        if not all((code, name, uri, release)):
            raise serializers.ValidationError({
                "coding_system": (
                    "ICD-11 MMS entries require a code, title, WHO URI and release."
                )
            })

        configured_release = settings.WHO_ICD_RELEASE
        if release != configured_release:
            raise serializers.ValidationError({
                "coding_release": (
                    f"Use the configured WHO ICD-11 release: {configured_release}."
                )
            })

        try:
            entity = get_who_icd11_entity(uri)
        except WHOICD11Error as exc:
            class WHOValidationUnavailable(APIException):
                status_code = 503
                default_detail = "WHO ICD-11 validation is temporarily unavailable."
                default_code = "who_icd11_unavailable"

            raise WHOValidationUnavailable() from exc

        if (
            entity["code"] != code
            or entity["title"] != name
            or entity["uri"] != uri
        ):
            raise serializers.ValidationError({
                "code": (
                    "The submitted ICD-11 code, title and WHO URI "
                    "do not match the authoritative WHO entity."
                )
            })

        return attrs


# Ã°Å¸â€™Å  TREATMENT
class TreatmentSerializer(serializers.ModelSerializer):

    class Meta:
        model = Treatment
        fields = "__all__"
        read_only_fields = ["prescribed_at"]

# =====================================
# CLINICAL NOTE
# =====================================


class ClinicalNoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClinicalNote
        fields = "__all__"
        read_only_fields = ("author", "created_at", "updated_at")

class ProcedureSerializer(serializers.ModelSerializer):
    class Meta:
        model = Procedure
        fields = "__all__"


# =====================================
# REFERRAL
# =====================================

class ReferralSerializer(serializers.ModelSerializer):
    class Meta:
        model = Referral
        fields = "__all__"


# =====================================
# NURSING ASSESSMENT
# =====================================

class NursingAssessmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = NursingAssessment
        fields = "__all__"
        read_only_fields = ("assessed_by", "assessed_at")


# =====================================
# IMMUNIZATION
# =====================================

class ImmunizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Immunization
        fields = "__all__"


# =====================================
# ATTACHMENTS
# =====================================

class ClinicalAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClinicalAttachment
        fields = "__all__"


# =====================================
# FOLLOW UP
# =====================================

class FollowUpSerializer(serializers.ModelSerializer):
    class Meta:
        model = FollowUp
        fields = "__all__"

class WardSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ward
        fields = "__all__"

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            raise serializers.ValidationError(
                "An authenticated user is required."
            )

        submitted_facility = attrs.get("facility")
        instance_facility_id = (
            self.instance.facility_id if self.instance else None
        )

        if self.instance is not None:
            if not user.is_superuser:
                if not user.facility_id:
                    raise serializers.ValidationError(
                        "Your account must be assigned to a facility."
                    )
                if instance_facility_id != user.facility_id:
                    raise serializers.ValidationError(
                        "You cannot modify a ward outside your facility "
                        "or a ward with unresolved ownership."
                    )

            if "facility" in attrs and (
                submitted_facility is None
                or submitted_facility.pk != instance_facility_id
            ):
                raise serializers.ValidationError({
                    "facility": "Ward facility ownership cannot be changed "
                    "or cleared through this endpoint."
                })

        else:
            if user.is_superuser:
                if user.facility_id:
                    if (
                        submitted_facility is not None
                        and submitted_facility.pk != user.facility_id
                    ):
                        raise serializers.ValidationError({
                            "facility": "You can only create wards in your assigned facility."
                        })
                    attrs["facility"] = user.facility
                elif submitted_facility is None:
                    raise serializers.ValidationError({
                        "facility": "A facility is required when creating a ward."
                    })
            else:
                if not user.facility_id:
                    raise serializers.ValidationError(
                        "Your account must be assigned to a facility."
                    )
                if (
                    submitted_facility is not None
                    and submitted_facility.pk != user.facility_id
                ):
                    raise serializers.ValidationError({
                        "facility": "You can only create wards in your facility."
                    })
                attrs["facility"] = user.facility

        return attrs


class RoomSerializer(serializers.ModelSerializer):
    ward_name = serializers.CharField(
        source="ward.name",
        read_only=True,
    )

    class Meta:
        model = Room
        fields = "__all__"

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            raise serializers.ValidationError(
                "An authenticated user is required."
            )

        ward = attrs.get(
            "ward",
            self.instance.ward if self.instance else None,
        )

        if ward is None or ward.facility_id is None:
            raise serializers.ValidationError({
                "ward": "The room must belong to a ward with verified facility ownership."
            })

        if not user.is_superuser:
            if not user.facility_id:
                raise serializers.ValidationError(
                    "Your account must be assigned to a facility."
                )
            if ward.facility_id != user.facility_id:
                raise serializers.ValidationError({
                    "ward": "You can only use wards belonging to your facility."
                })

        if self.instance is not None:
            old_facility_id = self.instance.ward.facility_id
            if ward.facility_id != old_facility_id:
                raise serializers.ValidationError({
                    "ward": "A room cannot be moved to a different facility."
                })

        return attrs


class BedSerializer(serializers.ModelSerializer):
    ward = serializers.CharField(
        source="room.ward.name",
        read_only=True,
    )

    room_number = serializers.CharField(
        source="room.room_number",
        read_only=True,
    )

    class Meta:
        model = Bed
        fields = "__all__"

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            raise serializers.ValidationError(
                "An authenticated user is required."
            )

        room = attrs.get(
            "room",
            self.instance.room if self.instance else None,
        )

        if room is None or room.ward_id is None:
            raise serializers.ValidationError({
                "room": "The bed must belong to a room in a verified ward."
            })

        facility_id = room.ward.facility_id
        if facility_id is None:
            raise serializers.ValidationError({
                "room": "The bed's ward must have verified facility ownership."
            })

        if not user.is_superuser:
            if not user.facility_id:
                raise serializers.ValidationError(
                    "Your account must be assigned to a facility."
                )
            if facility_id != user.facility_id:
                raise serializers.ValidationError({
                    "room": "You can only use rooms belonging to your facility."
                })

        if self.instance is not None:
            old_facility_id = (
                self.instance.room.ward.facility_id
                if self.instance.room_id and self.instance.room.ward_id
                else None
            )
            if facility_id != old_facility_id:
                raise serializers.ValidationError({
                    "room": "A bed cannot be moved to a different facility."
                })

        return attrs


class AdmissionSerializer(serializers.ModelSerializer):
    patient_name = serializers.SerializerMethodField()
    patient_number = serializers.CharField(
        source="encounter.patient.patient_number",
        read_only=True,
    )
    attending_clinician = serializers.SerializerMethodField()

    room_number = serializers.CharField(
        source="room.room_number",
        read_only=True,
    )

    ward_name = serializers.CharField(
        source="room.ward.name",
        read_only=True,
    )

    bed_number = serializers.SerializerMethodField()
    active_bed_assignment_id = serializers.SerializerMethodField()
    placed_at = serializers.SerializerMethodField()
    placed_by_name = serializers.SerializerMethodField()
    diagnosis_code = serializers.SerializerMethodField()
    diagnosis_name = serializers.SerializerMethodField()
    diagnosis_description = serializers.SerializerMethodField()

    def get_diagnosis_code(self, obj):
        diagnosis = obj.admission_diagnosis
        return diagnosis.code if diagnosis else None

    def get_diagnosis_name(self, obj):
        diagnosis = obj.admission_diagnosis
        return diagnosis.name if diagnosis else None

    def get_diagnosis_description(self, obj):
        diagnosis = obj.admission_diagnosis
        return diagnosis.description if diagnosis else None

    def _active_assignment(self, obj):
        assignments = getattr(obj, "active_bed_assignments", None)

        if assignments is not None:
            return assignments[0] if assignments else None

        return next(
            (
                assignment
                for assignment in obj.bed_assignments.all()
                if assignment.is_active
            ),
            None,
        )

    def get_patient_name(self, obj):
        patient = obj.encounter.patient
        return " ".join(
            part for part in [
                patient.first_name,
                patient.middle_name,
                patient.last_name,
            ]
            if part
        )

    def get_attending_clinician(self, obj):
        doctor = obj.encounter.doctor
        if not doctor:
            return None

        return (
            doctor.get_full_name()
            or getattr(doctor, "username", None)
            or str(doctor)
        )

    def get_bed_number(self, obj):
        assignment = self._active_assignment(obj)
        return assignment.bed.bed_number if assignment else None

    def get_active_bed_assignment_id(self, obj):
        assignment = self._active_assignment(obj)
        return assignment.id if assignment else None

    def get_placed_at(self, obj):
        assignment = self._active_assignment(obj)
        return assignment.placed_at if assignment else None

    def get_placed_by_name(self, obj):
        assignment = self._active_assignment(obj)
        if not assignment or not assignment.placed_by:
            return None

        user = assignment.placed_by
        return user.get_full_name() or getattr(user, "username", None)

    class Meta:
        model = Admission
        fields = "__all__"

class BedAssignmentHistorySerializer(serializers.ModelSerializer):

    ward = serializers.CharField(
        source="bed.room.ward.name",
        read_only=True,
    )

    room = serializers.CharField(
        source="bed.room.room_number",
        read_only=True,
    )

    bed_number = serializers.CharField(
        source="bed.bed_number",
        read_only=True,
    )

    assigned_by_name = serializers.SerializerMethodField()
    placed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = BedAssignment

        fields = [
            "id",
            "ward",
            "room",
            "bed_number",
            "assigned_at",
            "released_at",
            "transfer_reason",
            "is_active",
            "assigned_by_name",
            "placed_at",
            "placed_by_name",
        ]

    def get_assigned_by_name(self, obj):
        if obj.assigned_by:
            return obj.assigned_by.get_full_name() or obj.assigned_by.username
        return None

    def get_placed_by_name(self, obj):
        if obj.placed_by:
            return obj.placed_by.get_full_name() or obj.placed_by.username
        return None


class InpatientOrderSerializer(serializers.ModelSerializer):

    ordered_by_name = serializers.SerializerMethodField()
    completed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = InpatientOrder

        fields = "__all__"

    def get_ordered_by_name(self, obj):
        if obj.ordered_by:
            return obj.ordered_by.get_full_name() or obj.ordered_by.username
        return None

    def get_completed_by_name(self, obj):
        if obj.completed_by:
            return obj.completed_by.get_full_name() or obj.completed_by.username
        return None

class ClinicalOrderSerializer(serializers.ModelSerializer):

    ordered_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ClinicalOrder
        fields = "__all__"

    def get_ordered_by_name(self, obj):
        if obj.ordered_by:
            return str(obj.ordered_by)
        return None

class MedicationAdministrationSerializer(serializers.ModelSerializer):

    administered_by_name = serializers.SerializerMethodField()

    class Meta:
        model = MedicationAdministration
        fields = "__all__"

    def get_administered_by_name(self, obj):
        if obj.administered_by:
            return str(obj.administered_by)
        return None

class NursingTaskSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.SerializerMethodField()
    completed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = NursingTask
        fields = "__all__"
        read_only_fields = (
            "status",
            "completed_by",
            "completed_at",
            "created_at",
        )

    def validate(self, attrs):
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )
        assigned_to = attrs.get(
            "assigned_to",
            getattr(self.instance, "assigned_to", None),
        )
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if admission is None or admission.encounter.facility_id is None:
            raise serializers.ValidationError({
                "admission": "The admission must belong to a facility."
            })

        facility_id = admission.encounter.facility_id

        if user and not user.is_superuser:
            if not user.facility_id or user.facility_id != facility_id:
                raise serializers.ValidationError({
                    "admission": "The admission belongs to another facility."
                })

        if assigned_to and assigned_to.facility_id != facility_id:
            raise serializers.ValidationError({
                "assigned_to": "The assigned nurse must belong to the admission facility."
            })

        if assigned_to and not is_eligible_nurse(assigned_to, facility_id):
            raise serializers.ValidationError({
                "assigned_to": (
                    "The assigned user must be an active nurse registered "
                    "at the admission facility."
                )
            })

        return attrs

    def get_assigned_to_name(self, obj):
        return str(obj.assigned_to) if obj.assigned_to else None

    def get_completed_by_name(self, obj):
        return str(obj.completed_by) if obj.completed_by else None


class ShiftHandoverSerializer(serializers.ModelSerializer):
    outgoing_name = serializers.SerializerMethodField()
    incoming_name = serializers.SerializerMethodField()

    class Meta:
        model = ShiftHandover
        fields = "__all__"
        read_only_fields = (
            "outgoing_nurse",
            "pending_tasks",
            "created_at",
        )

    def validate(self, attrs):
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )
        incoming_nurse = attrs.get(
            "incoming_nurse",
            getattr(self.instance, "incoming_nurse", None),
        )
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if admission is None or admission.encounter.facility_id is None:
            raise serializers.ValidationError({
                "admission": "The admission must belong to a facility."
            })

        facility_id = admission.encounter.facility_id

        if user and not user.is_superuser:
            if not user.facility_id or user.facility_id != facility_id:
                raise serializers.ValidationError({
                    "admission": "The admission belongs to another facility."
                })

        if incoming_nurse and incoming_nurse.facility_id != facility_id:
            raise serializers.ValidationError({
                "incoming_nurse": "The incoming nurse must belong to the admission facility."
            })

        if incoming_nurse and not is_eligible_nurse(incoming_nurse, facility_id):
            raise serializers.ValidationError({
                "incoming_nurse": (
                    "The incoming user must be an active nurse registered "
                    "at the admission facility."
                )
            })

        return attrs

    def get_outgoing_name(self, obj):
        return str(obj.outgoing_nurse) if obj.outgoing_nurse else None

    def get_incoming_name(self, obj):
        return str(obj.incoming_nurse) if obj.incoming_nurse else None


class WardRoundSerializer(serializers.ModelSerializer):

    clinician_name = serializers.SerializerMethodField()

    class Meta:
        model = WardRound
        fields = "__all__"

    def get_clinician_name(self, obj):
        if obj.clinician:
            return str(obj.clinician)
        return None

class MDTParticipantSerializer(serializers.ModelSerializer):

    user_name = serializers.SerializerMethodField()

    class Meta:
        model = MDTParticipant
        fields = "__all__"

    def get_user_name(self, obj):
        return str(obj.user)


class MDTMeetingSerializer(serializers.ModelSerializer):

    participants = MDTParticipantSerializer(
        many=True,
        read_only=True,
    )

    chairperson_name = serializers.SerializerMethodField()

    class Meta:
        model = MDTMeeting
        fields = "__all__"

    def get_chairperson_name(self, obj):
        if obj.chairperson:
            return str(obj.chairperson)
        return None


class FacilityValidatedSerializerMixin:
    """Shared facility checks for nutrition and kitchen records."""

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def _check_admission_facility(self, admission):
        user = self._request_user()

        if admission is None or admission.encounter.facility_id is None:
            raise serializers.ValidationError(
                {"admission": "The admission must belong to a facility."}
            )

        if user and not user.is_superuser:
            if not user.facility_id:
                raise serializers.ValidationError(
                    "Your account is not assigned to a facility."
                )
            if admission.encounter.facility_id != user.facility_id:
                raise serializers.ValidationError(
                    {"admission": "This admission belongs to another facility."}
                )

        return admission.encounter.facility_id

    def _check_related_facility(self, facility_id, field_name):
        user = self._request_user()

        if facility_id is None:
            raise serializers.ValidationError(
                {field_name: "This record must belong to a facility."}
            )

        if user and not user.is_superuser:
            if not user.facility_id or facility_id != user.facility_id:
                raise serializers.ValidationError(
                    {field_name: "This record belongs to another facility."}
                )


class NutritionAssessmentSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    dietitian_name = serializers.SerializerMethodField()

    class Meta:
        model = NutritionAssessment
        fields = "__all__"
        read_only_fields = ("dietitian", "assessment_date")

    def get_dietitian_name(self, obj):
        if obj.dietitian:
            return str(obj.dietitian)
        return None

    def validate(self, attrs):
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )
        self._check_admission_facility(admission)

        weight = attrs.get("weight", getattr(self.instance, "weight", None))
        height = attrs.get("height", getattr(self.instance, "height", None))

        if weight and height:
            height_m = float(height)

            if height_m > 3:
                height_m = height_m / 100

            if height_m <= 0:
                raise serializers.ValidationError(
                    {"height": "Height must be greater than zero."}
                )

            attrs["bmi"] = round(
                float(weight) / (height_m * height_m),
                2,
            )

        return attrs


class NutritionDiagnosisSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = NutritionDiagnosis
        fields = "__all__"

    def validate(self, attrs):
        assessment = attrs.get(
            "assessment",
            getattr(self.instance, "assessment", None),
        )
        if assessment is None:
            raise serializers.ValidationError(
                {"assessment": "A nutrition assessment is required."}
            )

        self._check_admission_facility(assessment.admission)
        return attrs


class NutritionInterventionSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = NutritionIntervention
        fields = "__all__"

    def validate(self, attrs):
        diagnosis = attrs.get(
            "diagnosis",
            getattr(self.instance, "diagnosis", None),
        )
        if diagnosis is None:
            raise serializers.ValidationError(
                {"diagnosis": "A nutrition diagnosis is required."}
            )

        self._check_admission_facility(
            diagnosis.assessment.admission
        )
        return attrs


class NutritionMonitoringSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = NutritionMonitoring
        fields = "__all__"
        read_only_fields = ("monitoring_date",)

    def validate(self, attrs):
        intervention = attrs.get(
            "intervention",
            getattr(self.instance, "intervention", None),
        )
        if intervention is None:
            raise serializers.ValidationError(
                {"intervention": "A nutrition intervention is required."}
            )

        self._check_admission_facility(
            intervention.diagnosis.assessment.admission
        )
        return attrs


class DietOrderSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = DietOrder
        fields = "__all__"
        read_only_fields = ("ordered_by", "created_at")

    def validate(self, attrs):
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )
        facility_id = self._check_admission_facility(admission)

        intervention = attrs.get(
            "intervention",
            getattr(self.instance, "intervention", None),
        )

        if intervention is not None:
            intervention_admission = (
                intervention.diagnosis.assessment.admission
            )
            if intervention_admission.pk != admission.pk:
                raise serializers.ValidationError({
                    "intervention": (
                        "The intervention must belong to the same admission "
                        "as this diet order."
                    )
                })

        return attrs


class KitchenProductionSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = KitchenProduction
        fields = "__all__"
        read_only_fields = ("generated_at", "generated_by")

    def validate(self, attrs):
        user = self._request_user()
        facility = attrs.get(
            "facility",
            getattr(self.instance, "facility", None),
        )

        if facility is None and user and not user.is_superuser:
            facility = getattr(user, "facility", None)
            if facility is not None:
                attrs["facility"] = facility

        if facility is None:
            raise serializers.ValidationError({
                "facility": "A facility is required for kitchen production."
            })

        self._check_related_facility(facility.pk, "facility")
        return attrs


class MealTicketSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    patient_name = serializers.SerializerMethodField()
    patient_number = serializers.CharField(
        source="admission.encounter.patient.patient_number",
        read_only=True,
    )
    diet_name = serializers.CharField(
        source="diet_order.diet_name",
        read_only=True,
    )
    meal_date = serializers.DateField(
        source="production.meal_date",
        read_only=True,
    )
    meal_time = serializers.CharField(
        source="production.meal_time",
        read_only=True,
    )
    ward_name = serializers.CharField(
        source="ward.name",
        read_only=True,
    )
    room_number = serializers.CharField(
        source="room.room_number",
        read_only=True,
    )
    bed_number = serializers.CharField(
        source="bed.bed_number",
        read_only=True,
    )

    def get_patient_name(self, obj):
        patient = obj.admission.encounter.patient
        return " ".join(
            part for part in [
                patient.first_name,
                patient.middle_name,
                patient.last_name,
            ]
            if part
        )

    class Meta:
        model = MealTicket
        fields = "__all__"
        read_only_fields = (
            "status",
            "prepared_at",
            "delivered_at",
            "served_at",
        )

    def validate(self, attrs):
        production = attrs.get(
            "production",
            getattr(self.instance, "production", None),
        )
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )
        diet_order = attrs.get(
            "diet_order",
            getattr(self.instance, "diet_order", None),
        )
        ward = attrs.get("ward", getattr(self.instance, "ward", None))
        room = attrs.get("room", getattr(self.instance, "room", None))
        bed = attrs.get("bed", getattr(self.instance, "bed", None))

        if not all((production, admission, diet_order, ward, room, bed)):
            raise serializers.ValidationError(
                "Production, admission, diet order, ward, room and bed are required."
            )

        facility_id = self._check_admission_facility(admission)

        if production.facility_id != facility_id:
            raise serializers.ValidationError({
                "production": "Kitchen production belongs to another facility."
            })

        if ward.facility_id != facility_id:
            raise serializers.ValidationError({
                "ward": "The ward belongs to another facility."
            })

        if room.ward_id != ward.pk:
            raise serializers.ValidationError({
                "room": "The room does not belong to the selected ward."
            })

        if bed.room_id != room.pk:
            raise serializers.ValidationError({
                "bed": "The bed does not belong to the selected room."
            })

        if diet_order.admission_id != admission.pk:
            raise serializers.ValidationError({
                "diet_order": "The diet order belongs to another admission."
            })

        if diet_order.status != "ACTIVE":
            raise serializers.ValidationError({
                "diet_order": "Only active diet orders can receive meal tickets."
            })

        if admission.status != "PLACED":
            raise serializers.ValidationError({
                "admission": "Meal tickets require a placed inpatient."
            })

        from .models import BedAssignment

        has_confirmed_assignment = BedAssignment.objects.filter(
            admission=admission,
            bed=bed,
            is_active=True,
            placed_at__isnull=False,
            released_at__isnull=True,
        ).exists()

        if not has_confirmed_assignment:
            raise serializers.ValidationError({
                "bed": (
                    "The selected bed is not the patient's active, "
                    "confirmed bed assignment."
                )
            })

        return attrs


class MealIntakeSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = MealIntake
        fields = "__all__"
        read_only_fields = ("nurse", "recorded_at")

    def validate(self, attrs):
        ticket = attrs.get(
            "ticket",
            getattr(self.instance, "ticket", None),
        )
        if ticket is None:
            raise serializers.ValidationError(
                {"ticket": "A meal ticket is required."}
            )

        self._check_admission_facility(ticket.admission)
        return attrs


class DischargePlanSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = DischargePlan
        fields = "__all__"
        read_only_fields = (
            "status",
            "created_by",
            "approved_by",
            "created_at",
            "updated_at",
        )

    def validate(self, attrs):
        admission = attrs.get("admission", getattr(self.instance, "admission", None))
        self._check_admission_facility(admission)

        if self.instance is not None:
            if admission.pk != self.instance.admission_id:
                raise serializers.ValidationError({
                    "admission": "The admission linked to a discharge plan cannot be changed."
                })
        elif (
            not admission.is_active
            or admission.status != "PLACED"
            or admission.encounter.status != "ADMITTED"
        ):
            raise serializers.ValidationError({
                "admission": (
                    "A discharge plan can only be created for an active admission "
                    "with a confirmed bed placement."
                )
            })

        return attrs


class DischargeBarrierSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = DischargeBarrier
        fields = "__all__"
        read_only_fields = ("resolved_at", "created_at")

    def validate(self, attrs):
        plan = attrs.get("plan", getattr(self.instance, "plan", None))
        if plan is None:
            raise serializers.ValidationError({"plan": "A discharge plan is required."})
        self._check_admission_facility(plan.admission)

        if (
            self.instance is not None
            and "plan" in attrs
            and plan.pk != self.instance.plan_id
        ):
            raise serializers.ValidationError({
                "plan": "The discharge plan linked to this barrier cannot be changed."
            })

        return attrs


class DischargeChecklistSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = DischargeChecklist
        fields = "__all__"
        read_only_fields = ("completed_by", "completed_at")

    def validate(self, attrs):
        plan = attrs.get("plan", getattr(self.instance, "plan", None))
        if plan is None:
            raise serializers.ValidationError({"plan": "A discharge plan is required."})
        self._check_admission_facility(plan.admission)

        if (
            self.instance is not None
            and "plan" in attrs
            and plan.pk != self.instance.plan_id
        ):
            raise serializers.ValidationError({
                "plan": "The discharge plan linked to this checklist cannot be changed."
            })

        return attrs


class MedicationReconciliationSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = MedicationReconciliation
        fields = "__all__"
        read_only_fields = (
            "status",
            "completed_by",
            "approved_by",
            "completed_at",
            "approved_at",
            "created_at",
        )

    def validate(self, attrs):
        admission = attrs.get(
            "admission",
            getattr(self.instance, "admission", None),
        )

        if (
            self.instance is not None
            and "admission" in attrs
            and admission.pk != self.instance.admission_id
        ):
            raise serializers.ValidationError({
                "admission": "The admission linked to a reconciliation cannot be changed."
            })

        self._check_admission_facility(admission)
        return attrs


class MedicationChangeSerializer(
    FacilityValidatedSerializerMixin,
    serializers.ModelSerializer,
):
    class Meta:
        model = MedicationChange
        fields = "__all__"

    def validate(self, attrs):
        reconciliation = attrs.get(
            "reconciliation",
            getattr(self.instance, "reconciliation", None),
        )

        if reconciliation is None:
            raise serializers.ValidationError({
                "reconciliation": "A medication reconciliation is required."
            })

        if (
            self.instance is not None
            and "reconciliation" in attrs
            and reconciliation.pk != self.instance.reconciliation_id
        ):
            raise serializers.ValidationError({
                "reconciliation": "The reconciliation linked to a medication change cannot be changed."
            })

        self._check_admission_facility(reconciliation.admission)
        return attrs

# ==========================================================
# PRESCRIPTION SERIALIZER
# ==========================================================

class PrescriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prescription
        fields = "__all__"
        read_only_fields = [
            "patient",
            "facility",
            "prescribed_by",
            "status",
            "prescribed_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        encounter = attrs.get(
            "encounter",
            getattr(self.instance, "encounter", None),
        )

        if encounter is None:
            raise serializers.ValidationError({
                "encounter": "A clinical encounter is required."
            })

        if encounter.facility_id is None:
            raise serializers.ValidationError({
                "encounter": "The encounter must belong to a facility before prescribing."
            })

        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            user_facility_id = getattr(request.user, "facility_id", None)

            if not user_facility_id:
                raise serializers.ValidationError({
                    "encounter": "Your user account must be assigned to a facility before prescribing."
                })

            if user_facility_id != encounter.facility_id:
                raise serializers.ValidationError({
                    "encounter": "You cannot prescribe for an encounter outside your facility."
                })

        return attrs

    def create(self, validated_data):
        encounter = validated_data["encounter"]
        request = self.context.get("request")

        validated_data["patient"] = encounter.patient
        validated_data["facility"] = encounter.facility

        if request is not None and request.user.is_authenticated:
            validated_data["prescribed_by"] = request.user

        return super().create(validated_data)
