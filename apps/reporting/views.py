from rest_framework.views import APIView
from rest_framework.response import Response
from datetime import datetime
from .services.report_service import ReportService
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.utils import timezone
from datetime import timedelta
from apps.hr.models import Staff, Attendance
from apps.clinical.models import Vital
from django.db.models import Q
from django.http import JsonResponse


from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_stats(request):
    return Response({
        "total_patients": 12458,
        "opd_visits": 342,
        "lab_tests": 1245,
        "bed_occupancy": 78
    })

class DashboardReportView(APIView):

    def get(self, request):
        month = int(request.GET.get("month", datetime.now().month))
        year = int(request.GET.get("year", datetime.now().year))

        data = ReportService.dashboard(month, year)

        return Response(data)


@staff_member_required
@api_view(["GET"])
def dashboard(request):
    return Response({
        "total_patients": 100,
        "opd_visits": 50,
        "lab_tests": 20,
        "bed_occupancy": 80,
        "maternal_mortality": 342,
        "under5_mortality": 45,
        "immunization": 89,
    })

    today = timezone.now().date()
    last_7_days = today - timedelta(days=7)

    vitals = Vital.objects.filter(recorded_at__date__gte=last_7_days).order_by("recorded_at")

    context = {
        "total_staff": Staff.objects.count(),
        "active_staff": Staff.objects.filter(is_active=True).count(),
        "today_attendance": Attendance.objects.filter(date=today).count(),
        "critical_vitals": Vital.objects.filter(
            Q(systolic_bp__gte=180) |
            Q(diastolic_bp__gte=120)
        ).count(),

        # Charts data
        "vitals_labels": [v.recorded_at.strftime("%d-%m") for v in vitals],
        "spo2_data": [v.spo2 or 0 for v in vitals],
        "pulse_data": [v.pulse_rate or 0 for v in vitals],
    }

    return render(request, "admin/reporting/dashboard.html", context)