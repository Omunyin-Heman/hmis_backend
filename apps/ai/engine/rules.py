class ClinicalRules:

    @staticmethod
    def evaluate(patient):

        alerts = []

        diagnoses = patient.get("diagnoses", [])

        vitals = patient.get("vitals", {})

        if vitals.get("spo2", 100) < 90:
            alerts.append(
                "Critical oxygen saturation."
            )

        if vitals.get("temperature", 0) > 39:
            alerts.append(
                "High fever."
            )

        if (
            "Diabetes" in diagnoses
            and vitals.get("glucose", 0) > 16
        ):
            alerts.append(
                "Poor glycemic control."
            )

        return alerts