from django.db import models
from django.conf import settings
from apps.clinical.models import Encounter

APPOINTMENT_TYPES = [
    ("consultation", "Consultation"),
    ("follow_up", "Follow Up"),
    ("review", "Review"),
    ("procedure", "Procedure"),
    ("telemedicine", "Telemedicine"),
    ("vaccination", "Vaccination"),
    ("laboratory", "Laboratory"),
    ("radiology", "Radiology"),
    ("physiotherapy", "Physiotherapy"),
]

SOURCE_CHOICES = [
    ("walk_in", "Walk In"),
    ("online", "Online"),
    ("referral", "Referral"),
    ("emergency", "Emergency"),
]

PAYMENT_STATUS = [
    ("pending", "Pending"),
    ("paid", "Paid"),
    ("waived", "Waived"),
    ("insurance", "Insurance"),
]

class Appointment(models.Model):

    STATUS_CHOICES = [
        ("scheduled", "Scheduled"),
        ("confirmed", "Confirmed"),
        ("checked_in", "Checked In"),
        ("waiting", "Waiting"),
        ("consulting", "Consulting"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
        ("no_show", "No Show"),
        ("rescheduled", "Rescheduled"),
    ]

    PRIORITY_CHOICES = [
        ("routine", "Routine"),
        ("urgent", "Urgent"),
        ("emergency", "Emergency"),
    ]

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.CASCADE,
        related_name="appointments",
    )

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
    )

    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments",
    )

    appointment_type = models.CharField(
        max_length=30,
        choices=APPOINTMENT_TYPES,
        default="consultation",
    )

    department = models.ForeignKey(
        "hr.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    clinic_room = models.CharField(
        max_length=50,
        blank=True,
    )

    visit_number = models.PositiveIntegerField(
        default=1,
    )

    source = models.CharField(
        max_length=20,
        choices=SOURCE_CHOICES,
        default="walk_in",
    )

    cancel_reason = models.TextField(
        blank=True,
    )

    reschedule_reason = models.TextField(
        blank=True,
    )

    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS,
        default="pending",
    )

    predicted_no_show = models.BooleanField(
        default=False,
    )

    reminder_sent = models.BooleanField(
        default=False,
    )

    appointment_date = models.DateField()

    appointment_time = models.TimeField()

    duration = models.PositiveIntegerField(
        default=30,
        help_text="Duration in minutes",
    )

    reason = models.TextField()

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default="routine",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="scheduled",
    )

    queue_number = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    checked_in_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    consultation_started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_appointments",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    encounter = models.OneToOneField(
        Encounter,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointment",
    )

    class Meta:
        ordering = [
            "appointment_date", 
            "appointment_time"
        ]

        indexes = [
            models.Index(fields=["appointment_date"]),
            models.Index(fields=["status"]),
            models.Index(fields=["provider"]),
            models.Index(fields=["patient"]),
            models.Index(fields=["queue_number"]),
        ]
    def __str__(self):
        return (
            f"{self.patient} | "
            f"{self.appointment_date} "
            f"{self.appointment_time}"
        )

class DoctorSchedule(models.Model):

    DAYS = [
        ("monday", "Monday"),
        ("tuesday", "Tuesday"),
        ("wednesday", "Wednesday"),
        ("thursday", "Thursday"),
        ("friday", "Friday"),
        ("saturday", "Saturday"),
        ("sunday", "Sunday"),
    ]

    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="schedules",
    )

    day = models.CharField(
        max_length=20,
        choices=DAYS,
    )

    start_time = models.TimeField()

    end_time = models.TimeField()

    is_available = models.BooleanField(
        default=True,
    )

    class Meta:
        unique_together = ["doctor", "day"]
        ordering = ["doctor", "day"]

    def __str__(self):
        return f"{self.doctor} - {self.day}"

class AppointmentNote(models.Model):

    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.CASCADE,
        related_name="notes",
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
    )

    note = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Note for {self.appointment}"

class AppointmentReminder(models.Model):

    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.CASCADE,
        related_name="reminders",
    )

    sent = models.BooleanField(
        default=False,
    )

    reminder_time = models.DateTimeField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["reminder_time"]

    def __str__(self):
        status = "Sent" if self.sent else "Pending"
        return f"{status} reminder for {self.appointment}"