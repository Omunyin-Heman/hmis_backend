from django.db import models
from django.conf import settings

User = settings.AUTH_USER_MODEL

# ---------------------------
# DRUG MASTER DATA
# ---------------------------
class Drug(models.Model):

    name = models.CharField(
        max_length=255,
        unique=True,
    )

    generic_name = models.CharField(
        max_length=255,
    )

    strength = models.CharField(
        max_length=100,
    )

    form = models.CharField(
        max_length=100,
    )

    manufacturer = models.CharField(
        max_length=255,
        blank=True,
    )

    atc_code = models.CharField(
        max_length=50,
        blank=True,
    )

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    is_formulary = models.BooleanField(
        default=True,
    )

    requires_approval = models.BooleanField(
        default=False,
    )

    is_active = models.BooleanField(
        default=True,
    )

    def __str__(self):
        return f"{self.name} {self.strength}"

# ---------------------------
# INVENTORY
# ---------------------------

class Inventory(models.Model):

    drug = models.OneToOneField(
        Drug,
        on_delete=models.CASCADE,
    )

    quantity = models.IntegerField(
        default=0,
    )

    reorder_level = models.IntegerField(
        default=10,
    )

    batch_number = models.CharField(
        max_length=100,
        blank=True,
    )

    expiry_date = models.DateField(
        null=True,
        blank=True,
    )

    location = models.CharField(
        max_length=100,
        default="Main Pharmacy",
    )

    last_updated = models.DateTimeField(
        auto_now=True,
    )

    @property
    def available(self):
        return self.quantity > 0
        
# ---------------------------
# DISPENSING
# ---------------------------
class Dispensing(models.Model):
    """
    Pharmacy dispensing transaction linked to Supply Chain stock.

    Legacy treatment_id and drug fields are retained for compatibility.
    New Supply Chain fields provide the authoritative stock and pricing
    audit trail for pharmacy dispensing.
    """

    treatment_id = models.IntegerField(
        null=True,
        blank=True,
    )

    prescription = models.ForeignKey(
        "clinical.Prescription",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="dispensing_records",
    )

    drug = models.ForeignKey(
        Drug,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    inventory_item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="pharmacy_dispensings",
    )

    stock_issue = models.ForeignKey(
        "supply_chain.StockIssue",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="pharmacy_dispensings",
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="pharmacy_dispensings",
    )

    quantity_dispensed = models.IntegerField()

    selling_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )

    dispensed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
    )

    dispensed_at = models.DateTimeField(
        auto_now_add=True,
    )


# ---------------------------
# DRUG INTERACTIONS
# ---------------------------
class DrugInteraction(models.Model):
    drug_a = models.ForeignKey("Drug", on_delete=models.CASCADE, related_name="interactions_a")
    drug_b = models.ForeignKey("Drug", on_delete=models.CASCADE, related_name="interactions_b")

    severity = models.CharField(
        max_length=20,
        choices=[
            ("low", "Low"),
            ("moderate", "Moderate"),
            ("high", "High"),
        ],
    )

    description = models.TextField()

    def __str__(self):
        return f"{self.drug_a} ↔ {self.drug_b} ({self.severity})"

# ---------------------------
# PRESCRIPTION PHARMACIST REVIEW
# ---------------------------
class ImmutablePrescriptionReviewQuerySet(models.QuerySet):
    """Prevent bulk modification or deletion of pharmacist review history."""

    def update(self, **kwargs):
        raise TypeError("Prescription review history cannot be modified.")

    def delete(self):
        raise TypeError("Prescription review history cannot be deleted.")


class ImmutablePrescriptionReviewManager(
    models.Manager.from_queryset(ImmutablePrescriptionReviewQuerySet)
):
    pass


class PrescriptionReview(models.Model):
    """
    Immutable pharmacist review decision for a structured prescription.
    A new record is created for each review; previous decisions are retained.
    """

    class Decision(models.TextChoices):
        APPROVED = "APPROVED", "Approved for dispensing"
        QUERY = "QUERY", "Clarification required"
        REJECTED = "REJECTED", "Rejected"

    prescription = models.ForeignKey(
        "clinical.Prescription",
        on_delete=models.PROTECT,
        related_name="pharmacy_reviews",
    )

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="pharmacy_prescription_reviews",
    )

    pharmacist = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="pharmacy_prescription_reviews",
    )

    decision = models.CharField(
        max_length=12,
        choices=Decision.choices,
    )

    notes = models.TextField(blank=True)
    approved_inventory_item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_pharmacy_prescription_reviews",
    )

    approved_item_name = models.CharField(max_length=255, blank=True)
    approved_item_unit = models.CharField(max_length=50, blank=True)

    is_substitution = models.BooleanField(default=False)
    substitution_reason = models.TextField(blank=True)


    prescription_snapshot = models.JSONField()

    reviewed_at = models.DateTimeField(auto_now_add=True)

    objects = ImmutablePrescriptionReviewManager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError("Existing prescription review decisions cannot be modified.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Prescription review history cannot be deleted.")

    class Meta:
        ordering = ["-reviewed_at", "-id"]
        indexes = [
            models.Index(
                fields=["prescription", "-reviewed_at", "-id"],
                name="pharm_rx_review_latest",
            ),
            models.Index(
                fields=["facility", "decision", "-reviewed_at"],
                name="pharm_review_fac_dec",
            ),
        ]

    def __str__(self):
        return (
            f"Prescription {self.prescription_id}: "
            f"{self.decision} by {self.pharmacist_id}"
        )

# ---------------------------
# CLINICAL DRUG / SUPPLY CHAIN MAPPING
# ---------------------------

class DrugInventoryMapping(models.Model):
    """
    Facility-specific, pharmacist-approved link between a clinical
    medicine catalogue entry and an authoritative Supply Chain item.
    """

    facility = models.ForeignKey(
        "core.Facility",
        on_delete=models.PROTECT,
        related_name="pharmacy_drug_inventory_mappings",
    )

    drug = models.ForeignKey(
        Drug,
        on_delete=models.PROTECT,
        related_name="inventory_mappings",
    )

    inventory_item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        related_name="clinical_drug_mappings",
    )

    is_active = models.BooleanField(default=False)

    approved_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_drug_inventory_mappings",
    )

    approved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.inventory_item_id:
            if self.inventory_item.category != "drug":
                raise ValidationError({
                    "inventory_item": "Only Supply Chain DRUG items can be mapped."
                })

            if self.inventory_item.facility_id != self.facility_id:
                raise ValidationError({
                    "inventory_item": "The inventory item must belong to the selected facility."
                })

        if self.is_active and not (self.approved_by_id and self.approved_at):
            raise ValidationError(
                "An active mapping requires pharmacist approval and approval time."
            )

        if self.approved_by_id:
            if self.approved_by.role != "pharmacy":
                raise ValidationError({
                    "approved_by": "Only a pharmacy-role user can approve a drug mapping."
                })

            if self.approved_by.facility_id != self.facility_id:
                raise ValidationError({
                    "approved_by": "The approving pharmacist must belong to the mapping facility."
                })

        if bool(self.approved_by_id) != bool(self.approved_at):
            raise ValidationError(
                "Pharmacist and approval time must be supplied together."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "drug", "inventory_item"],
                name="uniq_fac_drug_inventory_mapping",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "drug", "is_active"],
                name="pharm_drug_map_lookup_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.facility_id}: {self.drug} -> "
            f"{self.inventory_item}"
        )
