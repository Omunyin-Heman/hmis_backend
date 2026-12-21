class GuidelineService:

    @staticmethod
    def search(patient):

        diagnoses = patient.get("diagnoses", [])

        recommendations = []

        for diagnosis in diagnoses:

            recommendations.append(
                {
                    "diagnosis": diagnosis,
                    "source": "WHO",
                    "recommendation":
                        f"Guideline placeholder for {diagnosis}",
                }
            )

        return recommendations