class DeteriorationEngine:

    @staticmethod
    def predict(patient):

        vitals = patient.get("vitals", {})

        score = 0

        if vitals.get("spo2", 100) < 92:
            score += 2

        if vitals.get("heart_rate", 0) > 120:
            score += 2

        if vitals.get("systolic_bp", 120) < 90:
            score += 3

        return {
            "score": score,
            "risk": (
                "High"
                if score >= 4
                else "Moderate"
                if score >= 2
                else "Low"
            ),
        }