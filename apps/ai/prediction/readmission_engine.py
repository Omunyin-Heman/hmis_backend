class ReadmissionEngine:

    @staticmethod
    def predict(patient):

        admissions = len(
            patient.get("encounters", [])
        )

        if admissions >= 3:
            return {
                "risk": "High",
                "probability": 0.82,
            }

        return {
            "risk": "Low",
            "probability": 0.18,
        }