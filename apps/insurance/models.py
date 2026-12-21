from django.db import models
from django.core.exceptions import ValidationError
from apps.core.models import TenantModel
from apps.patients.models import Patient
from apps.finance.models import Bill

class InsuranceProvider(TenantModel):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True)

    contact_phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    def __str__(self):
        return self.name


class InsurancePlan(TenantModel):
    """Configurable insurance product or scheme offered by a provider."""

    provider = models.ForeignKey(
        InsuranceProvider,
        on_delete=models.PROTECT,
        related_name="plans",
    )
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["provider__name", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "code"],
                name="uniq_insurance_plan_provider_code",
            ),
        ]

    def clean(self):
        super().clean()

        if self.provider_id and self.facility_id != self.provider.facility_id:
            raise ValidationError({
                "provider": (
                    "Provider and plan must belong to the same scope: "
                    "both global or both assigned to the same facility."
                )
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.provider.name} - {self.name}"


class InsurancePolicy(TenantModel):

    class Status(models.TextChoices):
        ACTIVE = "active"
        EXPIRED = "expired"
        SUSPENDED = "suspended"

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE)
    provider = models.ForeignKey(InsuranceProvider, on_delete=models.CASCADE)
    plan = models.ForeignKey(
        InsurancePlan,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="policies",
    )

    policy_number = models.CharField(max_length=100, unique=True)

    coverage_percent = models.DecimalField(max_digits=5, decimal_places=2, default=80.00)
    deductible = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    start_date = models.DateField()
    end_date = models.DateField()

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    def __str__(self):
        return f"{self.policy_number} - {self.patient}"


class Claim(TenantModel):

    class Status(models.TextChoices):
        DRAFT = "draft"
        SUBMITTED = "submitted"
        UNDER_REVIEW = "under_review"
        APPROVED = "approved"
        PARTIALLY_APPROVED = "partially_approved"
        REJECTED = "rejected"
        PAID = "paid"

    bill = models.OneToOneField("finance.Bill", on_delete=models.CASCADE)
    policy = models.ForeignKey("InsurancePolicy", on_delete=models.CASCADE)

    claim_no = models.CharField(max_length=100, unique=True)

    total_claimed = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_approved = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    status = models.CharField(max_length=30, choices=Status.choices, default=Status.DRAFT)

    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    approved_by_id = models.IntegerField(null=True, blank=True)
    rejection_reason = models.TextField(null=True, blank=True)
    approved_by_id = models.IntegerField(null=True, blank=True)
    rejection_reason = models.TextField(null=True, blank=True)
    reviewed_at = models.DateTimeField(auto_now=True)
    class Status(models.TextChoices):
        DRAFT = "draft"
        SUBMITTED = "submitted"
        UNDER_REVIEW = "under_review"
        APPROVED = "approved"
        PARTIALLY_APPROVED = "partially_approved"
        REJECTED = "rejected"
        PAID = "paid"

    bill = models.OneToOneField(Bill, on_delete=models.CASCADE)
    policy = models.ForeignKey(InsurancePolicy, on_delete=models.CASCADE)

    claim_no = models.CharField(max_length=100, unique=True)

    total_claimed = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_approved = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    status = models.CharField(max_length=30, choices=Status.choices, default="draft")

    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    submitted_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)  

    def __str__(self):
        return self.claim_no


class ClaimItem(models.Model):

    class Decision(models.TextChoices):
        APPROVED = "approved"
        REJECTED = "rejected"
        PARTIAL = "partial"

    claim = models.ForeignKey(Claim, related_name="items", on_delete=models.CASCADE)

    description = models.CharField(max_length=255)

    original_amount = models.DecimalField(max_digits=10, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    decision = models.CharField(max_length=20, choices=Decision.choices, default="approved")

    reason = models.TextField(blank=True, null=True)


