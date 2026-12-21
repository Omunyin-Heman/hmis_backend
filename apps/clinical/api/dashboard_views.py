from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.clinical.models import Bed


@api_view(["GET"])
def bed_dashboard(request):

    total = Bed.objects.count()

    occupied = Bed.objects.filter(
        is_occupied=True
    ).count()

    available = Bed.objects.filter(
        is_occupied=False
    ).count()

    return Response(
        {
            "total": total,
            "occupied": occupied,
            "available": available,
            "occupancy_rate": (
                occupied / total * 100
            ) if total else 0,
        }
    )