from django.db.models import Count, Sum, Avg
from django.utils import timezone

from apps.hr.models import Staff, Attendance, Leave, Payslip
from apps.clinical.models import Encounter, Vital, ClinicalEvent


class ReportService:

    # =========================
    # 👨‍⚕️ HR REPORTS
    # =========================
    @staticmethod
    def staff_summary():
        return {
            "total_staff": Staff.objects.count(),
            "active_staff": Staff.objects.filter(is_active=True).count(),
            "by_role": list(
                Staff.objects.values("role")
                .annotate(count=Count("id"))
            ),
            "by_department": list(
                Staff.objects.values("department__name")
                .annotate(count=Count("id"))
            )
        }

    @staticmethod
    def attendance_summary():
        today = timezone.now().date()

        return {
            "today": list(
                Attendance.objects.filter(date=today)
                .values("status")
                .annotate(count=Count("id"))
            ),
            "overall": list(
                Attendance.objects.values("status")
                .annotate(count=Count("id"))
            )
        }

    @staticmethod
    def leave_summary():
        return list(
            Leave.objects.values("status")
            .annotate(count=Count("id"))
        )

    # =========================
    # 💰 PAYROLL REPORTS
    # =========================
    @staticmethod
    def payroll_summary(month, year):
        qs = Payslip.objects.filter(month=month, year=year)

        return {
            "total_payout": qs.aggregate(total=Sum("net_salary"))["total"] or 0,
            "total_deductions": qs.aggregate(total=Sum("deductions"))["total"] or 0,
            "total_allowances": qs.aggregate(total=Sum("allowances"))["total"] or 0,
            "staff_count": qs.count(),
        }

    # =========================
    # 🏥 CLINICAL REPORTS
    # =========================
    @staticmethod
    def encounter_summary():
        return {
            "total": Encounter.objects.count(),
            "by_type": list(
                Encounter.objects.values("encounter_type")
                .annotate(count=Count("id"))
            ),
            "by_status": list(
                Encounter.objects.values("status")
                .annotate(count=Count("id"))
            )
        }

    @staticmethod
    def alert_summary():
        return list(
            ClinicalEvent.objects.filter(event_type="ALERT")
            .values("event_type")
            .annotate(count=Count("id"))
        )

    @staticmethod
    def vitals_analytics():
        return {
            "avg_temp": Vital.objects.aggregate(avg=Avg("temperature"))["avg"],
            "avg_pulse": Vital.objects.aggregate(avg=Avg("pulse_rate"))["avg"],
            "avg_spo2": Vital.objects.aggregate(avg=Avg("spo2"))["avg"],
        }

    # =========================
    # 📊 DASHBOARD (ALL-IN-ONE)
    # =========================
    @staticmethod
    def dashboard(month, year):
        return {
            "hr": ReportService.staff_summary(),
            "attendance": ReportService.attendance_summary(),
            "leave": ReportService.leave_summary(),
            "payroll": ReportService.payroll_summary(month, year),
            "clinical": ReportService.encounter_summary(),
            "alerts": ReportService.alert_summary(),
            "vitals": ReportService.vitals_analytics(),
        }