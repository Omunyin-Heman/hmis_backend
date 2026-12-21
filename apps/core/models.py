from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


# ✅ CUSTOM USER MANAGER (MUST COME FIRST)
class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email is required")

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True")

        return self.create_user(email, password, **extra_fields)


# ✅ USER MODEL
class User(AbstractUser):
    username = None  # ❌ REMOVE username

    email = models.EmailField(unique=True)

    two_factor_enabled = models.BooleanField(default=False)
    otp_secret = models.CharField(max_length=32, blank=True, null=True)

    ROLE_CHOICES = [
        ("admin", "Admin"),
        ("doctor", "Doctor"),
        ("nurse", "Nurse"),
        ("lab", "Lab"),
        ("pharmacy", "Pharmacy"),
        ("finance", "Finance"),
        ("claims", "Claims"),
        ("radiology", "Radiology"),
    ]

    role = models.CharField(max_length=50, choices=ROLE_CHOICES, default="doctor")

    facility = models.ForeignKey(
        "Facility",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()  # ✅ IMPORTANT

    def __str__(self):
        return self.email


# 🏥 FACILITY
class Facility(models.Model):
    name = models.CharField(max_length=255)
    facility_code = models.CharField(
        max_length=50,
        unique=True,
        null=False,
        blank=True,
    )
    type = models.CharField(max_length=50)
    location = models.CharField(max_length=255, blank=True)
    registration_number = models.CharField(
        max_length=100,
        blank=True,
    )
    address = models.CharField(
        max_length=255,
        blank=True,
    )
    county = models.CharField(
        max_length=100,
        blank=True,
    )
    sub_county = models.CharField(
        max_length=100,
        blank=True,
    )
    phone = models.CharField(
        max_length=50,
        blank=True,
    )
    email = models.EmailField(
        blank=True,
    )
    website = models.URLField(
        blank=True,
    )
    active = models.BooleanField(
        default=True,
    )

    def __str__(self):
        return self.name


# 🧱 BASE MODEL
class TenantModel(models.Model):
    facility = models.ForeignKey(
        Facility,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="%(class)s_records",
    )

    class Meta:
        abstract = True


# 🔒 AUDIT
class AuditLog(models.Model):
    facility = models.ForeignKey(
        Facility,
        on_delete=models.CASCADE,
        related_name="audit_logs",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=255)
    model = models.CharField(max_length=100, default="unknown")
    object_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(default=dict)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(
                fields=["facility", "-timestamp"],
                name="audit_facility_time_idx",
            ),
            models.Index(
                fields=["facility", "model"],
                name="audit_facility_model_idx",
            ),
            models.Index(
                fields=["facility", "user"],
                name="audit_facility_user_idx",
            ),
        ]

    def __str__(self):
        return f"{self.action} - {self.user}"


class UserSession(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    device_id = models.CharField(max_length=255)
    ip_address = models.GenericIPAddressField()
    user_agent = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)


class SecurityEvent(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    event_type = models.CharField(max_length=100)
    severity = models.CharField(max_length=20)
    ip_address = models.GenericIPAddressField()
    metadata = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
class FacilityLetterhead(models.Model):
    """Facility-specific branding for printed laboratory reports."""

    facility = models.OneToOneField(
        Facility,
        on_delete=models.CASCADE,
        related_name="letterhead",
    )
    logo = models.ImageField(
        upload_to="facility_letterheads/",
        blank=True,
    )
    report_heading = models.CharField(
        max_length=255,
        blank=True,
    )
    tagline = models.CharField(
        max_length=255,
        blank=True,
    )
    report_footer = models.TextField(
        blank=True,
    )
    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return f"Letterhead - {self.facility.name}"


class UserAccessGrant(models.Model):
    """
    Explicit facility-specific module/action permission for an individual user.

    Department and system role do not automatically create grants.
    """

    facility = models.ForeignKey(
        Facility,
        on_delete=models.CASCADE,
        related_name="user_access_grants",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    module = models.CharField(max_length=100)
    action = models.CharField(max_length=100)

    granted_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="issued_access_grants",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["module", "action"]
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "user", "module", "action"],
                name="uniq_fac_user_module_action",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "user"],
                name="uag_fac_user_idx",
            ),
            models.Index(
                fields=["facility", "module", "action"],
                name="uag_fac_mod_act_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.user} - {self.module}.{self.action} "
            f"({self.facility})"
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.user_id and self.facility_id:
            if self.user.facility_id != self.facility_id:
                raise ValidationError(
                    "The granted user must belong to this facility."
                )

        if self.granted_by_id and self.facility_id:
            if self.granted_by.facility_id != self.facility_id:
                raise ValidationError(
                    "The grant issuer must belong to this facility."
                )