from apps.laboratory.models import LabResult


class AKIEngine:

    @staticmethod
    def predict(patient):

        patient_obj = patient.get("patient")

        if not patient_obj:
            return {
                "risk": "Unknown",
                "message": "Patient context unavailable."
            }

        results = LabResult.objects.filter(
            order__encounter__patient=patient_obj
        ).order_by("-created_at")

        creatinine = None

        for result in results:
            data = result.result_data or {}

            if isinstance(data, dict):
                value = data.get("creatinine")

                if value is not None:
                    try:
                        creatinine = float(value)
                        break
                    except (TypeError, ValueError):
                        pass

        if creatinine is None:
            return {
                "risk": "Unknown",
                "message": "Creatinine unavailable."
            }

        if creatinine > 2:
            return {
                "risk": "High",
                "message": "Possible Acute Kidney Injury."
            }

        return {
            "risk": "Low",
            "message": "Creatinine does not indicate high AKI risk."
        }
