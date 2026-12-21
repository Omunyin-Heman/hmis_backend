from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators

User = settings.AUTH_USER_MODEL


# ==========================================================
# LAB TEST PAYER TARIFFS
# ==========================================================

class LabTestTariff(models.Model):
    """
    Facility-specific payer price for a laboratory test.
    This is separate from LabTest.price and does not alter historical bills.
    """

    class PayerCategory(models.TextChoices):
        SHA_STANDARD = "sha_standard", "SHA Standard"
        SHA_COMPREHENSIVE = "sha_comprehensive", "SHA Comprehensive"
        INDEPENDENT_INSURANCE = "independent_insurance", "Independent Insurance"
        CORPORATE = "corporate", "Corporate"
        PRIVATE_CASH = "private_cash", "Private / Cash"

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="lab_test_tariffs",
    )
    test = models.ForeignKey(
        "laboratory.LabTest",
        on_delete=models.PROTECT,
        related_name="payer_tariffs",
    )
    provider = models.ForeignKey(
        "insurance.InsuranceProvider",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_test_tariffs",
        help_text="Insurer for a dynamically configured provider/plan tariff.",
    )
    plan = models.ForeignKey(
        "insurance.InsurancePlan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_test_tariffs",
        help_text="Required with provider for a dynamic insurer tariff.",
    )
    payer_category = models.CharField(
        max_length=32,
        choices=PayerCategory.choices,
        null=True,
        blank=True,
    )
    payer_name = models.CharField(
        max_length=160,
        blank=True,
        default="",
        help_text="Insurer or corporate client name where applicable.",
    )
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Tariff amount in Kenyan shillings (KES).",
    )
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_lab_test_tariffs",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_lab_test_tariffs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["test__name", "payer_category", "payer_name", "-effective_from"]
        constraints = [
            ExclusionConstraint(
                name="exclude_overlapping_active_lab_tariff_periods",
                expressions=[
                    (models.F("facility"), RangeOperators.EQUAL),
                    (models.F("test"), RangeOperators.EQUAL),
                    (models.F("payer_category"), RangeOperators.EQUAL),
                    (models.F("payer_name"), RangeOperators.EQUAL),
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
                condition=models.Q(is_active=True),
            ),
            ExclusionConstraint(
                name="exclude_overlapping_active_lab_plan_tariffs",
                expressions=[
                    (models.F("facility"), RangeOperators.EQUAL),
                    (models.F("test"), RangeOperators.EQUAL),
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
                condition=models.Q(
                    is_active=True,
                    provider__isnull=False,
                    plan__isnull=False,
                ),
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        provider__isnull=True,
                        plan__isnull=True,
                    )
                    & models.Q(payer_category__isnull=False)
                )
                | (
                    models.Q(
                        provider__isnull=False,
                        plan__isnull=False,
                    )
                    & models.Q(payer_category__isnull=True)
                ),
                name="lab_tariff_exactly_one_payer_mode",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(effective_to__isnull=True)
                    | models.Q(effective_to__gte=models.F("effective_from"))
                ),
                name="lab_tariff_valid_effective_dates",
            ),
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name="lab_tariff_nonnegative_price",
            ),
        ]

    def __str__(self):
        payer = self.payer_name or self.get_payer_category_display()
        return f"{self.test.name} - {payer} - KES {self.price}"


# ==========================================================
# LAB TEST CATALOG
# ==========================================================

class LabTest(models.Model):
    name = models.CharField(max_length=255)

    code = models.CharField(max_length=50)

    category = models.CharField(max_length=100)

    specimen_type = models.CharField(max_length=100)

    # General / legacy reference range.
    # Parameter-specific ranges are stored in LabReferenceRange.
    normal_range = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    unit = models.CharField(
        max_length=50,
        blank=True,
        default="",
    )

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive tests are hidden from the active catalogue but retained for history.",
    )

    def __str__(self):
        return self.name


# ==========================================================
# LAB TEST PARAMETER
# ==========================================================

class LabTestParameter(models.Model):
    """
    Individual measurable component of a laboratory investigation.

    Example:

    CBC
      - Hemoglobin
      - WBC
      - RBC
      - Hematocrit
      - MCV
      - MCH
      - MCHC
      - Platelets
      - Neutrophils
      - Lymphocytes
      - Monocytes
      - Eosinophils
      - Basophils
    """

    RESULT_TYPE_CHOICES = [
        ("text", "Text"),
        ("numeric", "Numeric"),
        ("qualitative", "Qualitative"),
        ("choice", "Choice"),
    ]

    test = models.ForeignKey(
        LabTest,
        related_name="parameters",
        on_delete=models.CASCADE,
    )

    name = models.CharField(
        max_length=255,
    )

    code = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    unit = models.CharField(
        max_length=50,
        blank=True,
        default="",
    )

    display_order = models.PositiveIntegerField(
        default=0,
    )

    active = models.BooleanField(
        default=True,
    )
    required_for_verification = models.BooleanField(
        default=False,
        help_text="This parameter must have a result before the test can be verified.",
    )

    result_type = models.CharField(
        max_length=20,
        choices=RESULT_TYPE_CHOICES,
        default="text",
    )

    allowed_values = models.JSONField(
        default=list,
        blank=True,
        help_text="Allowed values for qualitative or choice parameters.",
    )

    class Meta:
        ordering = [
            "test",
            "display_order",
            "id",
        ]

    def __str__(self):
        return f"{self.test.name} - {self.name}"


# ==========================================================
# LAB REFERENCE RANGE
# ==========================================================

class LabReferenceRange(models.Model):
    """
    Reference interval for an individual laboratory parameter.

    Matching is based on:
        - Parameter
        - Sex
        - Minimum age
        - Maximum age

    Age is stored in years.

    Sex = A means the range applies to all sexes.
    """

    SEX_CHOICES = [
        ("M", "Male"),
        ("F", "Female"),
        ("O", "Other"),
        ("A", "All"),
    ]

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="lab_reference_ranges",
        null=True,
        blank=True,
        help_text=(
            "Owning facility. Legacy unassigned ranges remain unavailable "
            "for clinical interpretation until reviewed and assigned."
        ),
    )

    parameter = models.ForeignKey(
        LabTestParameter,
        related_name="reference_ranges",
        on_delete=models.CASCADE,
    )

    analyzer_parameter_mapping = models.ForeignKey(
        "laboratory.LabAnalyzerParameterMapping",
        on_delete=models.PROTECT,
        related_name="reference_ranges",
        null=True,
        blank=True,
    )

    sex = models.CharField(
        max_length=1,
        choices=SEX_CHOICES,
        default="A",
    )

    min_age_years = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    max_age_years = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
    )

    min_value = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    max_value = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    critical_low = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    critical_high = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    display_range = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    unit = models.CharField(
        max_length=50,
        blank=True,
        default="",
    )

    notes = models.TextField(
        blank=True,
        default="",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="Inactive ranges are retained for audit and are not used clinically.",
    )

    is_approved = models.BooleanField(
        default=False,
        help_text=(
            "Only laboratory-approved reference ranges "
            "may be used for patient result interpretation."
        ),
    )


    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_lab_reference_ranges",
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        ordering = [
            "parameter",
            "sex",
            "min_age_years",
            "max_age_years",
        ]

    def __str__(self):
        return (
            f"{self.parameter.name} - "
            f"{self.get_sex_display()} - "
            f"{self.display_range or 'No range'}"
        )


# ==========================================================
# LAB ORDER
# ==========================================================

class LabOrder(models.Model):
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.CASCADE,
    )

    encounter = models.ForeignKey(
        "clinical.Encounter",
        on_delete=models.CASCADE,
    )

    ordered_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=50,
        choices=[
            ("pending", "Pending"),
            ("collected", "Sample Collected"),
            ("processing", "Processing"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        default="pending",
    )

    priority = models.CharField(
        max_length=20,
        default="routine",
    )

    clinical_indication = models.TextField(
        blank=True,
        default="",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return f"Lab Order #{self.id}"


# ==========================================================
# LAB ORDER ITEM
# ==========================================================

class LabOrderBilling(models.Model):
    """Auditable link between a laboratory order and its Finance bill."""

    order = models.OneToOneField(
        "laboratory.LabOrder",
        on_delete=models.PROTECT,
        related_name="billing_record",
    )
    bill = models.OneToOneField(
        "finance.Bill",
        on_delete=models.PROTECT,
        related_name="lab_order_billing",
    )
    payer_category = models.CharField(
        max_length=32,
        choices=LabTestTariff.PayerCategory.choices,
        null=True,
        blank=True,
    )
    payer_name = models.CharField(max_length=160, blank=True, default="")
    provider = models.ForeignKey(
        "insurance.InsuranceProvider",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_order_billing_records",
    )
    plan = models.ForeignKey(
        "insurance.InsurancePlan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_order_billing_records",
    )
    billed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="laboratory_orders_billed",
    )
    billed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        provider__isnull=True,
                        plan__isnull=True,
                    )
                    & models.Q(payer_category__isnull=False)
                )
                | (
                    models.Q(
                        provider__isnull=False,
                        plan__isnull=False,
                    )
                    & models.Q(payer_category__isnull=True)
                ),
                name="lab_billing_exactly_one_payer_mode",
            ),
        ]


class LabOrderItem(models.Model):
    order = models.ForeignKey(
        LabOrder,
        related_name="items",
        on_delete=models.CASCADE,
    )

    test = models.ForeignKey(
        LabTest,
        on_delete=models.CASCADE,
    )

    analyzer_test_mapping = models.ForeignKey(
        "laboratory.LabAnalyzerTestMapping",
        on_delete=models.PROTECT,
        related_name="order_items",
        null=True,
        blank=True,
    )

    quantity = models.PositiveIntegerField(
        default=1,
    )

    def __str__(self):
        return (
            f"{self.order} - "
            f"{self.test.name} x {self.quantity}"
        )


# ==========================================================
# SAMPLE
# ==========================================================

class Sample(models.Model):
    order = models.OneToOneField(
        LabOrder,
        on_delete=models.CASCADE,
    )

    collected_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    collected_at = models.DateTimeField()

    specimen_id = models.CharField(
        max_length=100,
        unique=True,
    )

    def __str__(self):
        return self.specimen_id


# ==========================================================
# LAB RESULT
# ==========================================================

class LabResult(models.Model):
    order = models.OneToOneField(
        "laboratory.LabOrder",
        on_delete=models.CASCADE,
        related_name="laboratory_lab_result",
        null=True,
        blank=True,
    )

    result_data = models.JSONField(
        default=dict,
        blank=True,
    )

    interpretation_snapshot = models.JSONField(
        default=dict,
        blank=True,
    )

    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="laboratory_lab_results_verified",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    def __str__(self):
        return f"Result #{self.id}"

# ==========================================================
# LABORATORY REAGENT STOCK REQUESTS
# ==========================================================

class LabReagentRequest(models.Model):
    """Facility-scoped request for reagent stock; does not move stock itself."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        FULFILLED = "fulfilled", "Fulfilled"

    request_no = models.CharField(max_length=40, unique=True)

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="lab_reagent_requests",
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        related_name="lab_reagent_requests",
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    destination_location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="lab_reagent_requests",
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lab_reagent_requests_created",
    )

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    notes = models.CharField(max_length=255, blank=True, default="")

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_reagent_requests_reviewed",
    )

    reviewed_at = models.DateTimeField(null=True, blank=True)

    decision_note = models.CharField(max_length=255, blank=True, default="")

    fulfilled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_reagent_requests_fulfilled",
    )

    fulfilled_at = models.DateTimeField(null=True, blank=True)

    transfer = models.OneToOneField(
        "supply_chain.StockTransfer",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lab_reagent_request",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["facility", "status", "created_at"],
                name="lab_req_fac_status_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name="lab_reagent_request_quantity_positive",
            ),
        ]

    def __str__(self):
        return f"{self.request_no} - {self.item.name} ({self.status})"

# ==========================================================


class LabReagentConsumption(models.Model):
    """
    Records actual reagent consumption in the Laboratory.

    Stock deduction and batch traceability remain authoritative in
    Supply Chain through the linked StockIssue and its batch allocations.
    """

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="lab_reagent_consumptions",
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        related_name="lab_reagent_consumptions",
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="lab_reagent_consumptions",
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    idempotency_key = models.UUIDField(
        help_text="Client-generated UUID preventing duplicate consumption.",
    )

    stock_issue = models.OneToOneField(
        "supply_chain.StockIssue",
        on_delete=models.PROTECT,
        related_name="lab_reagent_consumption",
    )

    consumed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lab_reagent_consumptions",
    )

    consumed_at = models.DateTimeField(auto_now_add=True)

    notes = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-consumed_at", "-id"]
        indexes = [
            models.Index(
                fields=["facility", "consumed_at"],
                name="lab_cons_fac_date_idx",
            ),
            models.Index(
                fields=["facility", "item", "location"],
                name="lab_cons_item_loc_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "idempotency_key"],
                name="lab_cons_fac_idem_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1),
                name="lab_consume_qty_positive",
            ),
        ]

    def __str__(self):
        return (
            f"Lab consumption: {self.item_id} "
            f"x {self.quantity} at {self.consumed_at}"
        )


# FACILITY-SCOPED LABORATORY ANALYZER CONFIGURATION
# Configuration only: no implied hardware connectivity.
# ==========================================================

class LabConfigurationApproval(models.Model):
    """Independent verification and approval workflow for lab configuration."""

    class ConfigurationStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING_VERIFICATION = "pending_verification", "Awaiting verification"
        VERIFIED = "verified", "Verified"
        APPROVED = "approved", "Approved for clinical use"

    configuration_status = models.CharField(
        max_length=24,
        choices=ConfigurationStatus.choices,
        default=ConfigurationStatus.DRAFT,
        db_index=True,
    )

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    verified_at = models.DateTimeField(null=True, blank=True)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class LabAnalyzer(LabConfigurationApproval):

    class InterfaceType(models.TextChoices):
        MANUAL = "manual", "Manual"
        ASTM = "astm", "ASTM"
        HL7 = "hl7", "HL7"
        SERIAL = "serial", "Serial"
        TCP_IP = "tcp_ip", "TCP/IP"
        VENDOR_API = "vendor_api", "Vendor API"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        MAINTENANCE = "maintenance", "Maintenance"
        OFFLINE = "offline", "Offline"

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="laboratory_analyzers",
    )

    name = models.CharField(max_length=120)
    manufacturer = models.CharField(max_length=120, blank=True, default="")
    model = models.CharField(max_length=120, blank=True, default="")
    serial_number = models.CharField(max_length=120, blank=True, default="")
    department = models.CharField(max_length=100, blank=True, default="")

    interface_type = models.CharField(
        max_length=20,
        choices=InterfaceType.choices,
        default=InterfaceType.MANUAL,
    )

    host = models.CharField(max_length=255, blank=True, default="")
    port = models.PositiveIntegerField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INACTIVE,
        db_index=True,
    )

    active = models.BooleanField(default=True, db_index=True)
    notes = models.TextField(blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="laboratory_analyzers_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="laboratory_analyzers_updated",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        indexes = [
            models.Index(
                fields=["facility", "active", "status"],
                name="lab_analyzer_fac_active_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "serial_number"],
                condition=~models.Q(serial_number=""),
                name="lab_analyzer_fac_serial_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.name} - {self.facility_id}"


class LabAnalyzerTestMapping(LabConfigurationApproval):
    """Maps a facility analyzer to a catalogue test."""

    analyzer = models.ForeignKey(
        LabAnalyzer,
        on_delete=models.CASCADE,
        related_name="test_mappings",
    )

    test = models.ForeignKey(
        "laboratory.LabTest",
        on_delete=models.PROTECT,
        related_name="analyzer_mappings",
    )

    analyzer_test_code = models.CharField(max_length=120)
    analyzer_test_name = models.CharField(max_length=160, blank=True, default="")
    active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["analyzer", "analyzer_test_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["analyzer", "test"],
                name="lab_analyzer_test_uniq",
            ),
            models.UniqueConstraint(
                fields=["analyzer", "analyzer_test_code"],
                name="lab_analyzer_code_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.analyzer.name}: {self.analyzer_test_code}"


class LabAnalyzerParameterMapping(LabConfigurationApproval):
    """Maps an analyzer output parameter to a catalogue parameter."""

    test_mapping = models.ForeignKey(
        LabAnalyzerTestMapping,
        on_delete=models.CASCADE,
        related_name="parameter_mappings",
    )

    parameter = models.ForeignKey(
        LabTestParameter,
        on_delete=models.PROTECT,
        related_name="analyzer_mappings",
    )

    analyzer_parameter_code = models.CharField(max_length=120)
    analyzer_parameter_name = models.CharField(max_length=160, blank=True, default="")
    analyzer_unit = models.CharField(max_length=40, blank=True, default="")
    active = models.BooleanField(default=True)
    required_for_verification = models.BooleanField(default=False, help_text="This analyzer parameter must have a result before its test can be verified.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["test_mapping", "analyzer_parameter_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["test_mapping", "parameter"],
                name="lab_analyzer_param_uniq",
            ),
            models.UniqueConstraint(
                fields=["test_mapping", "analyzer_parameter_code"],
                name="lab_analyzer_param_code_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.test_mapping}: {self.analyzer_parameter_code}"
