from rest_framework import serializers

from .models import (
    Appointment,
    DoctorSchedule,
    AppointmentNote,
    AppointmentReminder,
)


class AppointmentSerializer(serializers.ModelSerializer):

    patient_name = serializers.StringRelatedField(
        source="patient",
        read_only=True,
    )

    provider_name = serializers.SerializerMethodField()

    department_name = serializers.SerializerMethodField()

    # ==========================================================
    # NEW
    # ==========================================================

    encounter_id = serializers.IntegerField(
        source="encounter.id",
        read_only=True,
    )

    class Meta:
        model = Appointment

        fields = "__all__"

        read_only_fields = (
            "queue_number",
            "visit_number",
            "status",
            "checked_in_at",
            "consultation_started_at",
            "completed_at",
            "created_at",
            "updated_at",
            "created_by",
            "encounter_id",   # NEW
            "facility",
        )

    def get_provider_name(self, obj):
        if obj.provider:
            return obj.provider.get_full_name() or obj.provider.username
        return None

    def get_department_name(self, obj):
        if obj.department:
            return str(obj.department)
        return None

    def validate(self, attrs):

        request = self.context.get("request")
        user = getattr(request, "user", None)

        # Doctors cannot set billing or reminder-management fields.
        if getattr(user, "role", None) == "doctor":
            attrs.pop("payment_status", None)
            attrs.pop("reminder_sent", None)

        duration = attrs.get("duration", 30)

        if duration <= 0:
            raise serializers.ValidationError(
                {
                    "duration": "Duration must be greater than zero."
                }
            )

        return attrs


class DoctorScheduleSerializer(serializers.ModelSerializer):

    doctor_name = serializers.SerializerMethodField()

    class Meta:
        model = DoctorSchedule

        fields = "__all__"

    def get_doctor_name(self, obj):
        return obj.doctor.get_full_name() or obj.doctor.username


class AppointmentNoteSerializer(serializers.ModelSerializer):

    author_name = serializers.SerializerMethodField()

    class Meta:
        model = AppointmentNote

        fields = "__all__"

        read_only_fields = (
            "created_at",
        )

    def get_author_name(self, obj):
        if obj.author:
            return obj.author.get_full_name() or obj.author.username
        return None


class AppointmentReminderSerializer(serializers.ModelSerializer):

    class Meta:
        model = AppointmentReminder

        fields = "__all__"

        read_only_fields = (
            "created_at",
        )
