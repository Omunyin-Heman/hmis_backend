class SepsisEngine:

    @staticmethod
    def predict(patient):

        score = 0

        vitals = patient.get("vitals", {})

        if vitals.get("temperature", 0) > 38.5:
            score += 1

        if vitals.get("heart_rate", 0) > 90:
            score += 1

        if vitals.get("respiratory_rate", 0) > 22:
            score += 1

        if score >= 2:
            return {
                "risk": "High",
                "score": score,
                "message": "Possible sepsis. Immediate assessment recommended."
            }

        return {
            "risk": "Low",
            "score": score,
            "message": "No evidence of sepsis."
        }