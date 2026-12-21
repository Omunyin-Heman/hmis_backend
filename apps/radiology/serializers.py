from rest_framework import serializers

from .models import (
    RadiologyStudyType,
    RadiologyOrder,
    RadiologyImage,
    RadiologyReport,
)


# ==========================================================
# STUDY TYPES
# ==========================================================

class RadiologyStudyTypeSerializer(serializers.ModelSerializer):

    class Meta:
        model = RadiologyStudyType
        fields = "__all__"


# ==========================================================
# RADIOLOGY IMAGE
# ==========================================================

class RadiologyImageSerializer(serializers.ModelSerializer):

    class Meta:
        model = RadiologyImage
        fields = "__all__"

    def validate(self, attrs):
        order = attrs.get("order", self.instance.order if self.instance else None)

        if order is None or order.encounter is None:
            raise serializers.ValidationError({
                "order": "A radiology order linked to an encounter is required."
            })

        if order.encounter.facility_id is None:
            raise serializers.ValidationError({
                "order": "The order's encounter must belong to a facility."
            })

        request = self.context.get("request")
        if request and not request.user.is_superuser:
            user_facility_id = getattr(request.user, "facility_id", None)
            if not user_facility_id or order.encounter.facility_id != user_facility_id:
                raise serializers.ValidationError({
                    "order": "You may only use radiology orders from your facility."
                })

        return attrs


# ==========================================================
# RADIOLOGY REPORT
# ==========================================================

class RadiologyReportSerializer(serializers.ModelSerializer):

    radiologist_name = serializers.SerializerMethodField()

    class Meta:
        model = RadiologyReport
        fields = "__all__"
        read_only_fields = [
            "radiologist",
            "reported_at",
            "verified_at",
            "radiologist_name",
        ]

    def get_radiologist_name(self, obj):
        if obj.radiologist:
            return obj.radiologist.get_full_name() or obj.radiologist.username
        return None

    def validate(self, attrs):
        order = attrs.get("order", self.instance.order if self.instance else None)

        if order is None or order.encounter is None:
            raise serializers.ValidationError({
                "order": "A radiology order linked to an encounter is required."
            })

        if order.encounter.facility_id is None:
            raise serializers.ValidationError({
                "order": "The order's encounter must belong to a facility."
            })

        request = self.context.get("request")
        if request and not request.user.is_superuser:
            user_facility_id = getattr(request.user, "facility_id", None)
            if not user_facility_id or order.encounter.facility_id != user_facility_id:
                raise serializers.ValidationError({
                    "order": "You may only use radiology orders from your facility."
                })

        return attrs


# ==========================================================
# RADIOLOGY ORDER
# ==========================================================

class RadiologyOrderSerializer(serializers.ModelSerializer):

    patient_name = serializers.SerializerMethodField()
    patient_date_of_birth = serializers.DateField(
        source="patient.date_of_birth",
        read_only=True,
    )
    patient_gender = serializers.CharField(
        source="patient.gender",
        read_only=True,
    )

    study_name = serializers.CharField(
        source="study_type.name",
        read_only=True,
    )

    report = RadiologyReportSerializer(
        read_only=True,
    )

    images = RadiologyImageSerializer(
        many=True,
        read_only=True,
    )

    class Meta:
        model = RadiologyOrder
        fields = "__all__"

    def validate(self, attrs):
        patient = attrs.get("patient", self.instance.patient if self.instance else None)
        encounter = attrs.get("encounter", self.instance.encounter if self.instance else None)

        if encounter is None:
            raise serializers.ValidationError({"encounter": "A facility-linked encounter is required."})

        if encounter.facility_id is None:
            raise serializers.ValidationError({"encounter": "The encounter must belong to a facility."})

        if patient is None or encounter.patient_id != patient.pk:
            raise serializers.ValidationError({"patient": "The patient must match the selected encounter."})

        request = self.context.get("request")
        if request and not request.user.is_superuser:
            user_facility_id = getattr(request.user, "facility_id", None)
            if not user_facility_id or encounter.facility_id != user_facility_id:
                raise serializers.ValidationError({"encounter": "You may only use encounters from your facility."})

        return attrs

    def get_patient_name(self, obj):
        return str(obj.patient)
