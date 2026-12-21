from django.db import models, connection, transaction
from django.utils import timezone
from apps.core.models import Facility, User

class Patient(models.Model):
    GENDER_CHOICES = [
        ("M", "Male"),
        ("F", "Female"),
        ("O", "Other"),
    ]

    patient_number = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
    )

    first_name = models.CharField(max_length=100)
    middle_name = models.CharField(max_length=100, blank=True, null=True)
    last_name = models.CharField(max_length=100)

    date_of_birth = models.DateField()

    gender = models.CharField(
        max_length=1,
        choices=GENDER_CHOICES,
    )

    phone = models.CharField(
        max_length=20,
        blank=True,
        null=True,
    )

    address = models.TextField(
        blank=True,
        null=True,
    )

    national_id = models.CharField(
        max_length=50,
        unique=True,
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_patients",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        creating = self.pk is None

        if creating and not self.patient_number:
            if connection.vendor != "postgresql":
                raise RuntimeError(
                    "Year-based patient numbering requires PostgreSQL."
                )

            registration_year = timezone.localdate().year
            year_suffix = str(registration_year)[-2:]

            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s, %s)",
                        [731904, registration_year],
                    )

                existing_numbers = Patient.objects.filter(
                    patient_number__endswith=f"/{year_suffix}"
                ).values_list("patient_number", flat=True)

                highest_sequence = 0

                for number in existing_numbers:
                    prefix, separator, suffix = number.partition("/")
                    if separator and suffix == year_suffix and prefix.isdigit():
                        highest_sequence = max(
                            highest_sequence, int(prefix)
                        )

                self.patient_number = (
                    f"{highest_sequence + 1:03d}/{year_suffix}"
                )

                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.patient_number} - {self.first_name} {self.last_name}"

class Allergy(models.Model):
    patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE)

    allergen = models.CharField(max_length=255)  # e.g. Penicillin
    reaction = models.CharField(max_length=255)  # e.g. Rash, Anaphylaxis

    recorded_at = models.DateTimeField(auto_now_add=True)

class PatientFacilityRegistration(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_INACTIVE = "inactive"

    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_INACTIVE, "Inactive"),
    ]

    patient = models.ForeignKey(
        Patient,
        on_delete=models.PROTECT,
        related_name="facility_registrations",
    )

    facility = models.ForeignKey(
        Facility,
        on_delete=models.PROTECT,
        related_name="patient_registrations",
    )

    registered_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="patient_facility_registrations",
    )

    registration_reference = models.CharField(
        max_length=64,
        blank=True,
    )

    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
    )

    registered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-registered_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "facility"],
                name="uniq_patient_facility_reg",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "status"],
                name="pfr_facility_status_idx",
            ),
            models.Index(
                fields=["patient", "status"],
                name="pfr_patient_status_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.patient.patient_number} - "
            f"{self.facility.facility_code} ({self.status})"
        )
