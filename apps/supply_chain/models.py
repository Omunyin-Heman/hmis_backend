from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from apps.core.models import TenantModel
from django.core.validators import MinValueValidator

User = settings.AUTH_USER_MODEL


# =========================
# 📦 INVENTORY MASTER
# =========================
class InventoryItem(TenantModel):
    class Category(models.TextChoices):
        DRUG = "drug", "Drug"
        REAGENT = "reagent", "Lab Reagent"
        CONSUMABLE = "consumable", "Consumable"
        EQUIPMENT = "equipment", "Equipment"

    name = models.CharField(max_length=255)
    category = models.CharField(max_length=50, choices=Category.choices)
    unit = models.CharField(max_length=50)
    manufacturer_code = models.CharField(max_length=100, blank=True, default="")
    pack_size = models.CharField(max_length=100, blank=True, default="")
    reorder_level = models.IntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

# =========================
# 🏢 SUPPLIER MASTER
# =========================
class Supplier(TenantModel):
    name = models.CharField(max_length=255)
    supplier_code = models.CharField(max_length=50)
    contact_person = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    tax_pin = models.CharField(max_length=100, blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "supplier_code"],
                name="unique_supplier_code_per_facility",
            ),
            models.UniqueConstraint(
                fields=["facility", "name"],
                name="unique_supplier_name_per_facility",
            ),
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name

# =========================
# 🏪 STORE / STOCK LOCATION
# =========================
class StoreLocation(TenantModel):
    class LocationType(models.TextChoices):
        MAIN_STORE = "main_store", _("Main Store")
        PHARMACY = "pharmacy", _("Pharmacy Store")
        LABORATORY = "laboratory", _("Laboratory Store")
        NUTRITION = "nutrition", _("Nutrition Store")
        THEATRE = "theatre", _("Theatre Store")
        WARD = "ward", _("Ward Store")
        OTHER = "other", _("Other")

    name = models.CharField(
        max_length=255,
    )

    code = models.CharField(
        max_length=50,
    )

    location_type = models.CharField(
        max_length=30,
        choices=LocationType.choices,
        default=LocationType.OTHER,
    )

    description = models.CharField(
        max_length=255,
        blank=True,
    )

    is_active = models.BooleanField(
        default=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "code"],
                name="unique_store_location_code_per_facility",
            ),
            models.UniqueConstraint(
                fields=["facility", "name"],
                name="unique_store_location_name_per_facility",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "is_active"],
                name="sc_loc_fac_active_idx",
            ),
            models.Index(
                fields=["facility", "location_type"],
                name="sc_loc_fac_type_idx",
            ),
        ]
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

# =========================
# 📝 PURCHASE REQUISITION
# =========================
class PurchaseRequisition(TenantModel):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        SUBMITTED = "submitted", _("Submitted")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")
        CONVERTED = "converted", _("Converted")
        CANCELLED = "cancelled", _("Cancelled")

    class Priority(models.TextChoices):
        LOW = "low", _("Low")
        NORMAL = "normal", _("Normal")
        HIGH = "high", _("High")
        URGENT = "urgent", _("Urgent")

    requisition_no = models.CharField(
        max_length=50,
        db_index=True,
    )

    department = models.ForeignKey(
        "hr.Department",
        on_delete=models.PROTECT,
        related_name="purchase_requisitions",
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_requisitions",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.NORMAL,
        db_index=True,
    )

    justification = models.TextField(
        blank=True,
        null=True,
    )

    requested_date = models.DateTimeField(
        auto_now_add=True,
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_purchase_requisitions",
    )

    approved_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    rejection_reason = models.TextField(
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "requisition_no"],
                name="unique_requisition_no_per_facility",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "status"],
                name="sc_req_facility_status_idx",
            ),
            models.Index(
                fields=["facility", "department"],
                name="sc_req_facility_dept_idx",
            ),
            models.Index(
                fields=["facility", "requested_date"],
                name="sc_req_facility_date_idx",
            ),
        ]

    def __str__(self):
        return self.requisition_no


# =========================
# 📦 PURCHASE REQUISITION ITEMS
# =========================
class PurchaseRequisitionItem(TenantModel):
    requisition = models.ForeignKey(
        PurchaseRequisition,
        on_delete=models.CASCADE,
        related_name="items",
    )

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="purchase_requisition_items",
    )

    quantity_requested = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    quantity_approved = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        null=True,
        blank=True,
    )

    notes = models.TextField(
        blank=True,
        null=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["requisition", "item"],
                name="unique_item_per_purchase_requisition",
            ),
        ]

    def __str__(self):
        return f"{self.requisition.requisition_no} - {self.item.name}"
    
# =========================
# 📄 PURCHASE ORDER
# =========================
class PurchaseOrder(TenantModel):
    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        SUBMITTED = "submitted", _("Submitted")
        APPROVED = "approved", _("Approved")
        RECEIVED = "received", _("Received")
        CANCELLED = "cancelled", _("Cancelled")

    requisition = models.ForeignKey(
        "supply_chain.PurchaseRequisition",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )

    order_no = models.CharField(max_length=50, unique=True, db_index=True)
    supplier = models.ForeignKey(
        "supply_chain.Supplier",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT
    )

    ordered_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True
    )

    order_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.order_no


class PurchaseOrderItem(TenantModel):
    order = models.ForeignKey(
        PurchaseOrder,
        related_name="items",
        on_delete=models.CASCADE
    )

    # ✅ string reference avoids circular imports
    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT
    )

    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

# =========================
# 📦 STOCK BATCH / LOT
# =========================
class StockBatch(TenantModel):
    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        related_name="batches",
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )

    batch_number = models.CharField(
        max_length=100,
    )

    expiry_date = models.DateField(
        null=True,
        blank=True,
    )

    quantity_received = models.PositiveIntegerField(
        default=0,
    )

    quantity_available = models.PositiveIntegerField(
        default=0,
    )

    unit_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["facility", "item", "location", "batch_number"],
                name="unique_batch_per_facility_item_location",
            ),
        ]
        indexes = [
            models.Index(
                fields=["facility", "item", "location"],
                name="sc_batch_fac_item_loc_idx",
            ),
            models.Index(
                fields=["facility", "expiry_date"],
                name="sc_batch_facility_expiry_idx",
            ),
        ]

    def __str__(self):
        return f"{self.item.name} - {self.batch_number}"

class InventoryPrice(TenantModel):
    """
    Selling-price history for an inventory item at a specific store/location.

    Purchase/procurement cost remains on StockBatch.unit_cost.
    """

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
        related_name="prices",
    )
    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="inventory_prices",
    )
    selling_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )
    effective_from = models.DateTimeField(auto_now_add=True)
    effective_to = models.DateTimeField(
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_from"]
        indexes = [
            models.Index(fields=["facility", "item", "location", "is_active"]),
        ]

    def __str__(self):
        return f"{self.item.name} - {self.location.name}: {self.selling_price}"

# ============================================================
# STOCK TRANSFERS
# ============================================================

class StockTransfer(TenantModel):
    class Status(models.TextChoices):
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")

    transfer_no = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
    )

    source_location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="outgoing_transfers",
    )

    destination_location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="incoming_transfers",
    )

    transferred_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
    )

    transfer_date = models.DateTimeField(
        auto_now_add=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.COMPLETED,
    )

    notes = models.CharField(
        max_length=255,
        blank=True,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["facility", "transfer_date"],
                name="sc_transfer_fac_date_idx",
            ),
            models.Index(
                fields=["facility", "status"],
                name="sc_transfer_fac_status_idx",
            ),
        ]
        ordering = ["-transfer_date"]

    def __str__(self):
        return self.transfer_no


class StockTransferItem(TenantModel):
    transfer = models.ForeignKey(
        StockTransfer,
        related_name="items",
        on_delete=models.CASCADE,
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
    )

    batch = models.ForeignKey(
        "supply_chain.StockBatch",
        on_delete=models.PROTECT,
        related_name="transfer_items",
    )

    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["transfer", "batch"],
                name="unique_transfer_batch",
            ),
        ]

    def __str__(self):
        return f"{self.transfer.transfer_no} - {self.item.name}"

# =========================
# 📥 STOCK RECEIPT
# =========================
class StockReceipt(TenantModel):
    class Status(models.TextChoices):
        RECEIVED = "received", _("Received")
        VERIFIED = "verified", _("Verified")
        REJECTED = "rejected", _("Rejected")

    received_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True
    )

    purchase_order = models.ForeignKey(
        "supply_chain.PurchaseOrder",
        on_delete=models.PROTECT,
        related_name="stock_receipts",
        null=True,
        blank=True,
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="stock_receipts",
    )

    receipt_date = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RECEIVED
    )


class StockReceiptItem(TenantModel):
    receipt = models.ForeignKey(
        StockReceipt,
        related_name="items",
        on_delete=models.CASCADE
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT
    )

    batch = models.ForeignKey(
        "supply_chain.StockBatch",
        on_delete=models.PROTECT,
        related_name="receipt_items",
        null=True,
        blank=True,
    )

    quantity_received = models.PositiveIntegerField()


# =========================
# 📤 STOCK ISSUE
# =========================
class StockIssue(TenantModel):
    class Status(models.TextChoices):
        ISSUED = "issued", _("Issued")
        CANCELLED = "cancelled", _("Cancelled")

    issued_to = models.CharField(max_length=200)

    issued_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="stock_issues",
    )

    issue_date = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED
    )


class StockIssueItem(TenantModel):
    issue = models.ForeignKey(
        StockIssue,
        related_name="items",
        on_delete=models.CASCADE
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT
    )

    quantity_issued = models.PositiveIntegerField()


# =========================
# 🧮 STOCK LEDGER (CORE ENGINE)
# =========================
class StockLedger(TenantModel):
    class TransactionType(models.TextChoices):
        RECEIPT = "receipt", _("Receipt")
        ISSUE = "issue", _("Issue")
        ADJUSTMENT = "adjustment", _("Adjustment")

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="stock_ledger_entries",
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices
    )

    quantity = models.IntegerField()
    # +ve = stock in
    # -ve = stock out

    reference = models.CharField(max_length=100, db_index=True)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    performed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True
    )

    class Meta:
        indexes = [
            models.Index(fields=["item", "created_at"]),
        ]

# ============================================================
# STOCK ADJUSTMENTS
# ============================================================

class StockAdjustment(TenantModel):
    class Status(models.TextChoices):
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")

    adjustment_no = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
    )

    location = models.ForeignKey(
        "supply_chain.StoreLocation",
        on_delete=models.PROTECT,
        related_name="stock_adjustments",
    )

    reason = models.CharField(
        max_length=100,
    )

    notes = models.CharField(
        max_length=255,
        blank=True,
    )

    adjusted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="stock_adjustments_created",
    )

    adjustment_date = models.DateTimeField(
        auto_now_add=True,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.COMPLETED,
    )

    class Meta:
        indexes = [
            models.Index(
                fields=["facility", "adjustment_date"],
                name="sc_adj_fac_date_idx",
            ),
            models.Index(
                fields=["facility", "location"],
                name="sc_adj_fac_location_idx",
            ),
        ]
        ordering = ["-adjustment_date"]

    def __str__(self):
        return self.adjustment_no


class StockAdjustmentItem(TenantModel):
    adjustment = models.ForeignKey(
        StockAdjustment,
        related_name="items",
        on_delete=models.CASCADE,
    )

    item = models.ForeignKey(
        "supply_chain.InventoryItem",
        on_delete=models.PROTECT,
    )

    batch = models.ForeignKey(
        "supply_chain.StockBatch",
        on_delete=models.PROTECT,
        related_name="adjustment_items",
    )

    previous_quantity = models.PositiveIntegerField()

    adjusted_quantity = models.PositiveIntegerField()

    difference = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["adjustment", "batch"],
                name="unique_adjustment_batch",
            ),
        ]

    def __str__(self):
        return (
            f"{self.adjustment.adjustment_no} - "
            f"{self.item.name} - "
            f"{self.batch.batch_number}"
        )

class StockIssueBatchAllocation(TenantModel):
    """
    Records the exact StockBatch quantities used to fulfil a StockIssueItem.
    This is traceability only; stock deduction remains in issue_stock().
    """

    issue_item = models.ForeignKey(
        "supply_chain.StockIssueItem",
        on_delete=models.CASCADE,
        related_name="batch_allocations",
    )
    batch = models.ForeignKey(
        "supply_chain.StockBatch",
        on_delete=models.PROTECT,
        related_name="issue_allocations",
    )
    quantity_issued = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("issue_item", "batch"),
                name="uniq_issue_item_batch_allocation",
            ),
        ]

    def __str__(self):
        return (
            f"{self.issue_item_id}: batch {self.batch_id} "
            f"({self.quantity_issued})"
        )