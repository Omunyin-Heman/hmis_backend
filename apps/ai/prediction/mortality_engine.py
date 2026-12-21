class MortalityEngine:

    @staticmethod
    def predict(patient):

        age = patient.get("age", 0)

        score = 0

        if age > 75:
            score += 2

        if patient.get("critical"):
            score += 3

        return {
            "risk": (
                "High"
                if score >= 4
                else "Moderate"
                if score >= 2
                else "Low"
            )
        }