from django.db import transaction
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from apps.clinical.models import ClinicalEvent


# =========================
# 🚨 ALERT SERVICE
# =========================
class AlertService:
    @staticmethod
    @transaction.atomic
    def generate_from_vitals(vital):
        """
        Generate a ClinicalEvent whenever abnormal vitals are detected.
        """

        severity, title, message = AlertService._evaluate(vital)

        if severity is None:
            return None

        alert = ClinicalEvent.objects.create(
            encounter=vital.encounter,
            event_type="ALERT",
            title=title,
            data={
                "severity": severity,
                "message": message,
                "temperature": vital.temperature,
                "pulse": vital.pulse_rate,
                "spo2": vital.spo2,
                "blood_pressure": f"{vital.systolic_bp}/{vital.diastolic_bp}",
            },
        )

        AlertService._broadcast(alert)

        return alert

    # =========================
    # 🧠 CLINICAL RULE ENGINE
    # =========================
    @staticmethod
    def _evaluate(vital):

        # 🔴 CRITICAL
        if (
            (vital.spo2 is not None and vital.spo2 < 90)
            or
            (vital.systolic_bp is not None and vital.systolic_bp >= 180)
            or
            (vital.diastolic_bp is not None and vital.diastolic_bp >= 120)
        ):
            return (
                "CRITICAL",
                "Critical Vital Signs",
                f"SpO₂={vital.spo2}%, BP={vital.systolic_bp}/{vital.diastolic_bp}"
            )

        # 🟠 HIGH
        if (
            (vital.systolic_bp is not None and vital.systolic_bp >= 140)
            or
            (vital.diastolic_bp is not None and vital.diastolic_bp >= 90)
            or
            (vital.pulse_rate is not None and vital.pulse_rate > 100)
        ):
            return (
                "HIGH",
                "Abnormal Vital Signs",
                f"Pulse={vital.pulse_rate}, BP={vital.systolic_bp}/{vital.diastolic_bp}"
            )

        # 🟡 MEDIUM
        if vital.temperature is not None and vital.temperature >= 38:
            return (
                "MEDIUM",
                "Fever Detected",
                f"Temperature={vital.temperature}°C"
            )

        return None, None, None

    # =========================
    # 📡 WEBSOCKET BROADCAST
    # =========================
    @staticmethod
    def _broadcast(alert):
        try:
            channel_layer = get_channel_layer()

            async_to_sync(channel_layer.group_send)(
                "global_alerts",
                {
                    "type": "send_alert",
                    "data": {
                        "id": alert.id,
                        "encounter": alert.encounter.id,
                        "severity": alert.data.get("severity"),
                        "title": alert.title,
                        "message": alert.data.get("message"),
                        "created_at": str(alert.created_at),
                    },
                },
            )

        except Exception as e:
            print(f"[ALERT BROADCAST ERROR] {e}")