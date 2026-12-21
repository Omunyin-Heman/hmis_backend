from rest_framework import serializers
from .models import (
    Claim,
    ClaimItem,
    InsuranceProvider,
    InsurancePlan,
)


class ClaimItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClaimItem
        fields = "__all__"


class ClaimSerializer(serializers.ModelSerializer):
    items = ClaimItemSerializer(many=True, read_only=True)

    class Meta:
        model = Claim
        fields = "__all__"


class InsuranceProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = InsuranceProvider
        fields = (
            "id",
            "name",
            "code",
            "contact_phone",
            "email",
            "is_active",
        )
        read_only_fields = ("id",)

    def validate_code(self, value):
        return value.strip().upper()

    def validate_name(self, value):
        return value.strip()


class InsurancePlanSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(
        source="provider.name",
        read_only=True,
    )

    class Meta:
        model = InsurancePlan
        fields = (
            "id",
            "provider",
            "provider_name",
            "name",
            "code",
            "description",
            "is_active",
        )
        read_only_fields = ("id", "provider_name")

    def validate(self, attrs):
        provider = attrs.get(
            "provider",
            getattr(self.instance, "provider", None),
        )
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if not provider or not user or not user.is_authenticated:
            return attrs

        if self.instance is not None:
            target_facility_id = self.instance.facility_id
        elif user.is_superuser:
            target_facility_id = None
        else:
            target_facility_id = user.facility_id

        if provider.facility_id != target_facility_id:
            raise serializers.ValidationError({
                "provider": (
                    "Provider and plan must belong to the same scope: "
                    "both global or both assigned to the same facility."
                )
            })

        return attrs

    def validate_code(self, value):
        return value.strip().upper()

    def validate_name(self, value):
        return value.strip()
