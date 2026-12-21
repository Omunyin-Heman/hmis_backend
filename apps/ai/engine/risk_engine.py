class RiskEngine:
    """
    Simple clinical risk scoring.
    """

    @staticmethod
    def calculate(patient):

        score = 0

        diagnoses = patient.get("diagnoses", [])

        vitals = patient.get("vitals", {})

        age = patient.get("age", 0)

        if age >= 65:
            score += 2

        if "Hypertension" in diagnoses:
            score += 2

        if "Diabetes" in diagnoses:
            score += 2

        if vitals.get("temperature", 0) >= 38.5:
            score += 2

        if vitals.get("spo2", 100) < 90:
            score += 3

        if score >= 7:
            level = "High"

        elif score >= 4:
            level = "Moderate"

        else:
            level = "Low"

        return {
            "score": score,
            "level": level,
        }