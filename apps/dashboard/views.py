from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import DashboardService
from .serializers import DashboardResponseSerializer


class DashboardAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        period = request.query_params.get("period", "today")

        dashboard = DashboardService.build_dashboard(
            facility=request.user.facility,
            period=period,
        )

        serializer = DashboardResponseSerializer(instance=dashboard)

        return Response(serializer.data)