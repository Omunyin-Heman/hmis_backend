from .repository import GUIDELINES


class GuidelineMatcher:

    @staticmethod
    def match(patient):

        diagnoses = str(
            patient.get("diagnoses", "")
        ).lower()

        matches = []

        for disease, guideline in GUIDELINES.items():

            if disease in diagnoses:
                matches.append(guideline)

        return matches