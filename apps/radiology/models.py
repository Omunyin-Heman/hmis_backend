from django.db import models
from django.conf import settings

from apps.patients.models import Patient
from apps.clinical.models import Encounter


# ==========================================================
# STUDY TYPES
# ==========================================================

class RadiologyStudyType(models.Model):
    name = models.CharField(max_length=150, unique=True)
    modality = models.CharField(max_length=50)

    description = models.TextField(blank=True)

    active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Radiology Study Type"
        verbose_name_plural = "Radiology Study Types"

    def __str__(self):
        return self.name


# ==========================================================
# RADIOLOGY ORDER
# ==========================================================

class RadiologyOrder(models.Model):

    PRIORITY = (
        ("Routine", "Routine"),
        ("Urgent", "Urgent"),
        ("STAT", "STAT"),
    )

    STATUS = (
        ("Ordered", "Ordered"),
        ("Scheduled", "Scheduled"),
        ("In Progress", "In Progress"),
        ("Completed", "Completed"),
        ("Reported", "Reported"),
        ("Verified", "Verified"),
        ("Cancelled", "Cancelled"),
    )

    patient = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        related_name="radiology_orders",
    )

    encounter = models.ForeignKey(
        Encounter,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="radiology_orders",
    )

    study_type = models.ForeignKey(
        RadiologyStudyType,
        on_delete=models.PROTECT,
    )

    clinical_indication = models.TextField()

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY,
        default="Routine",
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS,
        default="Ordered",
    )

    ordered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="radiology_orders_requested",
    )

    scheduled_date = models.DateTimeField(
        null=True,
        blank=True,
    )

    performed_date = models.DateTimeField(null=True, blank=True)

    # DICOM / PACS integration
    dicom_study_instance_uid = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        db_index=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.patient} - {self.study_type}"


# ==========================================================
# RADIOLOGY IMAGE
# ==========================================================

class RadiologyImage(models.Model):

    order = models.ForeignKey(
        RadiologyOrder,
        on_delete=models.CASCADE,
        related_name="images",
    )

    image = models.ImageField(
        upload_to="radiology/images/",
    )

    description = models.CharField(
        max_length=255,
        blank=True,
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
    )

    uploaded_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return self.description or f"Image {self.pk}"


# ==========================================================
# RADIOLOGY REPORT
# ==========================================================

class RadiologyReport(models.Model):

    STATUS = (
        ("Draft", "Draft"),
        ("Final", "Final"),
        ("Verified", "Verified"),
    )

    order = models.OneToOneField(
        RadiologyOrder,
        on_delete=models.CASCADE,
        related_name="report",
    )

    findings = models.TextField()

    impression = models.TextField()

    recommendation = models.TextField(
        blank=True,
    )

    radiologist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="radiology_reports",
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="Draft",
    )

    reported_at = models.DateTimeField(
        auto_now_add=True,
    )

    verified_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-reported_at"]

    def __str__(self):
        return f"Report #{self.pk}"