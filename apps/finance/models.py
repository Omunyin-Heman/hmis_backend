from django.db import models
from django.conf import settings
from django.apps import apps as django_apps
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantModel
from apps.patients.models import Patient
from apps.clinical.models import Encounter
from apps.supply_chain.models import InventoryItem
from apps.pharmacy.models import Dispensing


# =========================
# ðŸ’° BILL (MASTER RECORD)
# =========================
class Bill(TenantModel):

    class Status(models.TextChoices):
        DRAFT = "draft"
        FINALIZED = "finalized"
        PAID = "paid"
        CANCELLED = "cancelled"

    patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE)
    encounter = models.ForeignKey("clinical.Encounter", on_delete=models.CASCADE, null=True, blank=True)

    bill_no = models.CharField(max_length=50, unique=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)

    created_at = models.DateTimeField(auto_now_add=True)
    due_date = models.DateField(null=True, blank=True)

    @property
    def total_amount(self):
        return sum(item.total_price for item in self.items.all())

class BillItem(models.Model):

    class Source(models.TextChoices):
        CONSULTATION = "consultation"
        LAB = "lab"
        PHARMACY = "pharmacy"
        SUPPLY = "supply"
        OTHER = "other"

    bill = models.ForeignKey(Bill, related_name="items", on_delete=models.CASCADE)

    description = models.CharField(max_length=255)
    source = models.CharField(max_length=20, choices=Source.choices)

    department = models.CharField(
        max_length=20,
        choices=[
            ("pharmacy", "Pharmacy"),
            ("lab", "Lab"),
            ("consultation", "Consultation"),
        ],
        default="consultation"
    )

    quantity = models.IntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    @property
    def total_price(self):
        return self.quantity * self.unit_price


    class Source(models.TextChoices):
        CONSULTATION = "consultation", _("Consultation")
        LAB = "lab", _("Laboratory")
        PHARMACY = "pharmacy", _("Pharmacy")
        SUPPLY = "supply", _("Supply Chain")
        OTHER = "other", _("Other")

    bill = models.ForeignKey(Bill, related_name="items", on_delete=models.CASCADE)

    description = models.CharField(max_length=255)
    source = models.CharField(max_length=20, choices=Source.choices)

    # Links to systems (optional but powerful)
    item = models.ForeignKey(InventoryItem, null=True, blank=True, on_delete=models.SET_NULL)
    dispensing = models.ForeignKey(Dispensing, null=True, blank=True, on_delete=models.SET_NULL)

    quantity = models.IntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    @property
    def total_price(self):
        return self.quantity * self.unit_price

DEPARTMENT_CHOICES = [
    ("pharmacy", "Pharmacy"),
    ("lab", "Lab"),
    ("consultation", "Consultation"),
]

department = models.CharField(max_length=20, choices=DEPARTMENT_CHOICES)

class Payment(models.Model):

    class Method(models.TextChoices):
        CASH = "cash"
        CARD = "card"
        INSURANCE = "insurance"
        MOBILE = "mobile"

    bill = models.ForeignKey(Bill, related_name="payments", on_delete=models.CASCADE)

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)

    reference = models.CharField(max_length=100, blank=True, null=True)
    paid_at = models.DateTimeField(auto_now_add=True)

    class Method(models.TextChoices):
        CASH = "cash", _("Cash")
        CARD = "card", _("Card")
        INSURANCE = "insurance", _("Insurance")
        MOBILE = "mobile", _("Mobile Money")

    bill = models.ForeignKey(Bill, related_name="payments", on_delete=models.CASCADE)

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)

    reference = models.CharField(max_length=100, blank=True, null=True)
    paid_at = models.DateTimeField(default=timezone.now)

class Invoice(models.Model):

    bill = models.OneToOneField(Bill, on_delete=models.CASCADE)

    invoice_no = models.CharField(max_length=50, unique=True)
    issued_at = models.DateTimeField(auto_now_add=True)

    is_printed = models.BooleanField(default=False)

# UNIVERSAL FACILITY PRICING ENGINE
# Central service catalogue, facility tariffs and immutable tariff audit.

class BillableService(models.Model):
    class CatalogueSource(models.TextChoices):
        CENTRAL = "CENTRAL", "Central service"
        DEPARTMENTAL = "DEPARTMENTAL", "Departmental catalogue"

    class ServiceType(models.TextChoices):
        MEDICINE = "MEDICINE", "Medicine"
        LAB_TEST = "LAB_TEST", "Laboratory test"
        RADIOLOGY = "RADIOLOGY", "Radiology study"
        CONSULTATION = "CONSULTATION", "Consultation"
        ASSESSMENT = "ASSESSMENT", "Assessment"
        PROCEDURE = "PROCEDURE", "Procedure"
        THERAPY = "THERAPY", "Therapy"
        NURSING = "NURSING", "Nursing service"
        OTHER = "OTHER", "Other service"

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="billable_services",
    )
    department = models.CharField(max_length=50)
    service_code = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    service_type = models.CharField(max_length=40, choices=ServiceType.choices)
    catalogue_source = models.CharField(
        max_length=20,
        choices=CatalogueSource.choices,
        default=CatalogueSource.CENTRAL,
    )
    source_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="finance_billable_services",
    )
    source_object_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_object = GenericForeignKey("source_content_type", "source_object_id")
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_billable_services",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_billable_services",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["department", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "service_code"],
                name="uniq_billable_service_facility_code",
            ),
            models.UniqueConstraint(
                fields=["facility", "source_content_type", "source_object_id"],
                condition=Q(catalogue_source="DEPARTMENTAL"),
                name="uniq_billable_service_department_source",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        catalogue_source="CENTRAL",
                        source_content_type__isnull=True,
                        source_object_id__isnull=True,
                    )
                    | Q(
                        catalogue_source="DEPARTMENTAL",
                        source_content_type__isnull=False,
                        source_object_id__isnull=False,
                    )
                ),
                name="billable_service_catalogue_source_consistent",
            ),
            models.CheckConstraint(
                condition=~Q(service_code=""),
                name="billable_service_code_not_empty",
            ),
        ]

    def clean(self):
        super().clean()

        if self.catalogue_source == self.CatalogueSource.CENTRAL:
            if self.source_content_type_id or self.source_object_id:
                raise ValidationError(
                    "Central services cannot reference a departmental catalogue."
                )
            return

        if self.catalogue_source != self.CatalogueSource.DEPARTMENTAL:
            raise ValidationError({"catalogue_source": "Unsupported catalogue source."})

        if not self.source_content_type_id or not self.source_object_id:
            raise ValidationError(
                "Departmental services require a catalogue content type and object ID."
            )

        allowed_sources = {
            ("pharmacy", "drug"): (self.ServiceType.MEDICINE, "pharmacy"),
            ("laboratory", "labtest"): (self.ServiceType.LAB_TEST, "laboratory"),
            ("radiology", "radiologystudytype"): (self.ServiceType.RADIOLOGY, "radiology"),
            ("clinical", "facilityhealthcareservice"): (None, None),
        }

        content_type = self.source_content_type
        source_key = (content_type.app_label, content_type.model)
        expected = allowed_sources.get(source_key)

        if expected is None:
            raise ValidationError(
                {"source_content_type": "This departmental catalogue is not approved."}
            )

        expected_service_type, expected_department = expected
        errors = {}

        # Clinical facility services deliberately do not prescribe Finance
        # classification. Finance department and service type remain explicit.
        if expected_service_type is not None:
            if self.service_type != expected_service_type:
                errors["service_type"] = (
                    f"This catalogue requires service type {expected_service_type}."
                )

        if expected_department is not None:
            if self.department != expected_department:
                errors["department"] = (
                    f"This catalogue requires department {expected_department}."
                )

        if errors:
            raise ValidationError(errors)

        source_model = content_type.model_class()
        source_record = (
            source_model._base_manager.filter(pk=self.source_object_id).first()
            if source_model is not None
            else None
        )

        if source_record is None:
            raise ValidationError(
                {"source_object_id": "The selected catalogue record does not exist."}
            )

        if source_key == ("clinical", "facilityhealthcareservice"):
            if source_record.facility_id != self.facility_id:
                raise ValidationError({
                    "source_object_id": (
                        "Clinical service configuration belongs to another facility."
                    )
                })

            if not source_record.is_available:
                raise ValidationError({
                    "source_object_id": (
                        "Unavailable clinical services cannot be linked to Finance."
                    )
                })

            clinical_service = source_record.service

            if not clinical_service.is_active:
                raise ValidationError({
                    "source_object_id": (
                        "Inactive clinical services cannot be linked to Finance."
                    )
                })

            if not clinical_service.category.is_active:
                raise ValidationError({
                    "source_object_id": (
                        "Services in inactive categories cannot be linked to Finance."
                    )
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.service_code} - {self.name}"


class ServiceTariff(models.Model):
    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="service_tariffs",
    )
    service = models.ForeignKey(
        BillableService,
        on_delete=models.PROTECT,
        related_name="tariffs",
    )
    payer_category = models.CharField(
        max_length=32,
        choices=Encounter.PayerCategory.choices,
        null=True,
        blank=True,
    )
    provider = models.ForeignKey(
        "insurance.InsuranceProvider",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="service_tariffs",
    )
    plan = models.ForeignKey(
        "insurance.InsurancePlan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="service_tariffs",
    )
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="KES", editable=False)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_service_tariffs",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_service_tariffs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-effective_from", "-pk"]
        constraints = [
            ExclusionConstraint(
                name="exclude_overlapping_category_service_tariffs",
                expressions=[
                    (models.F("facility"), RangeOperators.EQUAL),
                    (models.F("service"), RangeOperators.EQUAL),
                    (models.F("payer_category"), RangeOperators.EQUAL),
                    (
                        models.Func(
                            models.F("effective_from"),
                            models.F("effective_to"),
                            models.Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(is_active=True, payer_category__isnull=False),
            ),
            ExclusionConstraint(
                name="exclude_overlapping_provider_service_tariffs",
                expressions=[
                    (models.F("facility"), RangeOperators.EQUAL),
                    (models.F("service"), RangeOperators.EQUAL),
                    (models.F("provider"), RangeOperators.EQUAL),
                    (
                        models.Func(
                            models.F("effective_from"),
                            models.F("effective_to"),
                            models.Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(
                    is_active=True,
                    payer_category__isnull=True,
                    provider__isnull=False,
                    plan__isnull=True,
                ),
            ),
            ExclusionConstraint(
                name="exclude_overlapping_plan_service_tariffs",
                expressions=[
                    (models.F("facility"), RangeOperators.EQUAL),
                    (models.F("service"), RangeOperators.EQUAL),
                    (models.F("provider"), RangeOperators.EQUAL),
                    (models.F("plan"), RangeOperators.EQUAL),
                    (
                        models.Func(
                            models.F("effective_from"),
                            models.F("effective_to"),
                            models.Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(
                    is_active=True,
                    payer_category__isnull=True,
                    provider__isnull=False,
                    plan__isnull=False,
                ),
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        payer_category__isnull=False,
                        provider__isnull=True,
                        plan__isnull=True,
                    )
                    | Q(
                        payer_category__isnull=True,
                        provider__isnull=False,
                    )
                ),
                name="service_tariff_exactly_one_payer_scope",
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=models.F("effective_from")),
                name="service_tariff_valid_effective_dates",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="service_tariff_nonnegative_price",
            ),
        ]

    def clean(self):
        super().clean()

        errors = {}

        if not self.facility_id:
            errors["facility"] = "A facility is required for every tariff."

        valid_categories = {
            value for value, label in Encounter.PayerCategory.choices
        }
        if self.payer_category is not None and self.payer_category not in valid_categories:
            errors["payer_category"] = "Select a valid encounter payer category."

        if self.service_id and self.facility_id:
            if self.service.facility_id != self.facility_id:
                errors["service"] = (
                    "Service and tariff must belong to the same facility."
                )

        if self.provider_id and self.facility_id:
            if self.provider.facility_id not in (None, self.facility_id):
                errors["provider"] = "Provider belongs to a different facility."

        if self.plan_id:
            if not self.provider_id:
                errors["provider"] = "A provider is required when selecting a plan."
            else:
                if self.plan.provider_id != self.provider_id:
                    errors["plan"] = (
                        "Selected plan must belong to the selected provider."
                    )

                if self.plan.facility_id != self.provider.facility_id:
                    errors["plan"] = (
                        "Plan and provider must have the same facility scope."
                    )

            if self.facility_id and self.plan.facility_id not in (
                None, self.facility_id
            ):
                errors["plan"] = "Plan belongs to a different facility."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # PostgreSQL enforces database constraints at write time.
        # Skip Django's incompatible pre-save exclusion-constraint query.
        self.full_clean(validate_constraints=False)
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.service} - {self.price} {self.currency}"


class TariffChangeAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "CREATED", "Created"
        SUPERSEDED = "SUPERSEDED", "Superseded"
        DEACTIVATED = "DEACTIVATED", "Deactivated"

    tariff = models.ForeignKey(
        ServiceTariff,
        on_delete=models.PROTECT,
        related_name="change_audit",
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    old_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    new_price = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    old_effective_to = models.DateField(null=True, blank=True)
    new_effective_to = models.DateField(null=True, blank=True)
    reason = models.TextField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tariff_change_audits",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Tariff audit records are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Tariff audit records cannot be deleted.")
