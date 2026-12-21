from apps.clinical.models import Encounter


class TimelineBuilder:

    """
    Creates chronological patient timeline.
    """

    @staticmethod
    def build(patient):

        timeline = []

        encounters = (
            Encounter.objects
            .filter(patient=patient)
            .prefetch_related("diagnoses")
            .order_by("visit_date", "created_at")
        )

        for visit in encounters:

            diagnoses = list(
                visit.diagnoses.values_list(
                    "name",
                    flat=True,
                )
            )

            timeline.append({

                "date": visit.visit_date.isoformat()
                if visit.visit_date else None,

                "title": "Clinical Encounter",

                "description": ", ".join(diagnoses)
                if diagnoses
                else "Clinical encounter",

            })

        return timeline
