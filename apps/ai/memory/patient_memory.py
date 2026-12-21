from apps.clinical.models import Encounter


class PatientMemory:

    """
    Longitudinal Patient Memory
    """

    @staticmethod
    def build(patient):

        encounters = (
            Encounter.objects
            .filter(patient=patient)
            .prefetch_related("diagnoses")
            .order_by("-visit_date", "-created_at")
        )

        history = []

        for encounter in encounters:

            diagnoses = [
                {
                    "code": diagnosis.code,
                    "name": diagnosis.name,
                    "description": diagnosis.description,
                    "is_primary": diagnosis.is_primary,
                }
                for diagnosis in encounter.diagnoses.all()
            ]

            history.append({
                "date": encounter.visit_date.isoformat()
                if encounter.visit_date else None,
                "diagnoses": diagnoses,
                "notes": "",
            })

        return history
