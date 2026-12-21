from apps.patients.models import Patient
from apps.clinical.models import Encounter, Diagnosis, Vital
from apps.laboratory.models import LabOrder
from apps.radiology.models import RadiologyOrder
from datetime import date


class PatientContextBuilder:

    @staticmethod
    def build(patient_id):

        patient = Patient.objects.get(pk=patient_id)

        encounters = Encounter.objects.filter(
            patient=patient
        )

        diagnoses = Diagnosis.objects.filter(
            encounter__patient=patient
        )

        lab_orders = LabOrder.objects.filter(
            encounter__patient=patient
        )

        radiology_orders = RadiologyOrder.objects.filter(
            encounter__patient=patient
        )

        latest_vital = Vital.objects.filter(
            encounter__patient=patient
        ).order_by("-recorded_at").first()

        age = (
            date.today().year
            - patient.date_of_birth.year
            - (
                (date.today().month, date.today().day)
                < (patient.date_of_birth.month, patient.date_of_birth.day)
            )
        )

        vitals = {}

        if latest_vital:
            vitals = {
                "temperature": float(latest_vital.temperature)
                if latest_vital.temperature is not None else None,
                "heart_rate": latest_vital.pulse_rate,
                "respiratory_rate": latest_vital.respiratory_rate,
                "systolic_bp": latest_vital.systolic_bp,
                "diastolic_bp": latest_vital.diastolic_bp,
                "spo2": latest_vital.spo2,
                "weight": float(latest_vital.weight)
                if latest_vital.weight is not None else None,
                "height": float(latest_vital.height)
                if latest_vital.height is not None else None,
                "bmi": (
                    round(
                        float(latest_vital.weight)
                        / ((float(latest_vital.height) / 100) ** 2),
                        2,
                    )
                    if latest_vital.weight is not None
                    and latest_vital.height is not None
                    and float(latest_vital.height) > 0
                    else None
                ),
            }

        return {
            "patient": patient,
            "age": age,
            "encounters": encounters,
            "diagnoses": diagnoses,
            "labs": lab_orders,
            "radiology": radiology_orders,
            "vitals": vitals,
        }
