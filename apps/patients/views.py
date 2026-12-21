from django.db import transaction
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated

from apps.core.models import AuditLog, UserAccessGrant
from apps.realtime.utils import send_dashboard_event

from .models import Patient, PatientFacilityRegistration
from .serializers import PatientSerializer


class PatientAccessGrantPermission(BasePermission):
    """Require explicit facility-specific patient access grants."""

    ACTIONS = {
        "list": "view",
        "retrieve": "view",
        "create": "create",
        "update": "update",
        "partial_update": "update",
        "discover": "discover",
    }

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if request.method == "OPTIONS":
            return True

        action = getattr(view, "action", None)
        facility_id = getattr(user, "facility_id", None)

        if action == "discover" and not facility_id:
            return False

        if user.is_superuser:
            return True

        # DELETE is intentionally disabled by http_method_names.
        # Let DRF return 405 rather than a misleading grant-related 403.
        if action == "destroy":
            return True

        if request.method == "HEAD":
            action = "list" if action == "list" else "retrieve"

        required_action = self.ACTIONS.get(action)
        facility_id = getattr(user, "facility_id", None)

        if not required_action or not facility_id:
            return False

        return UserAccessGrant.objects.filter(
            user=user,
            facility_id=facility_id,
            module="patients",
            action=required_action,
        ).exists()


class PatientViewSet(viewsets.ModelViewSet):
    queryset = Patient.objects.all().order_by("-created_at")
    serializer_class = PatientSerializer
    permission_classes = [IsAuthenticated, PatientAccessGrantPermission]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    throttle_scope = "patient_identity_discovery"

    def get_queryset(self):
        user = self.request.user
        facility_id = getattr(user, "facility_id", None)

        if not facility_id:
            return self.queryset.none()

        return self.queryset.filter(
            facility_registrations__facility_id=facility_id,
            facility_registrations__status=PatientFacilityRegistration.STATUS_ACTIVE,
        ).distinct()

    @action(
        detail=False,
        methods=["get"],
        url_path="discover",
        permission_classes=[IsAuthenticated, PatientAccessGrantPermission],
        throttle_classes=[ScopedRateThrottle],
    )
    def discover(self, request):
        user = request.user

        if not getattr(user, "facility_id", None):
            raise ValidationError({
                "facility": "Your user account must be assigned to a facility."
            })

        patient_numbers = request.query_params.getlist("patient_number")
        national_ids = request.query_params.getlist("national_id")
        purposes = request.query_params.getlist("purpose")
        explanations = request.query_params.getlist("purpose_explanation")

        if len(patient_numbers) > 1 or len(national_ids) > 1:
            raise ValidationError({
                "identifier": "Supply exactly one identifier value."
            })

        if bool(patient_numbers) == bool(national_ids):
            raise ValidationError({
                "identifier": (
                    "Supply exactly one of patient_number or national_id."
                )
            })

        if len(purposes) != 1:
            raise ValidationError({
                "purpose": "A single discovery purpose is required."
            })

        purpose = purposes[0].strip()
        allowed_purposes = {
            "continuity_of_care",
            "referral",
            "patient_requested",
            "other",
        }
        if purpose not in allowed_purposes:
            raise ValidationError({
                "purpose": "Select a valid patient identity discovery purpose."
            })

        if len(explanations) > 1:
            raise ValidationError({
                "purpose_explanation": "Supply at most one explanation."
            })

        explanation = explanations[0].strip() if explanations else ""
        if purpose == "other" and not explanation:
            raise ValidationError({
                "purpose_explanation": (
                    "An explanation is required when purpose is 'other'."
                )
            })
        if len(explanation) > 500:
            raise ValidationError({
                "purpose_explanation": "The explanation must not exceed 500 characters."
            })
        if purpose != "other" and explanation:
            raise ValidationError({
                "purpose_explanation": (
                    "An explanation is only accepted when purpose is 'other'."
                )
            })

        if patient_numbers:
            search_type = "patient_number"
            identifier = patient_numbers[0].strip()
            if not identifier or len(identifier) > 20:
                raise ValidationError({
                    "patient_number": "Supply a valid exact patient number."
                })
            patient = Patient.objects.filter(
                patient_number=identifier
            ).only(
                "id", "patient_number", "first_name", "middle_name",
                "last_name", "date_of_birth", "gender",
            ).first()
        else:
            search_type = "national_id"
            identifier = national_ids[0].strip()
            if not identifier or len(identifier) > 50:
                raise ValidationError({
                    "national_id": "Supply a valid exact national ID."
                })
            patient = Patient.objects.filter(
                national_id=identifier
            ).only(
                "id", "patient_number", "first_name", "middle_name",
                "last_name", "date_of_birth", "gender",
            ).first()

        results = []
        if patient is not None:
            results.append({
                "id": patient.id,
                "patient_number": patient.patient_number,
                "first_name": patient.first_name,
                "middle_name": patient.middle_name,
                "last_name": patient.last_name,
                "date_of_birth": patient.date_of_birth,
                "gender": patient.gender,
            })

        audit_metadata = {
            "purpose": purpose,
            "search_type": search_type,
            "result_count": len(results),
        }
        if purpose == "other":
            audit_metadata["purpose_explanation"] = explanation

        AuditLog.objects.create(
            facility_id=user.facility_id,
            user=user,
            action="patient_identity_discovery",
            model="Patient",
            object_id=None,
            metadata=audit_metadata,
        )

        return Response({"results": results})

    def perform_create(self, serializer):
        user = self.request.user

        if not user.facility_id:
            raise ValidationError({
                "facility": (
                    "Your user account must be assigned to a facility "
                    "before registering patients."
                )
            })

        with transaction.atomic():
            patient = serializer.save(created_by=user)
            PatientFacilityRegistration.objects.create(
                patient=patient,
                facility_id=user.facility_id,
                registered_by=user,
            )

        send_dashboard_event(
            "patient_registered",
            {
                "id": patient.id,
                "patient_number": patient.patient_number,
                "name": str(patient),
            },
        )

    def perform_update(self, serializer):
        patient = serializer.save()

        send_dashboard_event(
            "patient_updated",
            {
                "id": patient.id,
                "patient_number": patient.patient_number,
                "name": str(patient),
            },
        )


