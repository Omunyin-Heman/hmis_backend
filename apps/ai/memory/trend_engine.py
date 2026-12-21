from apps.laboratory.models import LabResult


class TrendEngine:

    """
    Detect laboratory trends.
    """

    @staticmethod
    def analyze(patient):

        labs = (
            LabResult.objects
            .filter(order__encounter__patient=patient)
            .order_by("created_at")
        )

        trends = []

        previous = {}

        for lab in labs:

            data = lab.result_data or {}

            if not isinstance(data, dict):
                continue

            for name, value in data.items():

                if name in previous:

                    trends.append({
                        "test": name,
                        "previous": previous[name],
                        "current": value,
                    })

                previous[name] = value

        return trends
