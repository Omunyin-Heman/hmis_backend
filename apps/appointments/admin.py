from django.contrib import admin

from .models import (
    Appointment,
    DoctorSchedule,
    AppointmentNote,
    AppointmentReminder,
)

@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "patient",
        "provider",
        "appointment_date",
        "appointment_time",
        "status",
        "priority",
    )

    list_filter = (
        "status",
        "priority",
        "appointment_date",
    )

    search_fields = (
        "patient__first_name",
        "patient__last_name",
        "patient__patient_number",
        "reason",
    )

    ordering = (
        "-appointment_date",
        "-appointment_time",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )


@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):

    list_display = (
        "doctor",
        "day",
        "start_time",
        "end_time",
        "is_available",
    )

    list_filter = (
        "day",
        "is_available",
    )

    search_fields = (
        "doctor__first_name",
        "doctor__last_name",
        "doctor__email",
    )


@admin.register(AppointmentNote)
class AppointmentNoteAdmin(admin.ModelAdmin):

    list_display = (
        "appointment",
        "author",
        "created_at",
    )

    search_fields = (
        "appointment__patient__first_name",
        "appointment__patient__last_name",
        "note",
    )


@admin.register(AppointmentReminder)
class AppointmentReminderAdmin(admin.ModelAdmin):

    list_display = (
        "appointment",
        "reminder_time",
        "sent",
    )

    list_filter = (
        "sent",
    )