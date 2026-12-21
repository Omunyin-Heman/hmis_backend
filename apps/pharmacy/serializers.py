from rest_framework import serializers

from apps.clinical.models import Prescription, Treatment
from apps.pharmacy.models import Dispensing, Drug
from apps.supply_chain.models import StockBatch, StockIssueBatchAllocation


class PharmacyQueueSerializer(serializers.ModelSerializer):
    patient_id = serializers.IntegerField(
        source="encounter.patient.id",
        read_only=True,
    )
    patient_name = serializers.CharField(
        source="encounter.patient",
        read_only=True,
    )
    encounter_id = serializers.IntegerField(
        source="encounter.id",
        read_only=True,
    )

    class Meta:
        model = Treatment
        fields = (
            "id",
            "encounter_id",
            "patient_id",
            "patient_name",
            "drug",
            "dosage",
            "frequency",
            "duration",
            "instructions",
            "prescribed_by",
            "prescribed_at",
        )



class PrescriptionQueueSerializer(serializers.ModelSerializer):
    record_type = serializers.SerializerMethodField()
    prescription_id = serializers.IntegerField(
        source="id",
        read_only=True,
    )
    patient_id = serializers.IntegerField(
        source="patient.id",
        read_only=True,
    )
    patient_name = serializers.CharField(
        source="patient",
        read_only=True,
    )
    encounter_id = serializers.IntegerField(
        source="encounter.id",
        read_only=True,
    )
    dosage = serializers.CharField(
        source="dose",
        read_only=True,
    )
    duration = serializers.SerializerMethodField()
    remaining_quantity = serializers.IntegerField(
        read_only=True,
    )
    review_decision = serializers.CharField(
        read_only=True,
        allow_null=True,
    )
    review_notes = serializers.CharField(
        read_only=True,
        allow_null=True,
    )
    reviewed_at = serializers.DateTimeField(
        read_only=True,
        allow_null=True,
    )
    reviewed_by = serializers.IntegerField(
        read_only=True,
        allow_null=True,
    )
    approved_inventory_item = serializers.IntegerField(
        read_only=True,
        allow_null=True,
    )
    approved_item_name = serializers.CharField(
        read_only=True,
        allow_null=True,
    )
    approved_item_unit = serializers.CharField(
        read_only=True,
        allow_null=True,
    )
    is_substitution = serializers.BooleanField(
        read_only=True,
        allow_null=True,
    )
    substitution_reason = serializers.CharField(
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Prescription
        fields = (
            "id",
            "record_type",
            "prescription_id",
            "encounter_id",
            "approved_inventory_item",
            "approved_item_name",
            "approved_item_unit",
            "is_substitution",
            "substitution_reason",
            "patient_id",
            "patient_name",
            "drug",
            "strength",
            "dosage",
            "unit",
            "route",
            "frequency",
            "duration",
            "quantity",
            "remaining_quantity",
            "instructions",
            "prescribed_by",
            "prescribed_at",
            "status",
            "review_decision",
            "review_notes",
            "reviewed_at",
            "reviewed_by",
        )

    def get_record_type(self, obj):
        return "PRESCRIPTION"

    def get_duration(self, obj):
        return f"{obj.duration_days} days"

class PharmacyStockSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(
        source="item.name",
        read_only=True,
    )
    item_unit = serializers.CharField(
        source="item.unit",
        read_only=True,
    )
    item_category = serializers.CharField(
        source="item.category",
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
    location_type = serializers.CharField(
        source="location.location_type",
        read_only=True,
    )
    available_quantity = serializers.IntegerField(
        source="quantity_available",
        read_only=True,
    )
    selling_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = StockBatch
        fields = (
            "id",
            "item",
            "item_name",
            "item_unit",
            "item_category",
            "location",
            "location_name",
            "location_code",
            "location_type",
            "batch_number",
            "expiry_date",
            "available_quantity",
            "selling_price",
        )


class PharmacyBatchAllocationSerializer(serializers.Serializer):
    batch_id = serializers.IntegerField(source="batch.id", read_only=True)
    batch_number = serializers.CharField(source="batch.batch_number", read_only=True)
    expiry_date = serializers.DateField(
        source="batch.expiry_date", read_only=True, allow_null=True
    )
    quantity_issued = serializers.IntegerField(read_only=True)


class PharmacyDispensingSerializer(serializers.ModelSerializer):
    prescription_id = serializers.IntegerField(
        read_only=True,
        allow_null=True,
    )
    drug_name = serializers.CharField(
        source="drug.name",
        read_only=True,
    )
    inventory_item_name = serializers.CharField(
        source="inventory_item.name",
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
    dispensed_by_name = serializers.SerializerMethodField()
    batch_allocations = serializers.SerializerMethodField()

    class Meta:
        model = Dispensing
        fields = (
            "id",
            "treatment_id",
            "prescription_id",
            "drug",
            "drug_name",
            "inventory_item",
            "inventory_item_name",
            "stock_issue",
            "batch_allocations",
            "location",
            "location_name",
            "location_code",
            "quantity_dispensed",
            "selling_price",
            "dispensed_by",
            "dispensed_by_name",
            "dispensed_at",
        )
        read_only_fields = (
            "id",
            "dispensed_by",
            "dispensed_at",
        )

    def get_batch_allocations(self, obj):
        if not obj.stock_issue_id or not obj.inventory_item_id:
            return []

        allocations = []
        issue_items = getattr(obj.stock_issue, "_prefetched_objects_cache", {}).get("items")

        if issue_items is not None:
            for issue_item in issue_items:
                if issue_item.item_id != obj.inventory_item_id:
                    continue
                allocations.extend(
                    getattr(issue_item, "_prefetched_objects_cache", {}).get(
                        "batch_allocations", []
                    )
                )
        else:
            allocations = list(
                StockIssueBatchAllocation.objects
                .filter(
                    issue_item__issue_id=obj.stock_issue_id,
                    issue_item__item_id=obj.inventory_item_id,
                )
                .select_related("batch")
                .order_by(
                    "batch__expiry_date",
                    "batch__created_at",
                    "batch_id",
                )
            )

        allocations.sort(
            key=lambda allocation: (
                allocation.batch.expiry_date is None,
                allocation.batch.expiry_date,
                allocation.batch.created_at,
                allocation.batch_id,
            )
        )
        return PharmacyBatchAllocationSerializer(allocations, many=True).data

    def get_dispensed_by_name(self, obj):
        if not obj.dispensed_by:
            return None

        return (
            obj.dispensed_by.get_full_name()
            or obj.dispensed_by.email
        )



class DrugCatalogueSerializer(serializers.ModelSerializer):
    drug_id = serializers.IntegerField(source="id", read_only=True)

    class Meta:
        model = Drug
        fields = (
            "drug_id",
            "name",
            "generic_name",
            "strength",
            "form",
            "manufacturer",
            "atc_code",
            "is_formulary",
            "requires_approval",
            "is_active",
        )
