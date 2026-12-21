from rest_framework.decorators import api_view
from rest_framework.response import Response
from apps.clinical.models import Encounter

@api_view(["GET"])
def fhir_encounter(request, pk):

    encounter = Encounter.objects.get(id=pk)

    data = {
        "resourceType": "Encounter",
        "id": encounter.id,
        "status": encounter.status.lower(),
        "subject": {
            "reference": f"Patient/{encounter.patient.id}"
        },
        "period": {
            "start": encounter.start_time,
            "end": encounter.end_time
        }
    }

    return Response(data)