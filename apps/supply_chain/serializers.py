from rest_framework import serializers
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.db.models import Sum
from .services import issue_stock

from .models import (
    InventoryItem,
    InventoryPrice,
    Supplier,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    PurchaseOrder,
    PurchaseOrderItem,
    StockBatch,
    StockTransfer,
    StockTransferItem,
    StockReceipt,
    StockReceiptItem,
    StockIssue,
    StockIssueItem,
    StockAdjustment,
    StockAdjustmentItem,
    StockLedger,
    StoreLocation,
)


# ============================================================
# INVENTORY
# ============================================================

class InventoryItemSerializer(serializers.ModelSerializer):
    unit_cost = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=0,
        write_only=True,
    )

    class Meta:
        model = InventoryItem
        fields = "__all__"
        read_only_fields = ("facility", "created_at")


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"
        read_only_fields = (
            "facility",
            "created_at",
        )

# ============================================================
# INVENTORY PRICING
# ============================================================

class InventoryPriceSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )

    item_unit = serializers.CharField(
        source="item.unit",
        read_only=True,
    )

    location_name = serializers.CharField(
        source="location.name",
        read_only=True,
    )

    location_code = serializers.CharField(
        source="location.code",
        read_only=True,
    )

    class Meta:
        model = InventoryPrice
        fields = (
            "id",
            "facility",
            "item",
            "item_name",
            "item_unit",
            "location",
            "location_name",
            "location_code",
            "selling_price",
            "effective_from",
            "effective_to",
            "is_active",
            "created_at",
        )
        read_only_fields = (
            "id",
            "facility",
            "item_name",
            "item_unit",
            "location_name",
            "location_code",
            "effective_from",
            "created_at",
        )

    def validate(self, attrs):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        item = attrs.get("item")
        location = attrs.get("location")
        selling_price = attrs.get("selling_price")

        if item is not None and item.facility_id != facility.id:
            raise serializers.ValidationError({
                "item": (
                    "The selected inventory item does not belong "
                    "to your facility."
                )
            })

        if location is not None and location.facility_id != facility.id:
            raise serializers.ValidationError({
                "location": (
                    "The selected store location does not belong "
                    "to your facility."
                )
            })

        if selling_price is not None and selling_price < 0:
            raise serializers.ValidationError({
                "selling_price": "Selling price cannot be negative."
            })

        if item is not None and location is not None:
            if item.facility_id != location.facility_id:
                raise serializers.ValidationError({
                    "location": (
                        "The selected store location must belong "
                        "to the same facility as the inventory item."
                    )
                })

        return attrs


# ============================================================
# PURCHASE REQUISITIONS
# ============================================================

class PurchaseRequisitionItemSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )

    item_unit = serializers.CharField(
        source="item.unit",
        read_only=True,
    )

    class Meta:
        model = PurchaseRequisitionItem
        fields = (
            "id",
            "requisition",
            "facility",
            "item",
            "item_name",
            "item_unit",
            "quantity_requested",
            "quantity_approved",
            "notes",
        )
        read_only_fields = (
            "id",
            "requisition",
            "facility",
            "item_name",
            "item_unit",
        )

    def validate_item(self, item):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if item.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected inventory item does not belong to your facility."
            )

        return item

    def validate(self, attrs):
        quantity_requested = attrs.get("quantity_requested")
        quantity_approved = attrs.get("quantity_approved")

        if (
            quantity_approved is not None
            and quantity_approved > quantity_requested
        ):
            raise serializers.ValidationError({
                "quantity_approved": (
                    "Approved quantity cannot exceed requested quantity."
                )
            })

        return attrs


class PurchaseRequisitionSerializer(serializers.ModelSerializer):
    items = PurchaseRequisitionItemSerializer(many=True)

    requested_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    department_name = serializers.CharField(
        source="department.name",
        read_only=True,
    )

    class Meta:
        model = PurchaseRequisition
        fields = (
            "id",
            "facility",
            "requisition_no",
            "department",
            "department_name",
            "requested_by",
            "requested_by_name",
            "status",
            "priority",
            "justification",
            "requested_date",
            "approved_by",
            "approved_by_name",
            "approved_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "items",
        )
        read_only_fields = (
            "id",
            "facility",
            "requested_by",
            "requested_by_name",
            "status",
            "requested_date",
            "approved_by",
            "approved_by_name",
            "approved_at",
            "created_at",
            "updated_at",
        )

    def get_requested_by_name(self, obj):
        if obj.requested_by:
            return (
                obj.requested_by.get_full_name()
                or obj.requested_by.email
            )
        return None

    def get_approved_by_name(self, obj):
        if obj.approved_by:
            return (
                obj.approved_by.get_full_name()
                or obj.approved_by.email
            )
        return None

    def validate_department(self, department):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if department.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected department does not belong to your facility."
            )

        return department

    def validate_requisition_no(self, requisition_no):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            return requisition_no

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        queryset = PurchaseRequisition.objects.filter(
            facility=facility,
            requisition_no=requisition_no,
        )

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "A requisition with this number already exists "
                "in your facility."
            )

        return requisition_no

    def validate(self, attrs):
        items = attrs.get("items")

        if self.instance is None and not items:
            raise serializers.ValidationError({
                "items": "At least one requisition item is required."
            })

        if items:
            item_ids = [item["item"].id for item in items]

            if len(item_ids) != len(set(item_ids)):
                raise serializers.ValidationError({
                    "items": (
                        "The same inventory item cannot appear "
                        "more than once in a requisition."
                    )
                })

        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop("items")

        request = self.context.get("request")
        user = request.user if request else None
        facility = getattr(user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        with transaction.atomic():
            requisition = PurchaseRequisition.objects.create(
                **validated_data,
                facility=facility,
                requested_by=user,
            )

            PurchaseRequisitionItem.objects.bulk_create([
                PurchaseRequisitionItem(
                    facility=facility,
                    requisition=requisition,
                    **item_data,
                )
                for item_data in items_data
            ])

        return requisition

# ============================================================
# PURCHASE ORDERS
# ============================================================

class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PurchaseOrderItem
        fields = "__all__"
        read_only_fields = ("order", "facility")


class PurchaseOrderFromRequisitionSerializer(serializers.Serializer):
    order_no = serializers.CharField(max_length=50)
    supplier = serializers.PrimaryKeyRelatedField(
        queryset=Supplier.objects.all()
    )
    items = serializers.ListField(
        child=serializers.DictField(),
        allow_empty=False,
    )

    def validate(self, attrs):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        requisition = self.context.get("requisition")

        if requisition is None:
            raise serializers.ValidationError(
                "Requisition is required."
            )

        if requisition.status != PurchaseRequisition.Status.APPROVED:
            raise serializers.ValidationError(
                "Only approved requisitions can be converted to a purchase order."
            )

        supplier = attrs["supplier"]

        if supplier.facility_id != facility.id:
            raise serializers.ValidationError(
                "The selected supplier does not belong to your facility."
            )

        if not supplier.is_active:
            raise serializers.ValidationError(
                "The selected supplier is inactive."
            )

        if PurchaseOrder.objects.filter(
            order_no=attrs["order_no"]
        ).exists():
            raise serializers.ValidationError(
                {"order_no": "A purchase order with this order number already exists."}
            )

        requisition_items = {
            item.id: item
            for item in requisition.items.all()
        }

        if len(attrs["items"]) != len(requisition_items):
            raise serializers.ValidationError(
                {
                    "items": (
                        "All approved requisition items must be included "
                        "in the purchase order."
                    )
                }
            )

        seen = set()

        for entry in attrs["items"]:
            requisition_item_id = entry.get("requisition_item")
            quantity = entry.get("quantity")
            unit_price = entry.get("unit_price")

            if requisition_item_id in seen:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The same requisition item cannot be included "
                            "more than once."
                        )
                    }
                )

            requisition_item = requisition_items.get(requisition_item_id)

            if requisition_item is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Requisition item {requisition_item_id} "
                            "does not belong to this requisition."
                        )
                    }
                )

            if requisition_item.quantity_approved is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Requisition item {requisition_item.id} "
                            "has no approved quantity."
                        )
                    }
                )

            try:
                quantity = int(quantity)
            except (TypeError, ValueError):
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Invalid quantity for requisition item "
                            f"{requisition_item.id}."
                        )
                    }
                )

            if quantity < 1:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Quantity for requisition item "
                            f"{requisition_item.id} must be at least 1."
                        )
                    }
                )

            if quantity > requisition_item.quantity_approved:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Quantity for requisition item "
                            f"{requisition_item.id} cannot exceed "
                            f"the approved quantity "
                            f"({requisition_item.quantity_approved})."
                        )
                    }
                )

            if unit_price is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Unit price is required for requisition "
                            f"item {requisition_item.id}."
                        )
                    }
                )

            seen.add(requisition_item_id)

        if seen != set(requisition_items.keys()):
            raise serializers.ValidationError(
                {
                    "items": (
                        "All approved requisition items must be included "
                        "in the purchase order."
                    )
                }
            )

        return attrs

class PurchaseOrderSerializer(serializers.ModelSerializer):
    items = PurchaseOrderItemSerializer(many=True, allow_empty=False)
    ordered_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = "__all__"
        read_only_fields = (
            "facility",
            "ordered_by",
            "order_date",
            "ordered_by_name",
        )

    def get_ordered_by_name(self, obj):
        if obj.ordered_by:
            return obj.ordered_by.get_full_name() or obj.ordered_by.email
        return None

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        facility = getattr(user, "facility", None)

        if not user or not user.is_authenticated:
            raise serializers.ValidationError(
                "An authenticated user is required."
            )

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        if self.instance and "status" in attrs:
            raise serializers.ValidationError({
                "status": "Use the approval workflow to change purchase order status."
            })

        if not self.instance:
            status = attrs.get("status", PurchaseOrder.Status.DRAFT)
            allowed_statuses = (
                PurchaseOrder.Status.DRAFT,
                PurchaseOrder.Status.SUBMITTED,
            )

            if status not in allowed_statuses:
                raise serializers.ValidationError({
                    "status": "A purchase order can only be created as draft or submitted."
                })

        supplier = attrs.get("supplier")
        if supplier is not None:
            if supplier.facility_id != facility.id:
                raise serializers.ValidationError({
                    "supplier": "The supplier must belong to your facility."
                })
            if not supplier.is_active:
                raise serializers.ValidationError({
                    "supplier": "The selected supplier is inactive."
                })

        requisition = attrs.get("requisition")
        if requisition is not None and requisition.facility_id != facility.id:
            raise serializers.ValidationError({
                "requisition": "The requisition must belong to your facility."
            })

        items = attrs.get("items", [])
        for index, item_data in enumerate(items):
            item = item_data.get("item")
            if item is None or item.facility_id != facility.id:
                raise serializers.ValidationError({
                    "items": {
                        index: "Every inventory item must belong to your facility."
                    }
                })

        return attrs

    @transaction.atomic
    def create(self, validated_data):
        items_data = validated_data.pop("items")

        request = self.context["request"]
        facility = request.user.facility

        validated_data.pop("facility", None)

        order = PurchaseOrder.objects.create(
            **validated_data,
            facility=facility,
            ordered_by=request.user,
        )

        for item_data in items_data:
            PurchaseOrderItem.objects.create(
                order=order,
                facility=facility,
                **item_data,
            )

        return order

# ============================================================
# STOCK TRANSFERS
# ============================================================

class StockTransferItemSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )

    batch_number = serializers.CharField(
        source="batch.batch_number",
        read_only=True,
    )

    class Meta:
        model = StockTransferItem
        fields = (
            "id",
            "transfer",
            "facility",
            "item",
            "item_name",
            "batch",
            "batch_number",
            "quantity",
        )
        read_only_fields = (
            "id",
            "transfer",
            "facility",
            "item_name",
            "batch_number",
        )


class StockTransferSerializer(serializers.ModelSerializer):
    items = StockTransferItemSerializer(many=True)

    class Meta:
        model = StockTransfer
        fields = "__all__"
        read_only_fields = (
            "facility",
            "transferred_by",
            "transfer_date",
            "status",
        )

    def validate(self, attrs):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        source_location = attrs.get("source_location")
        destination_location = attrs.get("destination_location")

        if source_location is None:
            raise serializers.ValidationError(
                {
                    "source_location": (
                        "A source store location is required."
                    )
                }
            )

        if destination_location is None:
            raise serializers.ValidationError(
                {
                    "destination_location": (
                        "A destination store location is required."
                    )
                }
            )

        if source_location.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "source_location": (
                        "The source location does not belong "
                        "to your facility."
                    )
                }
            )

        if destination_location.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "destination_location": (
                        "The destination location does not belong "
                        "to your facility."
                    )
                }
            )

        if not source_location.is_active:
            raise serializers.ValidationError(
                {
                    "source_location": (
                        "Stock transfers cannot use an inactive "
                        "source location."
                    )
                }
            )

        if not destination_location.is_active:
            raise serializers.ValidationError(
                {
                    "destination_location": (
                        "Stock transfers cannot use an inactive "
                        "destination location."
                    )
                }
            )

        if source_location.id == destination_location.id:
            raise serializers.ValidationError(
                {
                    "destination_location": (
                        "Source and destination locations "
                        "must be different."
                    )
                }
            )

        transfer_no = attrs.get("transfer_no")

        if StockTransfer.objects.filter(
            transfer_no=transfer_no
        ).exists():
            raise serializers.ValidationError(
                {
                    "transfer_no": (
                        "A stock transfer with this number already exists."
                    )
                }
            )

        items_data = attrs.get("items", [])

        if not items_data:
            raise serializers.ValidationError(
                {
                    "items": (
                        "At least one transfer item is required."
                    )
                }
            )

        seen_batches = set()

        for item_data in items_data:
            item = item_data.get("item")
            batch = item_data.get("batch")
            quantity = item_data.get("quantity")

            if batch is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "A stock batch is required for every "
                            "transfer item."
                        )
                    }
                )

            if item.facility_id != facility.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Inventory item {item.name} does not "
                            "belong to your facility."
                        )
                    }
                )

            if batch.facility_id != facility.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The selected batch does not belong "
                            "to your facility."
                        )
                    }
                )

            if (
                batch.expiry_date is not None
                and batch.expiry_date < timezone.localdate()
            ):
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch.batch_number} has expired "
                            "and cannot be transferred."
                        )
                    }
                )

            if batch.location_id != source_location.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch.batch_number} is not "
                            "stored in the selected source location."
                        )
                    }
                )

            if batch.item_id != item.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch.batch_number} does not "
                            f"belong to {item.name}."
                        )
                    }
                )

            if not quantity or quantity < 1:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "Transfer quantity must be at least 1."
                        )
                    }
                )

            if batch.id in seen_batches:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The same stock batch cannot be included "
                            "more than once in a transfer."
                        )
                    }
                )

            seen_batches.add(batch.id)

        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        validated_data.pop("facility", None)

        request = self.context.get("request")
        user = request.user
        facility = getattr(user, "facility", None)

        with transaction.atomic():
            source_location = validated_data["source_location"]
            destination_location = validated_data["destination_location"]

            transfer = StockTransfer.objects.create(
                **validated_data,
                facility=facility,
                transferred_by=user,
            )

            for item_data in items_data:
                item = item_data["item"]
                batch = (
                    StockBatch.objects
                    .select_for_update()
                    .get(pk=item_data["batch"].pk)
                )
                quantity = item_data["quantity"]

                # Revalidate the locked database row. Serializer validation
                # happened earlier and the batch may have changed since then.
                if batch.facility_id != facility.id:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                "The selected batch no longer belongs "
                                "to your facility."
                            )
                        }
                    )

                if batch.location_id != source_location.id:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Batch {batch.batch_number} is no longer "
                                "in the selected source location."
                            )
                        }
                    )

                if batch.item_id != item.id:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Batch {batch.batch_number} no longer "
                                f"belongs to {item.name}."
                            )
                        }
                    )

                if (
                    batch.expiry_date is not None
                    and batch.expiry_date < timezone.localdate()
                ):
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Batch {batch.batch_number} has expired "
                                "and cannot be transferred."
                            )
                        }
                    )

                if not quantity or quantity < 1:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                "Transfer quantity must be at least 1."
                            )
                        }
                    )

                if batch.quantity_available < quantity:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Insufficient stock for "
                                f"{item.name}, batch "
                                f"{batch.batch_number}. "
                                f"Available: "
                                f"{batch.quantity_available}, "
                                f"requested: {quantity}."
                            )
                        }
                    )

                batch.quantity_available -= quantity
                batch.save(
                    update_fields=["quantity_available"]
                )

                destination_batch = (
                    StockBatch.objects
                    .select_for_update()
                    .filter(
                        facility=facility,
                        item=item,
                        location=destination_location,
                        batch_number=batch.batch_number,
                    )
                    .first()
                )

                if destination_batch is None:
                    try:
                        with transaction.atomic():
                            destination_batch = StockBatch.objects.create(
                                facility=facility,
                                item=item,
                                location=destination_location,
                                batch_number=batch.batch_number,
                                expiry_date=batch.expiry_date,
                                quantity_received=quantity,
                                quantity_available=quantity,
                                unit_cost=batch.unit_cost,
                            )
                    except IntegrityError as exc:
                        cause = exc.__cause__
                        diagnostics = getattr(cause, "diag", None)
                        constraint_name = getattr(
                            diagnostics,
                            "constraint_name",
                            None,
                        )

                        if (
                            constraint_name
                            != "unique_batch_per_facility_item_location"
                        ):
                            raise

                        destination_batch = (
                            StockBatch.objects
                            .select_for_update()
                            .get(
                                facility=facility,
                                item=item,
                                location=destination_location,
                                batch_number=batch.batch_number,
                            )
                        )

                        if (
                            destination_batch.expiry_date is not None
                            and batch.expiry_date is not None
                            and destination_batch.expiry_date
                            != batch.expiry_date
                        ):
                            raise serializers.ValidationError(
                                {
                                    "items": (
                                        f"Destination batch "
                                        f"{batch.batch_number} has a "
                                        "different expiry date."
                                    )
                                }
                            )

                        destination_batch.quantity_received += quantity
                        destination_batch.quantity_available += quantity

                        if destination_batch.expiry_date is None:
                            destination_batch.expiry_date = batch.expiry_date

                        if destination_batch.unit_cost == 0:
                            destination_batch.unit_cost = batch.unit_cost

                        destination_batch.save(
                            update_fields=[
                                "expiry_date",
                                "quantity_received",
                                "quantity_available",
                                "unit_cost",
                            ]
                        )
                else:
                    if (
                        destination_batch.expiry_date is not None
                        and batch.expiry_date is not None
                        and destination_batch.expiry_date
                        != batch.expiry_date
                    ):
                        raise serializers.ValidationError(
                            {
                                "items": (
                                    f"Destination batch "
                                    f"{batch.batch_number} has a "
                                    "different expiry date."
                                )
                            }
                        )

                    destination_batch.quantity_received += quantity
                    destination_batch.quantity_available += quantity

                    if destination_batch.expiry_date is None:
                        destination_batch.expiry_date = batch.expiry_date

                    if destination_batch.unit_cost == 0:
                        destination_batch.unit_cost = batch.unit_cost

                    destination_batch.save(
                        update_fields=[
                            "expiry_date",
                            "quantity_received",
                            "quantity_available",
                            "unit_cost",
                        ]
                    )

                StockTransferItem.objects.create(
                    transfer=transfer,
                    facility=facility,
                    item=item,
                    batch=batch,
                    quantity=quantity,
                )

                StockLedger.objects.create(
                    item=item,
                    location=source_location,
                    transaction_type="issue",
                    quantity=-quantity,
                    reference=f"Transfer-{transfer.transfer_no}-OUT",
                    cost_price=batch.unit_cost,
                    performed_by=user,
                    facility=facility,
                )

                StockLedger.objects.create(
                    item=item,
                    location=destination_location,
                    transaction_type="receipt",
                    quantity=quantity,
                    reference=f"Transfer-{transfer.transfer_no}-IN",
                    cost_price=batch.unit_cost,
                    performed_by=user,
                    facility=facility,
                )

        return transfer


# ============================================================
# STOCK RECEIPTS
# ============================================================

class StockReceiptItemSerializer(serializers.ModelSerializer):
    batch_number = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=False,
    )

    expiry_date = serializers.DateField(
        write_only=True,
        required=False,
        allow_null=True,
    )


    unit_cost = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=0,
        write_only=True,
    )
    class Meta:
        model = StockReceiptItem
        fields = (
            "id",
            "receipt",
            "facility",
            "item",
            "batch",
            "batch_number",
            "expiry_date",
            "unit_cost",
            "quantity_received",
        )
        read_only_fields = (
            "id",
            "receipt",
            "facility",
            "batch",
        )

    def validate(self, attrs):
        batch_number = attrs.get("batch_number")
        expiry_date = attrs.get("expiry_date")

        if not batch_number:
            raise serializers.ValidationError(
                {
                    "batch_number": (
                        "Batch/lot number is required for stock receiving."
                    )
                }
            )

        if expiry_date is not None:
            from django.utils import timezone

            if expiry_date < timezone.localdate():
                raise serializers.ValidationError(
                    {
                        "expiry_date": (
                            "Expiry date cannot be in the past."
                        )
                    }
                )

        return attrs


class StockReceiptSerializer(serializers.ModelSerializer):
    items = StockReceiptItemSerializer(many=True)

    received_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockReceipt
        fields = "__all__"
        read_only_fields = (
            "facility",
            "received_by",
            "receipt_date",
            "received_by_name",
            "status",
        )

    def get_received_by_name(self, obj):
        if obj.received_by:
            return (
                obj.received_by.get_full_name()
                or obj.received_by.email
            )
        return None

    def validate(self, attrs):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )


        location = attrs.get("location")

        if location is None:
            raise serializers.ValidationError(
                {
                    "location": (
                        "A store location is required for stock receiving."
                    )
                }
            )

        if location.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "location": (
                        "The selected store location does not belong to your facility."
                    )
                }
            )

        purchase_order = attrs.get("purchase_order")

        if purchase_order is None:
            raise serializers.ValidationError(
                {
                    "purchase_order": (
                        "A purchase order is required for stock receiving."
                    )
                }
            )

        if purchase_order.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "purchase_order": (
                        "The purchase order does not belong to your facility."
                    )
                }
            )

        if purchase_order.status not in (
            PurchaseOrder.Status.APPROVED,
            PurchaseOrder.Status.RECEIVED,
        ):
            raise serializers.ValidationError(
                {
                    "purchase_order": (
                        "Only approved or partially received purchase "
                        "orders can receive stock."
                    )
                }
            )

        items_data = attrs.get("items", [])

        if not items_data:
            raise serializers.ValidationError(
                {"items": "At least one receipt item is required."}
            )

        po_items = list(
            purchase_order.items.select_related("item").all()
        )

        po_items_by_item = {}

        for po_item in po_items:
            if po_item.item_id in po_items_by_item:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The purchase order contains duplicate "
                            "lines for the same inventory item."
                        )
                    }
                )

            po_items_by_item[po_item.item_id] = po_item

        seen_items = set()

        for item_data in items_data:
            item = item_data["item"]
            quantity = item_data["quantity_received"]
            batch_number = item_data.get("batch_number")

            if item.facility_id != facility.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"{item.name} does not belong to your facility."
                        )
                    }
                )
            expiry_date = item_data.get("expiry_date")

            if not batch_number:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"A batch/lot number is required when "
                            f"receiving {item.name}."
                        )
                    }
                )

            if expiry_date is not None:
                from django.utils import timezone

                if expiry_date < timezone.localdate():
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Expiry date for {item.name} "
                                "cannot be in the past."
                            )
                        }
                    )

            existing_batch = (
                StockBatch.objects.filter(
                    facility=facility,
                    item=item,
                    location=location,
                    batch_number=batch_number,
                ).first()
            )

            if (
                existing_batch
                and existing_batch.expiry_date is not None
                and expiry_date is not None
                and existing_batch.expiry_date != expiry_date
            ):
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch_number} already exists for "
                            f"{item.name} with a different expiry date."
                        )
                    }
                )

            if item.id in seen_items:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Inventory item {item.id} cannot appear "
                            "more than once in one receipt."
                        )
                    }
                )

            po_item = po_items_by_item.get(item.id)

            if po_item is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"{item.name} is not included in "
                            f"purchase order {purchase_order.order_no}."
                        )
                    }
                )

            if quantity < 1:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Received quantity for {item.name} "
                            "must be at least 1."
                        )
                    }
                )

            already_received = (
                StockReceiptItem.objects.filter(
                    receipt__purchase_order=purchase_order,
                    item=item,
                    receipt__status__in=[
                        StockReceipt.Status.RECEIVED,
                        StockReceipt.Status.VERIFIED,
                    ],
                ).aggregate(
                    total=Sum("quantity_received")
                )["total"]
                or 0
            )

            outstanding = (
                po_item.quantity - already_received
            )

            if quantity > outstanding:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Cannot receive {quantity} units of "
                            f"{item.name}. "
                            f"Only {outstanding} units remain outstanding "
                            f"on purchase order {purchase_order.order_no}."
                        )
                    }
                )

            seen_items.add(item.id)

        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        validated_data.pop("facility", None)

        request = self.context.get("request")
        user = request.user
        facility = getattr(user, "facility", None)
        purchase_order = validated_data["purchase_order"]

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        with transaction.atomic():
            purchase_order = (
                PurchaseOrder.objects
                .select_for_update()
                .prefetch_related("items")
                .get(pk=purchase_order.pk)
            )

            receipt = StockReceipt.objects.create(
                **validated_data,
                facility=facility,
                received_by=user,
            )

            for item_data in items_data:
                item = item_data["item"]
                quantity = item_data["quantity_received"]
                batch_number = item_data.pop("batch_number")
                expiry_date = item_data.pop("expiry_date", None)
                unit_cost = item_data.pop("unit_cost", None)

                po_item = (
                    PurchaseOrderItem.objects
                    .select_for_update()
                    .get(
                        order=purchase_order,
                        item=item,
                    )
                )

                already_received = (
                    StockReceiptItem.objects.filter(
                        receipt__purchase_order=purchase_order,
                        item=item,
                        receipt__status__in=[
                            StockReceipt.Status.RECEIVED,
                            StockReceipt.Status.VERIFIED,
                        ],
                    ).aggregate(
                        total=Sum("quantity_received")
                    )["total"]
                    or 0
                )

                outstanding = (
                    po_item.quantity - already_received
                )

                if quantity > outstanding:
                    raise serializers.ValidationError(
                        {
                            "items": (
                                f"Cannot receive {quantity} units of "
                                f"{item.name}. "
                                f"Only {outstanding} units remain."
                            )
                        }
                    )

                batch = (
                    StockBatch.objects
                    .select_for_update()
                    .filter(
                        facility=facility,
                        item=item,
                        location=validated_data["location"],
                        batch_number=batch_number,
                    )
                    .first()
                )

                if batch is None:
                    batch = StockBatch.objects.create(
                        facility=facility,
                        item=item,
                        location=validated_data["location"],
                        batch_number=batch_number,
                        expiry_date=expiry_date,
                        quantity_received=quantity,
                        quantity_available=quantity,
                        unit_cost=(unit_cost if unit_cost is not None else po_item.unit_price),
                    )
                else:
                    if (
                        batch.expiry_date is not None
                        and expiry_date is not None
                        and batch.expiry_date != expiry_date
                    ):
                        raise serializers.ValidationError(
                            {
                                "items": (
                                    f"Batch {batch_number} already exists "
                                    f"for {item.name} with a different "
                                    "expiry date."
                                )
                            }
                        )

                    if (
                        batch.expiry_date is None
                        and expiry_date is not None
                    ):
                        batch.expiry_date = expiry_date

                    batch.quantity_received += quantity
                    batch.quantity_available += quantity

                    if batch.unit_cost == 0:
                        batch.unit_cost = (
                            unit_cost
                            if unit_cost is not None
                            else po_item.unit_price
                        )

                    batch.save(
                        update_fields=[
                            "expiry_date",
                            "quantity_received",
                            "quantity_available",
                            "unit_cost",
                        ]
                    )

                StockReceiptItem.objects.create(
                    receipt=receipt,
                    facility=facility,
                    item=item,
                    batch=batch,
                    quantity_received=quantity,
                )

                StockLedger.objects.create(
                    item=item,
                    transaction_type="receipt",
                    quantity=quantity,
                    reference=(
                        f"PO-{purchase_order.order_no}"
                        f"-Receipt-{receipt.id}"
                    ),
                    cost_price=(unit_cost if unit_cost is not None else po_item.unit_price),
                    performed_by=user,
                    facility=facility,
                    location=validated_data["location"],
                )

            fully_received = True

            for po_item in purchase_order.items.all():
                received_quantity = (
                    StockReceiptItem.objects.filter(
                        receipt__purchase_order=purchase_order,
                        item=po_item.item,
                        receipt__status__in=[
                            StockReceipt.Status.RECEIVED,
                            StockReceipt.Status.VERIFIED,
                        ],
                    ).aggregate(
                        total=Sum("quantity_received")
                    )["total"]
                    or 0
                )

                if received_quantity < po_item.quantity:
                    fully_received = False
                    break

            if fully_received:
                purchase_order.status = PurchaseOrder.Status.RECEIVED
                purchase_order.save(
                    update_fields=["status"]
                )

        return receipt


# ============================================================
# STOCK ISSUES
# ============================================================

class StockIssueItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = StockIssueItem
        fields = "__all__"
        read_only_fields = ("issue", "facility")


class StockIssueSerializer(serializers.ModelSerializer):
    items = StockIssueItemSerializer(many=True)

    issued_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockIssue
        fields = "__all__"
        read_only_fields = (
            "facility",
            "issued_by",
            "issue_date",
            "issued_by_name",
            "status",
        )

    def get_issued_by_name(self, obj):
        if obj.issued_by:
            return obj.issued_by.get_full_name() or obj.issued_by.email
        return None

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        validated_data.pop("facility", None)

        request = self.context.get("request")
        user = request.user if request else None
        facility = getattr(user, "facility", None)

        location = validated_data.pop("location")
        issued_to = validated_data.pop("issued_to")

        if validated_data:
            raise serializers.ValidationError({
                "detail": (
                    "Unsupported stock issue fields: "
                    + ", ".join(sorted(validated_data.keys()))
                )
            })

        return issue_stock(
            facility=facility,
            location=location,
            items=items_data,
            issued_by=user,
            issued_to=issued_to,
        )


# ============================================================
# STOCK ADJUSTMENTS
# ============================================================

class StockAdjustmentItemSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )

    batch_number = serializers.CharField(
        source="batch.batch_number",
        read_only=True,
    )

    class Meta:
        model = StockAdjustmentItem
        fields = "__all__"
        read_only_fields = (
            "adjustment",
            "facility",
            "previous_quantity",
            "difference",
            "item_name",
            "batch_number",
        )


class StockAdjustmentSerializer(serializers.ModelSerializer):
    items = StockAdjustmentItemSerializer(many=True)

    adjusted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockAdjustment
        fields = "__all__"
        read_only_fields = (
            "facility",
            "adjusted_by",
            "adjustment_date",
            "adjusted_by_name",
            "status",
        )

    def get_adjusted_by_name(self, obj):
        if obj.adjusted_by:
            return (
                obj.adjusted_by.get_full_name()
                or obj.adjusted_by.email
            )
        return None

    def validate(self, attrs):
        request = self.context.get("request")

        if not request or not request.user.is_authenticated:
            raise serializers.ValidationError(
                "Authenticated user is required."
            )

        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise serializers.ValidationError(
                "Your user account is not assigned to a facility."
            )

        location = attrs.get("location")

        if location is None:
            raise serializers.ValidationError(
                {
                    "location": (
                        "A store location is required for "
                        "stock adjustment."
                    )
                }
            )

        if location.facility_id != facility.id:
            raise serializers.ValidationError(
                {
                    "location": (
                        "The selected store location does not "
                        "belong to your facility."
                    )
                }
            )

        if not location.is_active:
            raise serializers.ValidationError(
                {
                    "location": (
                        "Stock adjustments cannot be made "
                        "against an inactive store location."
                    )
                }
            )

        adjustment_no = attrs.get("adjustment_no")

        if StockAdjustment.objects.filter(
            adjustment_no=adjustment_no
        ).exists():
            raise serializers.ValidationError(
                {
                    "adjustment_no": (
                        "A stock adjustment with this number "
                        "already exists."
                    )
                }
            )

        items_data = attrs.get("items", [])

        if not items_data:
            raise serializers.ValidationError(
                {
                    "items": (
                        "At least one adjustment item is required."
                    )
                }
            )

        seen_batches = set()

        for item_data in items_data:
            item = item_data.get("item")
            batch = item_data.get("batch")
            adjusted_quantity = item_data.get("adjusted_quantity")

            if batch is None:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "A stock batch is required for every "
                            "adjustment item."
                        )
                    }
                )

            if batch.facility_id != facility.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The selected batch does not belong "
                            "to your facility."
                        )
                    }
                )

            if batch.location_id != location.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch.batch_number} is not "
                            "stored in the selected location."
                        )
                    }
                )

            if batch.item_id != item.id:
                raise serializers.ValidationError(
                    {
                        "items": (
                            f"Batch {batch.batch_number} does not "
                            f"belong to {item.name}."
                        )
                    }
                )

            if adjusted_quantity is None or adjusted_quantity < 0:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "Adjusted quantity cannot be negative."
                        )
                    }
                )

            if batch.id in seen_batches:
                raise serializers.ValidationError(
                    {
                        "items": (
                            "The same stock batch cannot be included "
                            "more than once in an adjustment."
                        )
                    }
                )

            seen_batches.add(batch.id)

        return attrs

    def create(self, validated_data):
        items_data = validated_data.pop("items")
        validated_data.pop("facility", None)

        request = self.context.get("request")
        user = request.user
        facility = getattr(user, "facility", None)

        with transaction.atomic():
            location = validated_data["location"]

            adjustment = StockAdjustment.objects.create(
                **validated_data,
                facility=facility,
                adjusted_by=user,
            )

            for item_data in items_data:
                item = item_data["item"]
                batch = (
                    StockBatch.objects
                    .select_for_update()
                    .get(pk=item_data["batch"].pk)
                )

                # Re-check ownership/location after locking.
                if (
                    batch.facility_id != facility.id
                    or batch.location_id != location.id
                    or batch.item_id != item.id
                ):
                    raise serializers.ValidationError(
                        {
                            "items": (
                                "The selected stock batch is no "
                                "longer valid for this adjustment."
                            )
                        }
                    )

                previous_quantity = batch.quantity_available
                adjusted_quantity = item_data["adjusted_quantity"]
                difference = (
                    adjusted_quantity - previous_quantity
                )

                if difference != 0:
                    batch.quantity_available = adjusted_quantity
                    batch.save(
                        update_fields=["quantity_available"]
                    )

                    StockLedger.objects.create(
                        item=item,
                        location=location,
                        transaction_type="adjustment",
                        quantity=difference,
                        reference=(
                            f"Adjustment-"
                            f"{adjustment.adjustment_no}"
                        ),
                        cost_price=batch.unit_cost,
                        performed_by=user,
                        facility=facility,
                    )

                StockAdjustmentItem.objects.create(
                    adjustment=adjustment,
                    facility=facility,
                    item=item,
                    batch=batch,
                    previous_quantity=previous_quantity,
                    adjusted_quantity=adjusted_quantity,
                    difference=difference,
                )

        return adjustment

# ============================================================
# STOCK LEDGER
# ============================================================

class StockLedgerSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )

    performed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockLedger
        fields = "__all__"
        read_only_fields = (
            "facility",
            "created_at",
            "performed_by",
            "item_name",
            "performed_by_name",
        )

    def get_performed_by_name(self, obj):
        if obj.performed_by:
            return obj.performed_by.get_full_name() or obj.performed_by.email
        return None


# ============================================================
# STORE LOCATIONS
# ============================================================

class StoreLocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreLocation
        fields = (
            "id",
            "name",
            "code",
            "location_type",
            "is_active",
        )
        read_only_fields = fields










