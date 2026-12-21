from django.contrib import admin
from django.utils import timezone
from datetime import timedelta
from django.db import models
from django.db.models import Q

from apps.hr.models import Staff, Attendance
from apps.clinical.models import Vital, Encounter


# =========================
# REPORTING DASHBOARD MODEL
# =========================
class ReportingDashboard(models.Model):
    class Meta:
        verbose_name = "Reporting Dashboard"
        verbose_name_plural = "Reporting Dashboard"
        managed = False

    def __str__(self):
        return "Reporting Dashboard"


# =========================
# DASHBOARD ADMIN
# =========================
@admin.register(ReportingDashboard)
class ReportingDashboardAdmin(admin.ModelAdmin):
    change_list_template = "admin/reporting/kpi_dashboard.html"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        today = timezone.now().date()
        last_7_days = today - timedelta(days=7)

        extra_context = extra_context or {}

        # HR KPIs
        extra_context["total_staff"] = Staff.objects.count()
        extra_context["active_staff"] = Staff.objects.filter(
            is_active=True
        ).count()

        extra_context["today_attendance"] = Attendance.objects.filter(
            date=today
        ).count()

        # Clinical KPIs
        extra_context["critical_vitals"] = Vital.objects.filter(
            Q(systolic_bp__gte=180) |
            Q(diastolic_bp__gte=120) |
            Q(spo2__lt=90)
        ).count()

        extra_context["recent_encounters"] = Encounter.objects.filter(
            created_at__date__gte=last_7_days
        ).count()

        return super().changelist_view(
            request,
            extra_context=extra_context,
        )