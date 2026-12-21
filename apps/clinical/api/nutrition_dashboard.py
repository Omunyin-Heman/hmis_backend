from django.utils import timezone

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.clinical.models import (
    NutritionAssessment,
    NutritionMonitoring,
)
from apps.clinical.api.ward_views import (
    _facility_queryset,
    _require_grant,
)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def nutrition_dashboard(request):
    _require_grant(
        request,
        "clinical_nutrition",
        "view",
    )

    assessments_queryset = _facility_queryset(
        NutritionAssessment.objects.all(),
        request,
        relation="admission__encounter__",
    )

    monitoring_queryset = _facility_queryset(
        NutritionMonitoring.objects.all(),
        request,
        relation=(
            "intervention__diagnosis__assessment__"
            "admission__encounter__"
        ),
    )

    assessments = assessments_queryset.count()

    underweight = assessments_queryset.filter(
        bmi__lt=18.5,
    ).count()

    overweight = assessments_queryset.filter(
        bmi__gte=25,
    ).count()

    reviews_due = monitoring_queryset.filter(
        next_review__isnull=False,
        next_review__lte=timezone.localdate(),
    ).count()

    return Response(
        {
            "assessments": assessments,
            "underweight": underweight,
            "overweight": overweight,
            "reviews_due": reviews_due,
        }
    )
