from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services import (
    detect_abnormal_bills,
    detect_overactive_doctors,
    detect_stock_anomalies,
    detect_suspicious_claims
)


@api_view(["GET"])
def intelligence_dashboard(request):
    return Response({
        "abnormal_bills": detect_abnormal_bills().count(),
        "overactive_doctors": len(detect_overactive_doctors()),
        "stock_anomalies": len(detect_stock_anomalies()),
        "suspicious_claims": detect_suspicious_claims().count(),
    })