from apps.patients.models import Patient

from apps.clinical.models import (
    Encounter,
    Vital,
    Diagnosis,
    Treatment,
)

from apps.laboratory.models import (
    LabOrder,
    LabResult,
)

from apps.radiology.models import (
    RadiologyOrder,
    RadiologyReport,
)

from apps.pharmacy.models import (
    Prescription,
)


class PatientContextBuilder:
    """
    Builds a complete patient context for AI.
    """

    @staticmethod
    def build(patient_id):

        patient = Patient.objects.get(id=patient_id)

        encounters = Encounter.objects.filter(
            patient=patient
        ).order_by("-created_at")

        vitals = Vital.objects.filter(
            encounter__patient=patient
        ).order_by("-created_at")

        diagnoses = Diagnosis.objects.filter(
            encounter__patient=patient
        )

        treatments = Treatment.objects.filter(
            encounter__patient=patient
        )

        lab_orders = LabOrder.objects.filter(
            encounter__patient=patient
        )

        lab_results = LabResult.objects.filter(
            order__encounter__patient=patient
        )

        radiology_orders = RadiologyOrder.objects.filter(
            encounter__patient=patient
        )

        radiology_reports = RadiologyReport.objects.filter(
            order__encounter__patient=patient
        )

        prescriptions = Prescription.objects.filter(
            encounter__patient=patient
        )

        return {
            "patient": patient,
            "encounters": encounters,
            "vitals": vitals,
            "diagnoses": diagnoses,
            "treatments": treatments,
            "lab_orders": lab_orders,
            "lab_results": lab_results,
            "radiology_orders": radiology_orders,
            "radiology_reports": radiology_reports,
            "prescriptions": prescriptions,
        }