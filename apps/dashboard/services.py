from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from datetime import timedelta

from apps.patients.models import Patient
from apps.clinical.models import (
    Encounter,
    Admission,
    ClinicalOrder,
    ClinicalEvent,
    FollowUp,
)

# Enable these imports once those modules are ready
# from apps.finance.models import Invoice
# from apps.insurance.models import InsuranceClaim
# from apps.ai.models import AIAuditLog


class DashboardService:
    """
    Enterprise Dashboard Service

    Aggregates information across the HMIS.

    This service never owns data.
    It only reads data from the various modules.
    """

    # ==========================================================
    # STATISTICS
    # ==========================================================

    @classmethod
    def get_statistics(cls, facility):
        today = timezone.localdate()

        total_patients = Patient.objects.filter(
            created_by__facility=facility
        ).count()

        patients_today = Patient.objects.filter(
            created_by__facility=facility,
            created_at__date=today,
        ).count()

        active_admissions = Admission.objects.filter(
            encounter__patient__created_by__facility=facility,
            is_active=True,
        ).count()

        encounters_today = Encounter.objects.filter(
            patient__created_by__facility=facility,
            visit_date__date=today,
        ).count()

        pending_lab_orders = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            order_type="LAB",
            status="PENDING",
        ).count()

        pending_radiology_orders = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            order_type="RAD",
            status="PENDING",
        ).count()

        pending_prescriptions = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            order_type="MED",
            status="PENDING",
        ).count()

        today_revenue = Decimal("0.00")
        pending_claims = 0
        ai_alerts = 0

        return {
            "total_patients": total_patients,
            "patients_today": patients_today,
            "active_admissions": active_admissions,
            "encounters_today": encounters_today,
            "pending_lab_orders": pending_lab_orders,
            "pending_radiology_orders": pending_radiology_orders,
            "pending_prescriptions": pending_prescriptions,
            "today_revenue": today_revenue,
            "pending_claims": pending_claims,
            "ai_alerts": ai_alerts,
        }
    # ==========================================================
    # RECENT ACTIVITY
    # ==========================================================

    @classmethod
    def get_recent_activity(cls, facility):
        events = ClinicalEvent.objects.select_related(
            "encounter",
            "encounter__patient",
        ).filter(
            encounter__patient__created_by__facility=facility,
        ).order_by("-created_at")[:10]

        activity = []

        for event in events:
            activity.append({
                "time": event.created_at.strftime("%H:%M"),
                "module": "Clinical",
                "activity": event.title,
                "patient": str(event.encounter.patient),
                "visit_number": event.encounter.visit_number,
            })

        return activity

    # ==========================================================
    # ALERTS
    # ==========================================================

    @classmethod
    def get_alerts(cls, facility):
        alerts = []

        pending_followups = FollowUp.objects.filter(
            encounter__patient__created_by__facility=facility,
            status="PENDING",
        ).count()

        if pending_followups:
            alerts.append({
                "level": "warning",
                "title": "Pending Follow-ups",
                "message": f"{pending_followups} follow-up appointments require attention.",
            })

        stat_orders = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            priority="STAT",
            status="PENDING",
        ).count()

        if stat_orders:
            alerts.append({
                "level": "danger",
                "title": "STAT Orders",
                "message": f"{stat_orders} STAT clinical orders are awaiting completion.",
            })

        urgent_orders = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            priority="URGENT",
            status="PENDING",
        ).count()

        if urgent_orders:
            alerts.append({
                "level": "info",
                "title": "Urgent Orders",
                "message": f"{urgent_orders} urgent clinical orders are pending.",
            })

        waiting_patients = Encounter.objects.filter(
            patient__created_by__facility=facility,
            status="WAITING",
        ).count()

        if waiting_patients >= 10:
            alerts.append({
                "level": "warning",
                "title": "Waiting Queue",
                "message": f"{waiting_patients} patients are currently waiting.",
            })

        return alerts

    # ==========================================================
    # NOTIFICATIONS
    # ==========================================================
    @classmethod
    def get_notifications(cls, facility):
        notifications = []

        completed_today = Encounter.objects.filter(
            patient__created_by__facility=facility,
            status="COMPLETED",
            visit_date__date=timezone.localdate(),
        ).count()

        notifications.append({
            "title": "Completed Encounters",
            "message": f"{completed_today} encounters completed today.",
        })

        new_admissions = Admission.objects.filter(
            encounter__patient__created_by__facility=facility,
            admission_date__date=timezone.localdate(),
        ).count()

        notifications.append({
            "title": "Admissions Today",
            "message": f"{new_admissions} new admissions today.",
        })

        verified_results = ClinicalOrder.objects.filter(
            encounter__patient__created_by__facility=facility,
            order_type="LAB",
            status="COMPLETED",
        ).count()

        notifications.append({
            "title": "Completed Lab Orders",
            "message": f"{verified_results} laboratory orders completed.",
        })

        return notifications

    # ==========================================================
    # CHARTS
    # ==========================================================

    @classmethod
    def get_patient_trends(cls, facility):
        today = timezone.localdate()
        data = []

        for i in range(11, -1, -1):
            day = today - timedelta(days=i)

            count = Patient.objects.filter(
                created_by__facility=facility,
                created_at__date=day,
            ).count()

            data.append({
                "label": day.strftime("%d %b"),
                "value": count,
            })

        return data

    @classmethod
    def get_admission_trends(cls, facility):
        today = timezone.localdate()
        data = []

        for i in range(11, -1, -1):
            day = today - timedelta(days=i)

            count = Admission.objects.filter(
                encounter__patient__created_by__facility=facility,
                admission_date__date=day,
            ).count()

            data.append({
                "label": day.strftime("%d %b"),
                "value": count,
            })

        return data

    @classmethod
    def get_revenue_trends(cls, facility):
        today = timezone.localdate()
        data = []

        for i in range(11, -1, -1):
            day = today - timedelta(days=i)

            data.append({
                "label": day.strftime("%d %b"),
                "value": 0,
            })

        return data

    @classmethod
    def get_lab_trends(cls, facility):
        today = timezone.localdate()
        data = []

        for i in range(11, -1, -1):
            day = today - timedelta(days=i)

            count = ClinicalOrder.objects.filter(
                encounter__patient__created_by__facility=facility,
                order_type="LAB",
                created_at__date=day,
            ).count()

            data.append({
                "label": day.strftime("%d %b"),
                "value": count,
            })

        return data

    @classmethod
    def get_radiology_trends(cls, facility):
        today = timezone.localdate()
        data = []

        for i in range(11, -1, -1):
            day = today - timedelta(days=i)

            count = ClinicalOrder.objects.filter(
                encounter__patient__created_by__facility=facility,
                order_type="RAD",
                created_at__date=day,
            ).count()

            data.append({
                "label": day.strftime("%d %b"),
                "value": count,
            })

        return data

    # ==========================================================
    # DASHBOARD
    # ==========================================================

    @classmethod
    def build_dashboard(cls, facility, period="today"):
        return {
            "statistics": cls.get_statistics(facility),
            "activities": cls.get_recent_activity(facility),
            "alerts": cls.get_alerts(facility),
            "notifications": cls.get_notifications(facility),
            "charts": {
                "patient_trends": cls.get_patient_trends(facility),
                "admission_trends": cls.get_admission_trends(facility),
                "revenue_trends": cls.get_revenue_trends(facility),
                "laboratory_workload": cls.get_lab_trends(facility),
                "radiology_workload": cls.get_radiology_trends(facility),
            },
        }