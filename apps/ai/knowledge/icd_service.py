from apps.clinical.models import ICD10


class ICDService:

    @staticmethod
    def suggest(patient):

        diagnoses = patient.get("diagnoses", [])

        codes = []

        for diagnosis in diagnoses:

            icd = ICD10.objects.filter(
                code=diagnosis.code
            ).first()

            codes.append(
                {
                    "diagnosis": diagnosis.name,
                    "icd10": icd.code if icd else diagnosis.code,
                    "description": icd.name if icd else diagnosis.description,
                    "matched": bool(icd),
                }
            )

        return codes