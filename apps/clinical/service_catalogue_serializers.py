from rest_framework import serializers

from apps.clinical.models import (
    HealthcareServiceCategory,
    HealthcareService,
    FacilityHealthcareService,
)


class HealthcareServiceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = HealthcareServiceCategory
        fields = (
            "id", "code", "name", "description", "sort_order",
            "is_active", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class HealthcareServiceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(
        source="category.name", read_only=True
    )
    parent_name = serializers.CharField(
        source="parent.name", read_only=True, allow_null=True
    )

    class Meta:
        model = HealthcareService
        fields = (
            "id", "category", "category_name", "parent", "parent_name",
            "code", "name", "description", "care_settings",
            "applicable_facility_levels", "is_referral_destination",
            "sort_order", "is_active", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_care_settings(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Care settings must be a list.")

        if any(not isinstance(item, str) for item in value):
            raise serializers.ValidationError(
                "Each care setting must be a string."
            )

        allowed = {choice for choice, _ in HealthcareService.CareSetting.choices}
        invalid = set(value) - allowed
        if invalid:
            raise serializers.ValidationError(
                f"Unsupported care settings: {', '.join(sorted(invalid))}."
            )
        if "ALL" in value and len(value) > 1:
            raise serializers.ValidationError(
                "'ALL' cannot be combined with individual care settings."
            )
        return value

    def validate_applicable_facility_levels(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Facility levels must be a list.")

        if any(not isinstance(item, str) for item in value):
            raise serializers.ValidationError(
                "Each facility level must be a string."
            )

        allowed = {f"L{level}" for level in range(1, 7)}
        invalid = set(value) - allowed
        if invalid:
            raise serializers.ValidationError(
                f"Unsupported facility levels: {', '.join(sorted(invalid))}."
            )
        return value

    def validate(self, attrs):
        category = attrs.get(
            "category",
            getattr(self.instance, "category", None),
        )
        parent = attrs.get(
            "parent",
            getattr(self.instance, "parent", None),
        )

        if parent:
            if self.instance and parent.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"parent": "A service cannot be its own parent."}
                )

            if category and parent.category_id != category.pk:
                raise serializers.ValidationError(
                    {"parent": "Parent and child services must share a category."}
                )

            # Prevent a parent change from creating a hierarchy cycle.
            ancestor = parent
            visited = set()
            while ancestor:
                if self.instance and ancestor.pk == self.instance.pk:
                    raise serializers.ValidationError(
                        {"parent": "This parent would create a hierarchy cycle."}
                    )
                if ancestor.pk in visited:
                    raise serializers.ValidationError(
                        {"parent": "The selected parent has a circular hierarchy."}
                    )
                visited.add(ancestor.pk)
                ancestor = ancestor.parent

        return attrs


class FacilityHealthcareServiceSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(
        source="service.name", read_only=True
    )
    service_code = serializers.CharField(
        source="service.code", read_only=True
    )
    department_name = serializers.CharField(
        source="department.name", read_only=True, allow_null=True
    )
    facility = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = FacilityHealthcareService
        fields = (
            "id", "facility", "service", "service_name", "service_code",
            "department", "department_name", "local_display_name",
            "is_available", "accepts_referrals", "notes",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "facility", "created_at", "updated_at",
        )

    def validate_service(self, value):
        if not value.is_active:
            raise serializers.ValidationError(
                "Inactive global services cannot be configured."
            )
        return value

    def validate_department(self, value):
        if value is None:
            return value

        request = self.context.get("request")
        instance = self.instance
        facility_id = (
            instance.facility_id if instance
            else getattr(getattr(request, "user", None), "facility_id", None)
        )

        if not facility_id or value.facility_id != facility_id:
            raise serializers.ValidationError(
                "The department must belong to your facility."
            )
        return value

    def validate(self, attrs):
        service = attrs.get(
            "service",
            getattr(self.instance, "service", None),
        )
        if service and not service.is_active:
            raise serializers.ValidationError(
                {"service": "Inactive global services cannot be configured."}
            )

        if service and not service.category.is_active:
            raise serializers.ValidationError({
                "service": (
                    "Services in inactive categories cannot be configured."
                )
            })

        request = self.context.get("request")
        facility_id = (
            self.instance.facility_id
            if self.instance
            else getattr(getattr(request, "user", None), "facility_id", None)
        )

        if service and facility_id:
            duplicate = FacilityHealthcareService.objects.filter(
                facility_id=facility_id,
                service=service,
            )
            if self.instance:
                duplicate = duplicate.exclude(pk=self.instance.pk)

            if duplicate.exists():
                raise serializers.ValidationError({
                    "service": (
                        "This service is already configured for your facility."
                    )
                })

        return attrs
