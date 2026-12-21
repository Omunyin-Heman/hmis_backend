from datetime import date

from decimal import Decimal, InvalidOperation

from django.utils import timezone
from django.db import models, transaction

from rest_framework import serializers

from .models import (
    LabTest,
    LabOrder,
    LabOrderItem,
    Sample,
    LabResult,
    LabTestParameter,
    LabReferenceRange,
    LabTestTariff,
    LabAnalyzerTestMapping,
)


# ==========================================================
# LAB TEST
# ==========================================================

def _calculate_fractional_age_years(date_of_birth):
    """Calculate age in fractional years for reference-range matching."""
    if not date_of_birth:
        return None

    today = timezone.localdate()
    if date_of_birth > today:
        return None

    def anniversary(year):
        try:
            return date_of_birth.replace(year=year)
        except ValueError:
            # Keep the existing convention for February 29 birthdays.
            return date_of_birth.replace(year=year, month=3, day=1)

    this_year_birthday = anniversary(today.year)

    if today >= this_year_birthday:
        last_birthday = this_year_birthday
        next_birthday = anniversary(today.year + 1)
        completed_years = today.year - date_of_birth.year
    else:
        last_birthday = anniversary(today.year - 1)
        next_birthday = this_year_birthday
        completed_years = today.year - date_of_birth.year - 1

    days_since_birthday = (today - last_birthday).days
    days_in_age_year = (next_birthday - last_birthday).days

    return (
        Decimal(completed_years)
        + Decimal(days_since_birthday) / Decimal(days_in_age_year)
    )


def _normalize_lab_unit(value):
    """Normalize unit spelling and spacing; never convert units."""
    if value is None:
        return None
    value = " ".join(str(value).strip().lower().split())
    return value or None


class LabTestParameterSerializer(serializers.ModelSerializer):
    unit = serializers.SerializerMethodField()
    reference_range = serializers.SerializerMethodField()
    provisional_decision_limit = serializers.SerializerMethodField()

    class Meta:
        model = LabTestParameter
        fields = [
            "id",
            "name",
            "code",
            "result_type",
            "allowed_values",
            "unit",
            "display_order",
            "reference_range",
            "provisional_decision_limit",
        ]

    def _get_analyzer_parameter_mapping(self, obj):
        mappings = self.context.get("analyzer_parameter_mappings") or {}
        return mappings.get(obj.pk)

    @staticmethod
    def _is_approved_analyzer_mapping(mapping):
        if (
            mapping is None
            or not mapping.active
            or mapping.configuration_status != "approved"
        ):
            return False

        test_mapping = mapping.test_mapping
        analyzer = test_mapping.analyzer

        return (
            test_mapping.active
            and test_mapping.configuration_status == "approved"
            and analyzer.active
            and analyzer.status == "active"
            and analyzer.configuration_status == "approved"
        )

    def _scope_reference_ranges(self, obj, ranges):
        facility_id = self.context.get("facility_id")
        if not facility_id:
            return ranges.none()

        ranges = ranges.filter(
            facility_id=facility_id,
            is_active=True,
        )

        if not self.context.get("analyzer_mapping_required", False):
            return ranges.filter(analyzer_parameter_mapping__isnull=True)

        mapping = self._get_analyzer_parameter_mapping(obj)
        if (
            not self._is_approved_analyzer_mapping(mapping)
            or mapping.parameter_id != obj.pk
        ):
            return ranges.none()

        # A mapped order must use only its exact analyzer mapping.
        # Generic facility ranges are reserved for unassigned orders.
        return ranges.filter(
            analyzer_parameter_mapping_id=mapping.pk
        )

    def get_unit(self, obj):
        if self.context.get("analyzer_mapping_required", False):
            mapping = self._get_analyzer_parameter_mapping(obj)
            if not self._is_approved_analyzer_mapping(mapping):
                return None
            return mapping.analyzer_unit or obj.unit or None

        return obj.unit or None

    def get_provisional_decision_limit(self, obj):
        """Return an explicitly marked draft for display only."""
        patient = self.context.get("patient")
        facility_id = self.context.get("facility_id")

        if not patient or not patient.date_of_birth or not facility_id:
            return None

        age_years = _calculate_fractional_age_years(
            patient.date_of_birth
        )
        if age_years is None:
            return None

        unit = _normalize_lab_unit(self.get_unit(obj))
        if not unit:
            return None

        from django.db.models import Q

        ranges = LabReferenceRange.objects.filter(
            parameter=obj,
            facility_id=facility_id,
            is_active=True,
            is_approved=False,
            notes__startswith="PROVISIONAL_DISPLAY_ONLY:",
        )
        ranges = self._scope_reference_ranges(obj, ranges)

        ranges = ranges.filter(
            Q(min_age_years__isnull=True)
            | Q(min_age_years__lte=age_years)
        ).filter(
            Q(max_age_years__isnull=True)
            | Q(max_age_years__gte=age_years)
        )

        candidates = [
            item for item in ranges
            if _normalize_lab_unit(item.unit) == unit
        ]

        sex = patient.gender or "O"
        applicable = [item for item in candidates if item.sex == sex]
        if not applicable:
            applicable = [item for item in candidates if item.sex == "A"]
        if not applicable:
            return None

        applicable.sort(
            key=lambda item: (
                item.analyzer_parameter_mapping_id is None,
                item.min_age_years is None,
                item.max_age_years is None,
                item.pk,
            )
        )
        draft = applicable[0]

        return {
            "display_range": draft.display_range or None,
            "min_value": str(draft.min_value) if draft.min_value is not None else None,
            "max_value": str(draft.max_value) if draft.max_value is not None else None,
            "unit": draft.unit or obj.unit or None,
            "label": "PROVISIONAL - LAB REVIEW REQUIRED",
        }

    def get_reference_range(self, obj):
        patient = self.context.get("patient")
        facility_id = self.context.get("facility_id")

        if not patient or not patient.date_of_birth or not facility_id:
            return None

        age_years = _calculate_fractional_age_years(
            patient.date_of_birth
        )
        if age_years is None:
            return None

        unit = _normalize_lab_unit(self.get_unit(obj))
        if not unit:
            return None

        from django.db.models import Q

        ranges = LabReferenceRange.objects.filter(
            parameter=obj,
            facility_id=facility_id,
            is_active=True,
            is_approved=True,
        )
        if self.context.get("analyzer_mapping_required", False):
            mapping = self._get_analyzer_parameter_mapping(obj)
            if (
                not self._is_approved_analyzer_mapping(mapping)
                or mapping.parameter_id != obj.pk
            ):
                return None

            # Use the exact analyzer range first; allow a shared approved
            # facility range only as a fallback for this valid mapping.
            ranges = ranges.filter(
                Q(analyzer_parameter_mapping_id=mapping.pk)
                | Q(analyzer_parameter_mapping__isnull=True)
            )
        else:
            # Unassigned orders may use generic facility ranges only.
            ranges = ranges.filter(
                analyzer_parameter_mapping__isnull=True
            )

        ranges = ranges.filter(
            Q(min_age_years__isnull=True)
            | Q(min_age_years__lte=age_years)
        ).filter(
            Q(max_age_years__isnull=True)
            | Q(max_age_years__gte=age_years)
        )

        candidates = [
            item for item in ranges
            if _normalize_lab_unit(item.unit) == unit
        ]
        if not candidates:
            return None

        sex = patient.gender or "O"
        applicable = [item for item in candidates if item.sex == sex]
        if not applicable:
            applicable = [item for item in candidates if item.sex == "A"]
        if not applicable:
            return None

        # Prefer analyzer-specific ranges over generic facility ranges.
        applicable.sort(
            key=lambda item: (
                item.analyzer_parameter_mapping_id is None,
                item.min_age_years is None,
                item.max_age_years is None,
                item.pk,
            )
        )
        reference = applicable[0]

        return {
            "display_range": reference.display_range or None,
            "min_value": (
                str(reference.min_value)
                if reference.min_value is not None else None
            ),
            "max_value": (
                str(reference.max_value)
                if reference.max_value is not None else None
            ),
            "unit": reference.unit or None,
        }

class LabTestParameterManagementSerializer(serializers.ModelSerializer):
    """Management serializer kept separate from clinical result serialization."""

    test = serializers.PrimaryKeyRelatedField(
        queryset=LabTest.objects.filter(is_active=True)
    )

    test_name = serializers.CharField(source="test.name", read_only=True)

    class Meta:
        model = LabTestParameter
        fields = [
            "id",
            "test",
            "test_name",
            "name",
            "code",
            "unit",
            "display_order",
            "active",
            "required_for_verification",
            "result_type",
            "allowed_values",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        instance = self.instance
        test = attrs.get("test", instance.test if instance else None)
        name = attrs.get("name", instance.name if instance else "")
        code = attrs.get("code", instance.code if instance else "")
        active = attrs.get("active", instance.active if instance else True)

        if not isinstance(name, str) or not name.strip():
            raise serializers.ValidationError({
                "name": "Parameter name cannot be blank."
            })

        name = name.strip()
        code = code.strip() if isinstance(code, str) else code
        if "name" in attrs:
            attrs["name"] = name
        if "code" in attrs:
            attrs["code"] = code

        result_type = attrs.get(
            "result_type",
            instance.result_type if instance else "text",
        )
        allowed_values = attrs.get(
            "allowed_values",
            instance.allowed_values if instance else [],
        )

        if result_type not in {"text", "numeric", "qualitative", "choice"}:
            raise serializers.ValidationError({
                "result_type": "Choose text, numeric, qualitative, or choice."
            })

        if not isinstance(allowed_values, list):
            raise serializers.ValidationError({
                "allowed_values": "Provide a list of allowed text values."
            })

        normalized_values = []
        for item in allowed_values:
            if not isinstance(item, str) or not item.strip():
                raise serializers.ValidationError({
                    "allowed_values": "Every allowed value must be non-empty text."
                })
            normalized_values.append(item.strip())

        if len({item.casefold() for item in normalized_values}) != len(normalized_values):
            raise serializers.ValidationError({
                "allowed_values": "Allowed values must be unique, ignoring case."
            })

        if result_type in {"qualitative", "choice"}:
            if len(normalized_values) < 2:
                raise serializers.ValidationError({
                    "allowed_values": (
                        "Qualitative and choice parameters require at least "
                        "two distinct allowed values."
                    )
                })
        elif normalized_values:
            raise serializers.ValidationError({
                "allowed_values": (
                    "Allowed values are only supported for qualitative "
                    "or choice parameters."
                )
            })

        if "allowed_values" in attrs:
            attrs["allowed_values"] = normalized_values

        if active and test:
            duplicates = LabTestParameter.objects.filter(test=test, active=True)
            if instance:
                duplicates = duplicates.exclude(pk=instance.pk)
            if duplicates.filter(name__iexact=name).exists():
                raise serializers.ValidationError({
                    "name": "An active parameter with this name already exists for this test."
                })
            if code and duplicates.filter(code__iexact=code).exists():
                raise serializers.ValidationError({
                    "code": "An active parameter with this code already exists for this test."
                })
        return attrs


class LabReferenceRangeSerializer(serializers.ModelSerializer):
    parameter_name = serializers.CharField(
        source="parameter.name",
        read_only=True,
    )
    test_name = serializers.CharField(
        source="parameter.test.name",
        read_only=True,
    )
    analyzer_name = serializers.CharField(
        source="analyzer_parameter_mapping.test_mapping.analyzer.name",
        read_only=True,
        allow_null=True,
        required=False,
    )
    analyzer_parameter_code = serializers.CharField(
        source="analyzer_parameter_mapping.analyzer_parameter_code",
        read_only=True,
        allow_null=True,
        required=False,
    )

    class Meta:
        model = LabReferenceRange
        fields = "__all__"
        read_only_fields = [
            "id",
            "is_approved",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
            "facility",
        ]

    def validate(self, attrs):
        from .models import LabAnalyzerParameterMapping

        instance = self.instance

        parameter = attrs.get(
            "parameter",
            getattr(instance, "parameter", None),
        )

        mapping_was_supplied = "analyzer_parameter_mapping" in attrs
        mapping = attrs.get(
            "analyzer_parameter_mapping",
            getattr(instance, "analyzer_parameter_mapping", None),
        )

        request = self.context.get("request")
        user = getattr(request, "user", None)
        facility_id = getattr(user, "facility_id", None)

        if not facility_id:
            raise serializers.ValidationError({
                "facility": (
                    "Your user account must be assigned to a facility."
                )
            })

        # Facility ownership is assigned by the viewset, never trusted
        # from client input. Existing ranges cannot move between facilities.
        if (
            instance is not None
            and instance.facility_id != facility_id
        ):
            raise serializers.ValidationError({
                "facility": (
                    "A reference range cannot be moved to another facility."
                )
            })

        # Do not allow an analyzer-specific range to become generic merely
        # because a client submitted a null mapping during an update.
        if (
            instance is not None
            and instance.analyzer_parameter_mapping_id is not None
            and mapping_was_supplied
            and mapping is None
        ):
            raise serializers.ValidationError({
                "analyzer_parameter_mapping": (
                    "An analyzer-specific range cannot be converted into "
                    "a generic range. Create a separate generic range."
                )
            })

        # A null mapping on creation represents a facility-wide generic range.
        # Analyzer-specific ranges retain strict ownership and active checks.
        if mapping is not None:
            mapping = (
                LabAnalyzerParameterMapping.objects
                .select_related(
                    "parameter",
                    "test_mapping",
                    "test_mapping__test",
                    "test_mapping__analyzer",
                )
                .filter(pk=mapping.pk)
                .first()
            )

            if mapping is None:
                raise serializers.ValidationError({
                    "analyzer_parameter_mapping": (
                        "The selected analyzer parameter mapping does not exist."
                    )
                })

            analyzer = mapping.test_mapping.analyzer
            test_mapping = mapping.test_mapping

            if analyzer.facility_id != facility_id:
                raise serializers.ValidationError({
                    "analyzer_parameter_mapping": (
                        "The analyzer must belong to your facility."
                    )
                })

            if not (
                mapping.active
                and test_mapping.active
                and analyzer.active
                and analyzer.status == "active"
            ):
                raise serializers.ValidationError({
                    "analyzer_parameter_mapping": (
                        "Only active mappings on active analyzers can have "
                        "reference ranges configured."
                    )
                })

            if parameter is None or mapping.parameter_id != parameter.pk:
                raise serializers.ValidationError({
                    "analyzer_parameter_mapping": (
                        "The analyzer parameter mapping must match the "
                        "selected laboratory parameter."
                    )
                })

            if mapping.parameter.test_id != test_mapping.test_id:
                raise serializers.ValidationError({
                    "analyzer_parameter_mapping": (
                        "The analyzer mapping has an inconsistent test "
                        "and parameter configuration."
                    )
                })

        elif parameter is None:
            raise serializers.ValidationError({
                "parameter": "A laboratory parameter is required."
            })

        min_age = attrs.get(
            "min_age_years",
            getattr(instance, "min_age_years", None),
        )
        max_age = attrs.get(
            "max_age_years",
            getattr(instance, "max_age_years", None),
        )
        min_value = attrs.get(
            "min_value",
            getattr(instance, "min_value", None),
        )
        max_value = attrs.get(
            "max_value",
            getattr(instance, "max_value", None),
        )
        critical_low = attrs.get(
            "critical_low",
            getattr(instance, "critical_low", None),
        )
        critical_high = attrs.get(
            "critical_high",
            getattr(instance, "critical_high", None),
        )

        if min_age is not None and min_age < 0:
            raise serializers.ValidationError({
                "min_age_years": "Minimum age cannot be negative."
            })

        if max_age is not None and max_age < 0:
            raise serializers.ValidationError({
                "max_age_years": "Maximum age cannot be negative."
            })

        if (
            min_age is not None
            and max_age is not None
            and min_age > max_age
        ):
            raise serializers.ValidationError({
                "max_age_years": (
                    "Maximum age must be greater than or equal to "
                    "minimum age."
                )
            })

        if (
            min_value is not None
            and max_value is not None
            and min_value > max_value
        ):
            raise serializers.ValidationError({
                "max_value": (
                    "Maximum value must be greater than or equal to "
                    "minimum value."
                )
            })

        if critical_low is not None:
            if min_value is None:
                raise serializers.ValidationError({
                    "critical_low": (
                        "A numeric normal minimum is required when "
                        "configuring a critical-low threshold."
                    )
                })
            if critical_low >= min_value:
                raise serializers.ValidationError({
                    "critical_low": (
                        "Critical low must be strictly below the "
                        "normal minimum."
                    )
                })

        if critical_high is not None:
            if max_value is None:
                raise serializers.ValidationError({
                    "critical_high": (
                        "A numeric normal maximum is required when "
                        "configuring a critical-high threshold."
                    )
                })
            if critical_high <= max_value:
                raise serializers.ValidationError({
                    "critical_high": (
                        "Critical high must be strictly above the "
                        "normal maximum."
                    )
                })

        if (
            critical_low is not None
            and critical_high is not None
            and critical_low >= critical_high
        ):
            raise serializers.ValidationError({
                "critical_high": (
                    "Critical high must be greater than critical low."
                )
            })

        return attrs

class LabTestTariffSerializer(serializers.ModelSerializer):
    test_name = serializers.CharField(source="test.name", read_only=True)
    payer_category_display = serializers.CharField(
        source="get_payer_category_display",
        read_only=True,
    )
    provider_name = serializers.CharField(
        source="provider.name",
        read_only=True,
        allow_null=True,
    )
    plan_name = serializers.CharField(
        source="plan.name",
        read_only=True,
        allow_null=True,
    )
    facility = serializers.IntegerField(source="facility_id", read_only=True)

    test = serializers.PrimaryKeyRelatedField(
        queryset=LabTest.objects.filter(is_active=True)
    )
    provider = serializers.PrimaryKeyRelatedField(
        queryset=__import__(
            "apps.insurance.models",
            fromlist=["InsuranceProvider"],
        ).InsuranceProvider.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    plan = serializers.PrimaryKeyRelatedField(
        queryset=__import__(
            "apps.insurance.models",
            fromlist=["InsurancePlan"],
        ).InsurancePlan.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = LabTestTariff
        fields = [
            "id",
            "facility",
            "test",
            "test_name",
            "payer_category",
            "payer_category_display",
            "payer_name",
            "provider",
            "provider_name",
            "plan",
            "plan_name",
            "price",
            "effective_from",
            "effective_to",
            "is_active",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "facility",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        from rest_framework.exceptions import ValidationError
        from apps.insurance.models import InsuranceProvider, InsurancePlan

        instance = self.instance
        request = self.context.get("request")
        facility_id = getattr(
            getattr(request, "user", None),
            "facility_id",
            None,
        )

        effective_from = attrs.get(
            "effective_from",
            instance.effective_from if instance else None,
        )
        effective_to = attrs.get(
            "effective_to",
            instance.effective_to if instance else None,
        )

        if effective_to and effective_from and effective_to < effective_from:
            raise ValidationError({
                "effective_to": "End date cannot be earlier than start date."
            })

        test = attrs.get("test", instance.test if instance else None)
        payer_category = attrs.get(
            "payer_category",
            instance.payer_category if instance else None,
        )
        payer_name = attrs.get(
            "payer_name",
            instance.payer_name if instance else "",
        )
        provider = attrs.get(
            "provider",
            instance.provider if instance else None,
        )
        plan = attrs.get(
            "plan",
            instance.plan if instance else None,
        )
        is_active = attrs.get(
            "is_active",
            instance.is_active if instance else True,
        )

        # Exactly one payer mode must be selected.
        legacy_mode = bool(payer_category) and provider is None and plan is None
        dynamic_mode = (
            not payer_category
            and provider is not None
            and plan is not None
        )

        if not legacy_mode and not dynamic_mode:
            raise ValidationError({
                "payer": (
                    "Choose either a legacy payer category or both "
                    "an insurance provider and plan."
                )
            })

        if dynamic_mode:
            if not facility_id:
                raise ValidationError({
                    "provider": "A facility is required."
                })

            if (
                provider.facility_id != facility_id
                or not provider.is_active
            ):
                raise ValidationError({
                    "provider": "Select an active provider in your facility."
                })

            if (
                plan.facility_id != facility_id
                or not plan.is_active
            ):
                raise ValidationError({
                    "plan": "Select an active plan in your facility."
                })

            if plan.provider_id != provider.pk:
                raise ValidationError({
                    "plan": "The selected plan does not belong to this provider."
                })

            if payer_name:
                raise ValidationError({
                    "payer_name": (
                        "Do not supply payer_name for provider-plan tariffs."
                    )
                })

        if legacy_mode and (provider is not None or plan is not None):
            raise ValidationError({
                "payer": "Legacy and provider-plan payer modes cannot be mixed."
            })

        if (
            is_active
            and facility_id
            and test
            and effective_from
        ):
            overlapping = LabTestTariff.objects.filter(
                facility_id=facility_id,
                test=test,
                is_active=True,
            )

            if dynamic_mode:
                overlapping = overlapping.filter(
                    provider=provider,
                    plan=plan,
                    payer_category__isnull=True,
                )
            else:
                overlapping = overlapping.filter(
                    payer_category=payer_category,
                    payer_name__iexact=(payer_name or "").strip(),
                    provider__isnull=True,
                    plan__isnull=True,
                )

            if instance:
                overlapping = overlapping.exclude(pk=instance.pk)

            if effective_to is not None:
                overlapping = overlapping.filter(
                    effective_from__lte=effective_to
                )

            overlapping = overlapping.filter(
                models.Q(effective_to__isnull=True)
                | models.Q(effective_to__gte=effective_from)
            )

            if overlapping.exists():
                raise ValidationError({
                    "effective_from": (
                        "This active tariff overlaps another tariff for "
                        "the same facility, test, and payer. Use a "
                        "non-overlapping period or deactivate the "
                        "existing tariff."
                    )
                })

        return attrs


class LabTestSerializer(serializers.ModelSerializer):
    parameters = serializers.SerializerMethodField()

    class Meta:
        model = LabTest
        fields = "__all__"

    def validate_price(self, value):
        if value < 0:
            raise serializers.ValidationError(
                "Catalogue price cannot be negative."
            )
        return value

    def validate_is_active(self, value):
        if (
            self.instance is not None
            and not self.instance.is_active
            and value
        ):
            raise serializers.ValidationError(
                "A retired catalogue test cannot be reactivated through this endpoint."
            )
        return value

    def get_parameters(self, obj):
        parameters = obj.parameters.filter(
            active=True
        ).order_by(
            "display_order",
            "id",
        )

        analyzer_test_mapping = self.context.get("analyzer_test_mapping")
        analyzer_mapping_required = self.context.get(
            "analyzer_mapping_required",
            analyzer_test_mapping is not None,
        )

        parameter_mappings = {}

        if analyzer_mapping_required:
            # A mapped order must never fall back to the generic catalogue.
            if (
                analyzer_test_mapping is None
                or analyzer_test_mapping.test_id != obj.pk
            ):
                parameters = parameters.none()
            else:
                # Keep parameters historically associated with this exact
                # analyzer test mapping visible, even if a mapping was later
                # deactivated. Only active mappings supply analyzer values.
                supported_parameter_ids = (
                    analyzer_test_mapping.parameter_mappings.filter(
                        parameter__test_id=obj.pk,
                    ).values_list(
                        "parameter_id",
                        flat=True,
                    )
                )

                parameters = parameters.filter(
                    pk__in=supported_parameter_ids,
                )

                analyzer = analyzer_test_mapping.analyzer
                test_mapping_approved = (
                    analyzer_test_mapping.active
                    and analyzer_test_mapping.configuration_status == "approved"
                    and analyzer.active
                    and analyzer.status == "active"
                    and analyzer.configuration_status == "approved"
                )

                if test_mapping_approved:
                    parameter_mappings = {
                        mapping.parameter_id: mapping
                        for mapping in analyzer_test_mapping.parameter_mappings.filter(
                            active=True,
                            configuration_status="approved",
                            parameter__test_id=obj.pk,
                        ).select_related(
                            "parameter",
                            "test_mapping__analyzer",
                        )
                    }

        parameter_context = {
            **self.context,
            "analyzer_mapping_required": analyzer_mapping_required,
            "analyzer_parameter_mappings": parameter_mappings,
        }

        return LabTestParameterSerializer(
            parameters,
            many=True,
            context=parameter_context,
        ).data


# ==========================================================
# LAB ORDER ITEM
# ==========================================================

class LabOrderItemSerializer(serializers.ModelSerializer):
    test = serializers.PrimaryKeyRelatedField(
        queryset=LabTest.objects.filter(is_active=True)
    )
    analyzer_test_mapping = serializers.PrimaryKeyRelatedField(
        queryset=LabAnalyzerTestMapping.objects.select_related(
            "analyzer", "test"
        ),
        required=False,
        allow_null=True,
    )
    test_detail = LabTestSerializer(
        source="test",
        read_only=True,
    )

    def to_representation(self, instance):
        test_mapping = instance.analyzer_test_mapping

        # Reject a corrupt or cross-facility association for display purposes.
        order_facility_id = getattr(
            instance.order.encounter,
            "facility_id",
            None,
        )

        if (
            test_mapping is not None
            and (
                test_mapping.test_id != instance.test_id
                or test_mapping.analyzer.facility_id != order_facility_id
            )
        ):
            test_mapping = None

        self.fields["test_detail"].context.update({
            "patient": instance.order.patient,
            "analyzer_test_mapping": test_mapping,
            # Keep the mapped-order restriction even when its mapping is
            # invalid or inactive. Never turn it into a generic-range lookup.
            "analyzer_mapping_required": (
                instance.analyzer_test_mapping_id is not None
            ),
            "facility_id": order_facility_id,
        })

        return super().to_representation(instance)

    class Meta:
        model = LabOrderItem
        fields = [
            "id",
            "test",
            "test_detail",
            "analyzer_test_mapping",
            "quantity",
        ]


# ==========================================================
# SAMPLE
# ==========================================================

class SampleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Sample
        fields = "__all__"

    def create(self, validated_data):
        sample = super().create(validated_data)

        sample.order.status = "collected"
        sample.order.save()

        return sample


# ==========================================================
# LAB RESULT
# ==========================================================

class LabResultSerializer(serializers.ModelSerializer):
    verified_by_name = serializers.SerializerMethodField()
    parameter_results = serializers.SerializerMethodField()

    class Meta:
        model = LabResult
        fields = "__all__"
        read_only_fields = ("verified_by", "created_at")

    def validate_result_data(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Enter at least one laboratory result value before saving."
            )

        metadata_keys = {"test_type", "comments", "comment", "notes"}

        def has_value(item):
            if item is None:
                return False
            if isinstance(item, str):
                return bool(item.strip())
            if isinstance(item, dict):
                return any(has_value(v) for v in item.values())
            if isinstance(item, (list, tuple)):
                return any(has_value(v) for v in item)
            return True

        result_values = {
            str(key).strip().casefold(): item
            for key, item in value.items()
            if str(key).strip().casefold() not in metadata_keys
        }

        if not any(has_value(item) for item in result_values.values()):
            raise serializers.ValidationError(
                "Enter at least one actual laboratory result value."
            )

        order = getattr(self.instance, "order", None)

        if order is None:
            order_id = (
                self.initial_data.get("order")
                if hasattr(self, "initial_data")
                else None
            )
            if order_id:
                try:
                    order = LabOrder.objects.filter(pk=order_id).first()
                except (TypeError, ValueError):
                    order = None

        is_cbc = str(value.get("test_type", "")).strip().casefold() in {
            "cbc", "fbc", "full blood count", "complete blood count",
            "full haemogram", "full hemogram",
        }

        if order is None:
            return value

        order_items = list(
            order.items.select_related(
                "test",
                "analyzer_test_mapping__analyzer",
            ).all().order_by("id")
        )

        cbc_items = []
        for item in order_items:
            test = item.test
            code = (test.code or "").strip().casefold()
            name = (test.name or "").strip().casefold()

            item_is_cbc = (
                code in {"cbc", "fbc", "fhg"}
                or "complete blood count" in name
                or "full blood count" in name
                or "full haemogram" in name
                or "full hemogram" in name
                or " cbc" in f" {name}"
            )
            if item_is_cbc:
                cbc_items.append(item)

        is_cbc = is_cbc or bool(cbc_items)

        # Each entry contains only a parameter supported by this order item.
        # A mapped item never falls back to the global catalogue.
        allowed_parameters = []
        has_mapped_order_item = False

        encounter = getattr(order, "encounter", None)
        doctor = getattr(encounter, "doctor", None)

        if encounter is None:
            raise serializers.ValidationError(
                "The laboratory order must have an encounter."
            )

        if not encounter.facility_id:
            raise serializers.ValidationError(
                "The encounter must have an assigned facility."
            )

        if not encounter.doctor_id:
            raise serializers.ValidationError(
                "The encounter must have an assigned doctor."
            )

        if doctor.facility_id != encounter.facility_id:
            raise serializers.ValidationError(
                "The encounter doctor must belong to the encounter facility."
            )

        if order.patient_id != encounter.patient_id:
            raise serializers.ValidationError(
                "The laboratory order patient must match the encounter patient."
            )

        order_facility_id = encounter.facility_id

        for order_item in order_items:
            test = order_item.test
            test_mapping = order_item.analyzer_test_mapping

            if test_mapping is not None:
                has_mapped_order_item = True

                # Reject inactive, mismatched, or cross-facility mappings.
                if (
                    not test_mapping.active
                    or test_mapping.test_id != test.id
                    or order_facility_id is None
                    or test_mapping.analyzer.facility_id != order_facility_id
                    or not test_mapping.analyzer.active
                    or test_mapping.analyzer.status != "active"
                    or test_mapping.configuration_status != "approved"
                    or test_mapping.analyzer.configuration_status != "approved"
                ):
                    continue

                parameter_mappings = (
                    test_mapping.parameter_mappings.filter(
                        active=True,
                        configuration_status="approved",
                        parameter__test_id=test.id,
                        parameter__active=True,
                    ).select_related("parameter")
                )

                for parameter_mapping in parameter_mappings:
                    allowed_parameters.append(
                        (parameter_mapping.parameter, parameter_mapping)
                    )
            else:
                parameters = LabTestParameter.objects.filter(
                    test=test,
                    active=True,
                ).order_by("display_order", "id")

                for parameter in parameters:
                    allowed_parameters.append((parameter, None))

        accepted_keys = set()

        # Validate configured qualitative/choice values only against
        # parameters actually supported by the relevant order item.
        for parameter, parameter_mapping in allowed_parameters:
            parameter_keys = set()

            if parameter.name:
                parameter_keys.add(parameter.name.strip().casefold())
            if parameter.code:
                parameter_keys.add(parameter.code.strip().casefold())

            if parameter_mapping is not None:
                if parameter_mapping.analyzer_parameter_code:
                    parameter_keys.add(
                        parameter_mapping.analyzer_parameter_code.strip().casefold()
                    )
                if parameter_mapping.analyzer_parameter_name:
                    parameter_keys.add(
                        parameter_mapping.analyzer_parameter_name.strip().casefold()
                    )

            accepted_keys.update(key for key in parameter_keys if key)

            if parameter.result_type not in ("qualitative", "choice"):
                continue

            for result_key, result_value in result_values.items():
                if result_key not in parameter_keys or not has_value(result_value):
                    continue

                allowed_values = parameter.allowed_values
                if not isinstance(allowed_values, list):
                    allowed_values = []

                allowed_lookup = {
                    item.strip().casefold()
                    for item in allowed_values
                    if isinstance(item, str) and item.strip()
                }

                if (
                    not isinstance(result_value, str)
                    or result_value.strip().casefold() not in allowed_lookup
                ):
                    choices = ", ".join(str(item) for item in allowed_values)
                    raise serializers.ValidationError(
                        f"Invalid value for {parameter.name}. "
                        f"Choose one of: {choices}."
                    )

        # Legacy CBC aliases are retained only when CBC order items are
        # genuinely unassigned. They cannot bypass a mapped analyzer.
        cbc_items_are_unassigned = (
            bool(cbc_items)
            and all(
                item.analyzer_test_mapping_id is None
                for item in cbc_items
            )
        )

        if cbc_items_are_unassigned:
            cbc_aliases = {
                "hb": "hemoglobin",
                "hct": "hematocrit",
                "plt": "platelets",
                "neut": "neutrophils",
                "lymph": "lymphocytes",
                "mono": "monocytes",
                "eos": "eosinophils",
                "baso": "basophils",
            }
            for alias, parameter_name in cbc_aliases.items():
                accepted_keys.add(alias)
                accepted_keys.add(parameter_name)

        has_parameter_value = any(
            key in accepted_keys and has_value(item)
            for key, item in result_values.items()
        )

        must_match_parameter = (
            is_cbc
            or bool(allowed_parameters)
            or has_mapped_order_item
        )

        if order_items and must_match_parameter and not has_parameter_value:
            if is_cbc:
                error_message = (
                    "Enter at least one supported CBC/FBC parameter value "
                    "for this order."
                )
            else:
                error_message = (
                    "Enter at least one parameter value supported by "
                    "the assigned analyzer or configured generic test."
                )

            raise serializers.ValidationError(error_message)

        return value
    # ------------------------------------------------------
    # VERIFIED BY
    # ------------------------------------------------------

    def get_verified_by_name(self, obj):
        if obj.verified_by:
            return str(obj.verified_by)

        return None

    # ------------------------------------------------------
    # PATIENT AGE
    # ------------------------------------------------------

    def _calculate_age_years(self, date_of_birth):
        return _calculate_fractional_age_years(date_of_birth)

    # ------------------------------------------------------
    # FIND REFERENCE RANGE
    # ------------------------------------------------------

    def _get_provisional_decision_limit(
        self,
        parameter,
        patient,
        analyzer_parameter_mapping=None,
        mapped_order_item=False,
        facility_id=None,
        result_unit=None,
    ):
        """
        Return an explicitly marked, unapproved display-only draft.
        Never use this value for clinical flag calculation.
        """
        if (
            not patient
            or not patient.date_of_birth
            or not facility_id
        ):
            return None

        if mapped_order_item and (
            analyzer_parameter_mapping is None
            or not analyzer_parameter_mapping.active
            or analyzer_parameter_mapping.configuration_status != "approved"
            or analyzer_parameter_mapping.parameter_id != parameter.pk
        ):
            return None

        age_years = self._calculate_age_years(patient.date_of_birth)
        if age_years is None:
            return None

        unit = _normalize_lab_unit(result_unit)
        if not unit:
            return None

        from django.db.models import Q

        ranges = LabReferenceRange.objects.filter(
            parameter=parameter,
            facility_id=facility_id,
            is_active=True,
            is_approved=False,
            notes__startswith="PROVISIONAL_DISPLAY_ONLY:",
        )

        if mapped_order_item:
            ranges = ranges.filter(
                analyzer_parameter_mapping=analyzer_parameter_mapping
            )
        else:
            ranges = ranges.filter(
                analyzer_parameter_mapping__isnull=True
            )

        ranges = ranges.filter(
            Q(min_age_years__isnull=True)
            | Q(min_age_years__lte=age_years)
        ).filter(
            Q(max_age_years__isnull=True)
            | Q(max_age_years__gte=age_years)
        )

        candidates = [
            item for item in ranges
            if _normalize_lab_unit(item.unit) == unit
        ]

        sex = patient.gender or "O"
        applicable = [item for item in candidates if item.sex == sex]
        if not applicable:
            applicable = [item for item in candidates if item.sex == "A"]
        if not applicable:
            return None

        applicable.sort(
            key=lambda item: (
                item.min_age_years is None,
                item.max_age_years is None,
                item.pk,
            )
        )
        decision_limit = applicable[0]

        return {
            "display_range": decision_limit.display_range or None,
            "min_value": (
                str(decision_limit.min_value)
                if decision_limit.min_value is not None
                else None
            ),
            "max_value": (
                str(decision_limit.max_value)
                if decision_limit.max_value is not None
                else None
            ),
            "unit": decision_limit.unit or parameter.unit or None,
            "label": "PROVISIONAL - LAB REVIEW REQUIRED",
        }

    def _get_reference_range(
        self,
        parameter,
        patient,
        analyzer_parameter_mapping=None,
        mapped_order_item=False,
        facility_id=None,
        result_unit=None,
    ):
        if not patient or not patient.date_of_birth or not facility_id:
            return None

        if mapped_order_item and (
            analyzer_parameter_mapping is None
            or not analyzer_parameter_mapping.active
            or analyzer_parameter_mapping.parameter_id != parameter.pk
        ):
            return None

        age_years = self._calculate_age_years(patient.date_of_birth)
        if age_years is None:
            return None

        unit = _normalize_lab_unit(result_unit)
        if not unit:
            return None

        from django.db.models import Q

        ranges = LabReferenceRange.objects.filter(
            parameter=parameter,
            facility_id=facility_id,
            is_active=True,
            is_approved=True,
        )

        if mapped_order_item:
            ranges = ranges.filter(
                analyzer_parameter_mapping=analyzer_parameter_mapping
            )
        else:
            ranges = ranges.filter(analyzer_parameter_mapping__isnull=True)

        ranges = ranges.filter(
            Q(min_age_years__isnull=True)
            | Q(min_age_years__lte=age_years)
        ).filter(
            Q(max_age_years__isnull=True)
            | Q(max_age_years__gte=age_years)
        )

        candidates = [
            item for item in ranges
            if _normalize_lab_unit(item.unit) == unit
        ]
        if not candidates:
            return None

        sex = patient.gender or "O"
        applicable = [item for item in candidates if item.sex == sex]
        if not applicable:
            applicable = [item for item in candidates if item.sex == "A"]
        if not applicable:
            return None

        applicable.sort(
            key=lambda item: (
                item.analyzer_parameter_mapping_id is None,
                item.min_age_years is None,
                item.max_age_years is None,
                item.pk,
            )
        )
        return applicable[0]

    def _get_result_value(
        self,
        result_data,
        parameter,
        analyzer_parameter_mapping=None,
    ):
        if not result_data:
            return None

        possible_keys = []

        if analyzer_parameter_mapping is not None:
            possible_keys.extend([
                analyzer_parameter_mapping.analyzer_parameter_code,
                analyzer_parameter_mapping.analyzer_parameter_name,
            ])

        possible_keys.extend([
            parameter.code,
            parameter.code.lower(),
            parameter.name,
            parameter.name.lower(),
        ])

        aliases = {
            "HB": ["hemoglobin", "hb"],
            "WBC": ["wbc"],
            "RBC": ["rbc"],
            "HCT": ["hematocrit", "hct"],
            "MCV": ["mcv"],
            "MCH": ["mch"],
            "MCHC": ["mchc"],
            "PLT": ["platelets", "plt"],
            "NEUT": ["neutrophils", "neut"],
            "LYMPH": ["lymphocytes", "lymph"],
            "MONO": ["monocytes", "mono"],
            "EOS": ["eosinophils", "eos"],
            "BASO": ["basophils", "baso"],
        }

        possible_keys.extend(
            aliases.get(parameter.code.upper(), [])
        )

        for key in possible_keys:
            if not key or key not in result_data:
                continue

            value = result_data.get(key)

            if value is None:
                continue

            if isinstance(value, str) and not value.strip():
                continue

            return value

        normalized_data = {
            str(key).casefold(): value
            for key, value in result_data.items()
        }

        for key in possible_keys:
            if not key:
                continue

            value = normalized_data.get(str(key).casefold())

            if value is None:
                continue

            if isinstance(value, str) and not value.strip():
                continue

            return value

        return None

    # ------------------------------------------------------
    # FLAG
    # ------------------------------------------------------

    def _calculate_lipid_decision_flag(
        self,
        value,
        parameter_code,
        patient_gender,
    ):
        """
        Return provisional lipid decision categories for display only.
        This method does not create or approve reference intervals.
        """
        if value in [None, ""]:
            return None

        try:
            numeric_value = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return None

        if not numeric_value.is_finite():
            return None

        code = (parameter_code or "").upper()

        if code == "TOTAL_CHOLESTEROL":
            if numeric_value < Decimal("200"):
                return "DESIRABLE"
            if numeric_value < Decimal("240"):
                return "BORDERLINE HIGH"
            return "HIGH"

        if code == "TRIGLYCERIDES":
            if numeric_value < Decimal("150"):
                return "NORMAL"
            if numeric_value < Decimal("200"):
                return "BORDERLINE HIGH"
            if numeric_value < Decimal("500"):
                return "HIGH"
            return "VERY HIGH"

        if code == "HDL":
            gender = (patient_gender or "O").upper()
            low_threshold = (
                Decimal("50") if gender == "F" else Decimal("40")
            )
            if numeric_value < low_threshold:
                return "LOW"
            if numeric_value < Decimal("60"):
                return "BELOW FAVORABLE"
            return "FAVORABLE"

        if code == "LDL":
            if numeric_value < Decimal("100"):
                return "OPTIMAL"
            if numeric_value < Decimal("130"):
                return "NEAR OPTIMAL"
            if numeric_value < Decimal("160"):
                return "BORDERLINE HIGH"
            if numeric_value < Decimal("190"):
                return "HIGH"
            return "VERY HIGH"

        return None

    def _calculate_provisional_numeric_flag(self, value, provisional_limit):
        """
        Calculate a provisional numeric decision flag for any parameter.
        These limits remain unapproved and are not clinical reference intervals.
        """
        if value in [None, ""] or not provisional_limit:
            return "-"

        try:
            numeric_value = Decimal(str(value))
            minimum = (
                Decimal(str(provisional_limit["min_value"]))
                if provisional_limit.get("min_value") is not None
                else None
            )
            maximum = (
                Decimal(str(provisional_limit["max_value"]))
                if provisional_limit.get("max_value") is not None
                else None
            )
        except (InvalidOperation, ValueError, TypeError, KeyError):
            return "-"

        if not numeric_value.is_finite():
            return "-"

        if minimum is not None and numeric_value < minimum:
            return "LOW"

        if maximum is not None and numeric_value > maximum:
            return "HIGH"

        if minimum is not None or maximum is not None:
            return "NORMAL"

        return "-"

    def _calculate_flag(self, value, reference_range):
        if value in [None, ""] or not reference_range:
            return "-"

        try:
            numeric_value = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return "-"

        if not numeric_value.is_finite():
            return "-"

        critical_low = reference_range.critical_low
        critical_high = reference_range.critical_high

        if critical_low is not None and numeric_value <= critical_low:
            return "CRITICAL_LOW"

        if critical_high is not None and numeric_value >= critical_high:
            return "CRITICAL_HIGH"

        if (
            reference_range.min_value is not None
            and numeric_value < reference_range.min_value
        ):
            return "LOW"

        if (
            reference_range.max_value is not None
            and numeric_value > reference_range.max_value
        ):
            return "HIGH"

        return "NORMAL"

    def get_parameter_results(self, obj):
        order = obj.order

        if not order:
            return []

        patient = order.patient
        result_data = obj.result_data or {}
        output = []

        order_facility_id = getattr(
            order.encounter,
            "facility_id",
            None,
        )

        order_items = order.items.select_related(
            "test",
            "analyzer_test_mapping",
            "analyzer_test_mapping__analyzer",
        ).all().order_by("id")

        for order_item in order_items:
            test = order_item.test
            test_mapping = order_item.analyzer_test_mapping
            mapped_order_item = test_mapping is not None

            valid_mapping_association = (
                test_mapping is not None
                and test_mapping.test_id == test.id
                and test_mapping.analyzer.facility_id == order_facility_id
            )

            valid_test_mapping = (
                test_mapping
                if (
                    valid_mapping_association
                    and test_mapping.active
                    and test_mapping.analyzer.active
                    and test_mapping.analyzer.status == "active"
                    and test_mapping.configuration_status == "approved"
                    and test_mapping.analyzer.configuration_status == "approved"
                )
                else None
            )

            parameters = LabTestParameter.objects.filter(
                test=test,
                active=True,
            )

            if mapped_order_item:
                if not valid_mapping_association:
                    # A corrupt or cross-facility mapping must not expose
                    # generic catalogue parameters or ranges.
                    parameters = parameters.none()
                else:
                    # Preserve historically associated parameters even if
                    # their mapping was later deactivated. Such rows will
                    # have no active analyzer mapping, unit or range.
                    supported_parameter_ids = (
                        test_mapping.parameter_mappings.filter(
                            parameter__test_id=test.id,
                        ).values_list(
                            "parameter_id",
                            flat=True,
                        )
                    )
                    parameters = parameters.filter(
                        pk__in=supported_parameter_ids,
                    )

            parameters = parameters.order_by("display_order", "id")

            for parameter in parameters:
                # Retain the historical analyzer code solely to retrieve
                # an already-recorded value. It does not authorize the
                # mapping to supply units, ranges, or clinical flags.
                historical_parameter_mapping = None
                if valid_mapping_association:
                    historical_parameter_mapping = (
                        test_mapping.parameter_mappings.filter(
                            parameter=parameter,
                        ).first()
                    )

                analyzer_parameter_mapping = None
                if valid_test_mapping is not None:
                    analyzer_parameter_mapping = (
                        valid_test_mapping.parameter_mappings.filter(
                            parameter=parameter,
                            active=True,
                            configuration_status="approved",
                        ).first()
                    )

                value = self._get_result_value(
                    result_data,
                    parameter,
                    analyzer_parameter_mapping or historical_parameter_mapping,
                )

                result_unit = (
                    analyzer_parameter_mapping.analyzer_unit
                    if (
                        analyzer_parameter_mapping
                        and analyzer_parameter_mapping.analyzer_unit
                    )
                    else parameter.unit
                )

                reference_range = self._get_reference_range(
                    parameter,
                    patient,
                    analyzer_parameter_mapping,
                    mapped_order_item,
                    facility_id=order_facility_id,
                    result_unit=result_unit,
                )

                provisional_decision_limit = (
                    self._get_provisional_decision_limit(
                        parameter,
                        patient,
                        analyzer_parameter_mapping,
                        mapped_order_item,
                        facility_id=order_facility_id,
                        result_unit=result_unit,
                    )
                )

                provisional_flag = self._calculate_provisional_numeric_flag(
                    value,
                    provisional_decision_limit,
                )

                result_flag = self._calculate_flag(
                    value,
                    reference_range,
                )

                output.append({
                    "order_item_id": order_item.id,
                    "analyzer_test_mapping_id": (
                        test_mapping.id if test_mapping else None
                    ),
                    "analyzer_parameter_mapping_id": (
                        analyzer_parameter_mapping.id
                        if analyzer_parameter_mapping else None
                    ),
                    "analyzer_parameter_code": (
                        analyzer_parameter_mapping.analyzer_parameter_code
                        if analyzer_parameter_mapping else None
                    ),
                    "parameter_id": parameter.id,
                    "parameter_name": parameter.name,
                    "code": parameter.code,
                    "input_value": value,
                    "unit": result_unit,
                    "normal_range": (
                        reference_range.display_range
                        if reference_range else None
                    ),
                    "provisional_decision_limit": provisional_decision_limit,
                    "min_value": (
                        str(reference_range.min_value)
                        if (
                            reference_range
                            and reference_range.min_value is not None
                        )
                        else None
                    ),
                    "max_value": (
                        str(reference_range.max_value)
                        if (
                            reference_range
                            and reference_range.max_value is not None
                        )
                        else None
                    ),
                    "flag": result_flag,
                    "provisional_flag": provisional_flag,
                })

        return output



# ==========================================================
# LAB ORDER
# ==========================================================

class LabOrderSerializer(serializers.ModelSerializer):
    items = LabOrderItemSerializer(
        many=True,
        required=False,
    )

    laboratory_result = LabResultSerializer(
        source="laboratory_lab_result",
        read_only=True,
    )

    patient_details = serializers.SerializerMethodField()
    requesting_doctor_name = serializers.SerializerMethodField()

    class Meta:
        model = LabOrder
        fields = "__all__"

        read_only_fields = [
            "patient",
            "ordered_by",
            "created_at",
        ]

    # ------------------------------------------------------
    # PATIENT DETAILS
    # ------------------------------------------------------

    def get_patient_details(self, obj):
        from apps.patients.serializers import PatientSerializer

        if not obj.patient:
            return None

        return PatientSerializer(
            obj.patient
        ).data

    # ------------------------------------------------------
    # ------------------------------------------------------
    # REQUESTING DOCTOR
    # ------------------------------------------------------

    def get_requesting_doctor_name(self, obj):
        doctor = getattr(obj.encounter, 'doctor', None)
        if not doctor:
            return None

        full_name = f'{doctor.first_name} {doctor.last_name}'.strip()
        return full_name or doctor.email

    
    def validate(self, attrs):
        if self.instance is not None:
            if "status" in self.initial_data:
                raise serializers.ValidationError({
                    "status": (
                        "Order status must be changed through the "
                        "laboratory workflow actions."
                    )
                })

            if (
                "items" in self.initial_data
                and self.instance.status != "pending"
            ):
                raise serializers.ValidationError({
                    "items": (
                        "Requested tests can only be amended while the "
                        "laboratory order is pending."
                    )
                })

            if (
                "encounter" in attrs
                and attrs["encounter"].pk != self.instance.encounter_id
            ):
                raise serializers.ValidationError({
                    "encounter": (
                        "An existing laboratory order cannot be moved "
                        "to another encounter."
                    )
                })

        encounter = attrs.get("encounter")
        if encounter is None and self.instance is not None:
            encounter = self.instance.encounter

        if encounter is None:
            raise serializers.ValidationError({
                "encounter": "A valid encounter is required."
            })

        if not encounter.facility_id:
            raise serializers.ValidationError({
                "encounter": (
                    "The encounter must have an assigned facility "
                    "before laboratory operations can proceed."
                )
            })

        if not encounter.doctor_id:
            raise serializers.ValidationError({
                "encounter": "The encounter must have an assigned doctor."
            })

        if encounter.doctor.facility_id != encounter.facility_id:
            raise serializers.ValidationError({
                "encounter": (
                    "The encounter doctor must belong to the encounter facility."
                )
            })

        if (
            self.instance is not None
            and self.instance.patient_id != encounter.patient_id
        ):
            raise serializers.ValidationError({
                "encounter": (
                    "The order patient must match the encounter patient."
                )
            })

        facility_id = encounter.facility_id

        # Analyzer mappings are optional for backward compatibility.
        # When supplied, they must match the encounter facility and test.
        items = attrs.get("items")

        if items is not None:
            for index, item in enumerate(items):
                mapping = item.get("analyzer_test_mapping")

                if mapping is None:
                    continue

                mapping = (
                    LabAnalyzerTestMapping.objects.select_related(
                        "analyzer", "test"
                    ).filter(pk=mapping.pk).first()
                )

                errors = {}

                if mapping is None:
                    errors["analyzer_test_mapping"] = (
                        "The selected analyzer test mapping does not exist."
                    )
                else:
                    analyzer = mapping.analyzer

                    if analyzer.facility_id != facility_id:
                        errors["analyzer_test_mapping"] = (
                            "The analyzer mapping must belong to the order's facility."
                        )
                    elif (
                        not mapping.active
                        or not analyzer.active
                        or analyzer.status != "active"
                        or mapping.configuration_status != "approved"
                        or analyzer.configuration_status != "approved"
                    ):
                        errors["analyzer_test_mapping"] = (
                            "The analyzer and its test mapping must both be "
                            "active and approved before use."
                        )
                    elif mapping.test_id != item["test"].pk:
                        errors["analyzer_test_mapping"] = (
                            "The analyzer mapping must correspond to the selected test."
                        )

                if errors:
                    raise serializers.ValidationError({
                        "items": {index: errors}
                    })

        return attrs

    # CREATE
    # ------------------------------------------------------

    @transaction.atomic
    def create(self, validated_data):
        items_data = validated_data.pop(
            "items",
            [],
        )

        encounter = validated_data.get("encounter")
        doctor = getattr(encounter, "doctor", None)
        facility_id = getattr(doctor, "facility_id", None)

        # Resolve analyser mappings independently for each new order item.
        # Only a single active analyser/test mapping at the encounter doctor's
        # facility is assigned automatically. Never guess between analysers.
        for index, item in enumerate(items_data):
            if item.get("analyzer_test_mapping") is not None:
                # Explicit mappings have already passed facility, test and
                # active-status validation in validate().
                continue

            if facility_id is None:
                continue

            eligible_mappings = list(
                LabAnalyzerTestMapping.objects.filter(
                    test_id=item["test"].pk,
                    analyzer__facility_id=facility_id,
                    active=True,
                    configuration_status="approved",
                    analyzer__active=True,
                    analyzer__status="active",
                    analyzer__configuration_status="approved",
                )
                .select_related("analyzer", "test")
                .order_by("id")[:2]
            )

            if len(eligible_mappings) > 1:
                raise serializers.ValidationError({
                    "items": {
                        index: {
                            "analyzer_test_mapping": (
                                "Multiple active analysers are configured "
                                "for this test at the encounter facility. "
                                "An explicit analyser selection is required."
                            )
                        }
                    }
                })

            if len(eligible_mappings) == 1:
                item["analyzer_test_mapping"] = eligible_mappings[0]

        order = LabOrder.objects.create(
            **validated_data
        )

        for item in items_data:
            LabOrderItem.objects.create(
                order=order,
                **item
            )

        return order

    # ------------------------------------------------------
    # UPDATE
    # ------------------------------------------------------

    @transaction.atomic
    def update(self, instance, validated_data):
        items_data = validated_data.pop(
            "items",
            None,
        )

        for attr, value in validated_data.items():
            setattr(
                instance,
                attr,
                value,
            )

        instance.save()

        if items_data is not None:
            instance.items.all().delete()

            for item in items_data:
                LabOrderItem.objects.create(
                    order=instance,
                    **item
                )

        return instance



# ==========================================================
# LABORATORY REAGENT STOCK REQUEST
# ==========================================================

import uuid

from .models import LabReagentRequest
from apps.supply_chain.models import InventoryItem, StoreLocation


class LabReagentRequestSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="item.name", read_only=True)
    item_unit = serializers.CharField(source="item.unit", read_only=True)
    destination_location_name = serializers.CharField(
        source="destination_location.name",
        read_only=True,
    )

    class Meta:
        model = LabReagentRequest
        fields = [
            "id",
            "request_no",
            "facility",
            "item",
            "item_name",
            "item_unit",
            "quantity",
            "destination_location",
            "destination_location_name",
            "requested_by",
            "status",
            "notes",
            "reviewed_by",
            "reviewed_at",
            "decision_note",
            "fulfilled_by",
            "fulfilled_at",
            "transfer",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "request_no",
            "facility",
            "requested_by",
            "status",
            "reviewed_by",
            "reviewed_at",
            "decision_note",
            "fulfilled_by",
            "fulfilled_at",
            "transfer",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        facility_id = getattr(user, "facility_id", None)

        if not getattr(user, "is_authenticated", False):
            raise serializers.ValidationError(
                "Authentication is required to request laboratory stock."
            )

        if not facility_id:
            raise serializers.ValidationError(
                "Your user account must be assigned to a facility."
            )

        item = attrs.get(
            "item",
            getattr(self.instance, "item", None),
        )
        destination = attrs.get(
            "destination_location",
            getattr(self.instance, "destination_location", None),
        )

        if item is not None:
            if item.facility_id != facility_id:
                raise serializers.ValidationError({
                    "item": "The selected inventory item is outside your facility."
                })

            if item.category != InventoryItem.Category.REAGENT:
                raise serializers.ValidationError({
                    "item": "Only inventory items categorised as reagents may be requested here."
                })

        if destination is not None:
            if destination.facility_id != facility_id:
                raise serializers.ValidationError({
                    "destination_location": (
                        "The destination must belong to your facility."
                    )
                })

            if not destination.is_active:
                raise serializers.ValidationError({
                    "destination_location": "The destination location is inactive."
                })

            if destination.location_type != StoreLocation.LocationType.LABORATORY:
                raise serializers.ValidationError({
                    "destination_location": (
                        "The destination must be a laboratory store location."
                    )
                })

        if self.instance is not None:
            raise serializers.ValidationError(
                "Reagent requests cannot be edited after submission. "
                "Use the review and fulfilment actions."
            )

        return attrs

    @transaction.atomic
    
    @transaction.atomic
    def create(self, validated_data):
        items_data = validated_data.pop(
            "items",
            [],
        )

        encounter = validated_data.get("encounter")
        facility_id = getattr(encounter, "facility_id", None)

        if encounter is None or facility_id is None:
            raise serializers.ValidationError({
                "encounter": (
                    "A valid encounter with an assigned facility is required."
                )
            })

        # The encounter is authoritative for both patient and facility.
        validated_data["patient"] = encounter.patient

        # Resolve analyzer mappings independently for each new order item.
        # Only a single active analyzer/test mapping at the encounter
        # facility is assigned automatically. Never guess between analyzers.
        for index, item in enumerate(items_data):
            if item.get("analyzer_test_mapping") is not None:
                # Explicit mappings have already passed facility, test and
                # active-status validation in validate().
                continue

            eligible_mappings = list(
                LabAnalyzerTestMapping.objects.filter(
                    test_id=item["test"].pk,
                    analyzer__facility_id=facility_id,
                    active=True,
                    configuration_status="approved",
                    analyzer__active=True,
                    analyzer__status="active",
                    analyzer__configuration_status="approved",
                )
                .select_related("analyzer", "test")
                .order_by("id")[:2]
            )

            if len(eligible_mappings) > 1:
                raise serializers.ValidationError({
                    "items": {
                        index: {
                            "analyzer_test_mapping": (
                                "Multiple active analyzers are configured "
                                "for this test at the encounter facility. "
                                "An explicit analyzer selection is required."
                            )
                        }
                    }
                })

            if len(eligible_mappings) == 1:
                item["analyzer_test_mapping"] = eligible_mappings[0]

        order = LabOrder.objects.create(
            **validated_data
        )

        for item in items_data:
            LabOrderItem.objects.create(
                order=order,
                **item
            )

        return order



# ==========================================================
# ANALYZER CONFIGURATION SERIALIZERS
# ==========================================================

from .models import (
    LabAnalyzer,
    LabAnalyzerTestMapping,
    LabAnalyzerParameterMapping,
)


class LabAnalyzerSerializer(serializers.ModelSerializer):

    class Meta:
        model = LabAnalyzer
        fields = "__all__"
        read_only_fields = (
            "id",
            "facility",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
            "configuration_status",
            "verified_by",
            "verified_at",
            "approved_by",
            "approved_at",
        )

    def validate(self, attrs):
        if self.instance is not None:
            if "status" in self.initial_data:
                raise serializers.ValidationError({
                    "status": (
                        "Order status must be changed through the "
                        "laboratory workflow actions."
                    )
                })

            if (
                "items" in self.initial_data
                and self.instance.status != "pending"
            ):
                raise serializers.ValidationError({
                    "items": (
                        "Requested tests can only be amended while the "
                        "laboratory order is pending."
                    )
                })

            if (
                "encounter" in attrs
                and attrs["encounter"].pk != self.instance.encounter_id
            ):
                raise serializers.ValidationError({
                    "encounter": (
                        "An existing laboratory order cannot be moved "
                        "to another encounter."
                    )
                })

        encounter = attrs.get("encounter")
        if encounter is None and self.instance is not None:
            encounter = self.instance.encounter

        if encounter is None:
            raise serializers.ValidationError({
                "encounter": "A valid encounter is required."
            })

        if not encounter.facility_id:
            raise serializers.ValidationError({
                "encounter": (
                    "The encounter must have an assigned facility "
                    "before laboratory operations can proceed."
                )
            })

        if not encounter.doctor_id:
            raise serializers.ValidationError({
                "encounter": "The encounter must have an assigned doctor."
            })

        if encounter.doctor.facility_id != encounter.facility_id:
            raise serializers.ValidationError({
                "encounter": (
                    "The encounter doctor must belong to the encounter facility."
                )
            })

        facility_id = encounter.facility_id

        # Analyzer mappings are optional for backward compatibility.
        # When supplied, they must match the encounter facility and test.
        items = attrs.get("items")
        if items is not None:
            for index, item in enumerate(items):
                mapping = item.get("analyzer_test_mapping")
                if mapping is None:
                    continue

                mapping = (
                    LabAnalyzerTestMapping.objects.select_related(
                        "analyzer", "test"
                    ).filter(pk=mapping.pk).first()
                )
                errors = {}

                if mapping is None:
                    errors["analyzer_test_mapping"] = (
                        "The selected analyzer test mapping does not exist."
                    )
                else:
                    analyzer = mapping.analyzer

                    if analyzer.facility_id != facility_id:
                        errors["analyzer_test_mapping"] = (
                            "The analyzer mapping must belong to the order's facility."
                        )
                    elif (
                        not mapping.active
                        or not analyzer.active
                        or analyzer.status != "active"
                        or mapping.configuration_status != "approved"
                        or analyzer.configuration_status != "approved"
                    ):
                        errors["analyzer_test_mapping"] = (
                            "The analyzer and its test mapping must both be "
                            "active and approved before use."
                        )
                    elif mapping.test_id != item["test"].pk:
                        errors["analyzer_test_mapping"] = (
                            "The analyzer mapping must correspond to the selected test."
                        )

                if errors:
                    raise serializers.ValidationError({
                        "items": {index: errors}
                    })

        return attrs


class LabAnalyzerTestMappingSerializer(serializers.ModelSerializer):

    class Meta:
        model = LabAnalyzerTestMapping
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "configuration_status", "verified_by", "verified_at", "approved_by", "approved_at")

    def validate(self, attrs):
        analyzer = attrs.get(
            "analyzer",
            getattr(self.instance, "analyzer", None),
        )
        test = attrs.get(
            "test",
            getattr(self.instance, "test", None),
        )

        request = self.context.get("request")
        facility_id = getattr(
            getattr(request, "user", None),
            "facility_id",
            None,
        )

        if not facility_id:
            raise serializers.ValidationError(
                "Your user account must be assigned to a facility."
            )

        if analyzer is None or analyzer.facility_id != facility_id:
            raise serializers.ValidationError({
                "analyzer": "The analyzer must belong to your facility."
            })

        if test is None or not test.is_active:
            raise serializers.ValidationError({
                "test": "Select an active laboratory catalogue test."
            })

        return attrs


class LabAnalyzerParameterMappingSerializer(serializers.ModelSerializer):

    class Meta:
        model = LabAnalyzerParameterMapping
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at", "configuration_status", "verified_by", "verified_at", "approved_by", "approved_at")

    def validate(self, attrs):
        test_mapping = attrs.get(
            "test_mapping",
            getattr(self.instance, "test_mapping", None),
        )
        parameter = attrs.get(
            "parameter",
            getattr(self.instance, "parameter", None),
        )

        request = self.context.get("request")
        facility_id = getattr(
            getattr(request, "user", None),
            "facility_id",
            None,
        )

        if not facility_id:
            raise serializers.ValidationError(
                "Your user account must be assigned to a facility."
            )

        if (
            test_mapping is None
            or test_mapping.analyzer.facility_id != facility_id
        ):
            raise serializers.ValidationError({
                "test_mapping": "The analyzer mapping must belong to your facility."
            })

        if parameter is None:
            raise serializers.ValidationError({
                "parameter": "A laboratory parameter is required."
            })

        if parameter.test_id != test_mapping.test_id:
            raise serializers.ValidationError({
                "parameter": (
                    "The selected parameter does not belong to the "
                    "laboratory test configured in this analyzer mapping."
                )
            })

        if not parameter.active:
            raise serializers.ValidationError({
                "parameter": "Inactive parameters cannot be mapped."
            })

        return attrs
