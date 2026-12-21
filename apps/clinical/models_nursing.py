from django.conf import settings
from django.db import models

from .models import Admission


class NursingTask(models.Model):

    PRIORITY = [
        ("LOW", "Low"),
        ("NORMAL", "Normal"),
        ("HIGH", "High"),
        ("CRITICAL", "Critical"),
    ]

    STATUS = [
        ("PENDING", "Pending"),
        ("IN_PROGRESS", "In Progress"),
        ("DONE", "Done"),
        ("CANCELLED", "Cancelled"),
    ]

    admission = models.ForeignKey(
        Admission,
        related_name="nursing_tasks",
        on_delete=models.CASCADE,
    )

    title = models.CharField(
        max_length=255,
    )

    description = models.TextField(
        blank=True,
    )

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY,
        default="NORMAL",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="PENDING",
    )

    due_time = models.DateTimeField(
        null=True,
        blank=True,
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="assigned_nursing_tasks",
        on_delete=models.SET_NULL,
    )

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="completed_nursing_tasks",
        on_delete=models.SET_NULL,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "status",
            "due_time",
        ]

    def __str__(self):
        return self.title

class ShiftHandover(models.Model):

    SHIFT = [
        ("DAY", "Day"),
        ("EVENING", "Evening"),
        ("NIGHT", "Night"),
    ]

    admission = models.ForeignKey(
        Admission,
        related_name="handovers",
        on_delete=models.CASCADE,
    )

    shift = models.CharField(
        max_length=20,
        choices=SHIFT,
    )

    outgoing_nurse = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="shift_out",
        on_delete=models.SET_NULL,
        null=True,
    )

    incoming_nurse = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="shift_in",
        on_delete=models.SET_NULL,
        null=True,
    )

    summary = models.TextField()

    pending_tasks = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return f"{self.admission} - {self.shift}"