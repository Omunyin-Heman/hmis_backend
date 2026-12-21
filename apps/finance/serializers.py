from rest_framework import serializers

from .models import Bill, BillItem, Payment


class BillItemSerializer(serializers.ModelSerializer):
    total_price = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = BillItem
        fields = "__all__"


class BillSerializer(serializers.ModelSerializer):
    items = BillItemSerializer(many=True, read_only=True)
    patient_name = serializers.SerializerMethodField()
    total_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )
    amount = serializers.DecimalField(
        source="total_amount",
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = Bill
        fields = [
            "id", "facility", "patient", "patient_name", "encounter",
            "bill_no", "status", "created_at", "due_date",
            "items", "total_amount", "amount",
        ]
        read_only_fields = fields

    def get_patient_name(self, obj):
        patient = obj.patient
        return " ".join(
            part for part in (
                getattr(patient, "first_name", ""),
                getattr(patient, "last_name", ""),
            ) if part
        ).strip()


class PaymentSerializer(serializers.ModelSerializer):
    patient_name = serializers.SerializerMethodField()
    bill_no = serializers.CharField(source="bill.bill_no", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id", "bill", "bill_no", "patient_name",
            "amount", "method", "reference", "paid_at",
        ]
        read_only_fields = fields

    def get_patient_name(self, obj):
        patient = obj.bill.patient
        return " ".join(
            part for part in (
                getattr(patient, "first_name", ""),
                getattr(patient, "last_name", ""),
            ) if part
        ).strip()
