from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import (
    MethodNotAllowed,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clinical.models import Admission, Bed, BedAssignment
from apps.clinical.serializers import AdmissionSerializer
from apps.clinical.services.admission import (
    assign_bed_to_admission,
    confirm_bed_placement,
)
from apps.core.models import AuditLog, UserAccessGrant
from django.db.models import Prefetch


class AdmissionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Facility-scoped admission queue and controlled lifecycle actions.

    General create/update/delete are deliberately disabled. Admission
    requests and lifecycle transitions use their dedicated endpoints.
    """

    serializer_class = AdmissionSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = (
            Admission.objects
            .select_related(
                "encounter",
                "encounter__patient",
                "encounter__facility",
                "encounter__doctor",
                "room",
                "room__ward",
                "admission_diagnosis",
                "requested_by",
                "reviewed_by",
            )
            .prefetch_related(
                Prefetch(
                    "bed_assignments",
                    queryset=(
                        BedAssignment.objects
                        .filter(is_active=True)
                        .select_related(
                            "bed",
                            "bed__room",
                            "bed__room__ward",
                            "placed_by",
                        )
                        .order_by("-assigned_at")
                    ),
                    to_attr="active_bed_assignments",
                )
            )
        )

        user = self.request.user

        if user.is_superuser:
            return queryset

        facility_id = getattr(user, "facility_id", None)
        if not facility_id:
            return queryset.none()

        return queryset.filter(encounter__facility_id=facility_id)

    def _require_grant(self, facility_id, action_name):
        user = self.request.user

        if user.is_superuser:
            return

        if not facility_id or user.facility_id != facility_id:
            raise PermissionDenied(
                "You may only access admissions at your assigned facility."
            )

        allowed = UserAccessGrant.objects.filter(
            facility_id=facility_id,
            user_id=user.pk,
            module="clinical_admissions",
            action=action_name,
        ).exists()

        if not allowed:
            raise PermissionDenied(
                f"You do not have the clinical_admissions.{action_name} permission."
            )

    def list(self, request, *args, **kwargs):
        self._require_grant(
            getattr(request.user, "facility_id", None),
            "view",
        )
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        admission = self.get_object()
        self._require_grant(
            admission.encounter.facility_id,
            "view",
        )
        serializer = self.get_serializer(admission)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        raise MethodNotAllowed("POST")

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

    @action(detail=True, methods=["post"], url_path="review")
    @transaction.atomic
    def review(self, request, pk=None):
        admission = self.get_object()
        facility_id = admission.encounter.facility_id

        self._require_grant(facility_id, "review")

        admission = (
            Admission.objects
            .select_for_update()
            .select_related("encounter")
            .get(pk=admission.pk)
        )

        if not admission.is_active or admission.status != "REQUESTED":
            raise ValidationError({
                "status": "Only active requested admissions may be reviewed."
            })

        decision = request.data.get("decision")
        if not isinstance(decision, str):
            raise ValidationError({
                "decision": "Select APPROVE or REJECT."
            })

        decision = decision.strip().upper()
        if decision not in ("APPROVE", "REJECT"):
            raise ValidationError({
                "decision": "Select APPROVE or REJECT."
            })

        review_notes = request.data.get("review_notes", "")
        if not isinstance(review_notes, str):
            raise ValidationError({
                "review_notes": "Review notes must be text."
            })

        review_notes = review_notes.strip()

        if decision == "REJECT" and not review_notes:
            raise ValidationError({
                "review_notes": "A reason is required when rejecting an admission."
            })

        admission.status = (
            "APPROVED" if decision == "APPROVE" else "REJECTED"
        )
        admission.reviewed_by = request.user
        admission.reviewed_at = timezone.now()
        admission.review_notes = review_notes
        admission.save(update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_notes",
        ])

        AuditLog.objects.create(
            facility_id=facility_id,
            user=request.user,
            action=(
                "admission_approved"
                if decision == "APPROVE"
                else "admission_rejected"
            ),
            model="Admission",
            object_id=str(admission.pk),
            metadata={
                "encounter_id": admission.encounter_id,
                "decision": decision,
                "status": admission.status,
            },
        )

        return Response({
            "admission_id": admission.pk,
            "status": admission.status,
            "reviewed_by": request.user.pk,
            "reviewed_at": admission.reviewed_at,
            "review_notes": admission.review_notes,
        })

    @action(detail=True, methods=["post"], url_path="allocate-bed")
    @transaction.atomic
    def allocate_bed(self, request, pk=None):
        admission = self.get_object()
        facility_id = admission.encounter.facility_id

        self._require_grant(facility_id, "allocate_bed")

        bed_id = request.data.get("bed")
        if bed_id in (None, ""):
            raise ValidationError({
                "bed": "A destination bed ID is required."
            })

        try:
            bed_id = int(bed_id)
            if bed_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise ValidationError({
                "bed": "Bed ID must be a positive integer."
            })

        bed = get_object_or_404(
            Bed.objects.select_related("room__ward"),
            pk=bed_id,
        )

        if (
            bed.room_id is None
            or bed.room.ward_id is None
            or bed.room.ward.facility_id != facility_id
        ):
            raise ValidationError({
                "bed": "The destination bed must belong to the admission facility."
            })

        try:
            assignment = assign_bed_to_admission(
                admission=admission,
                bed=bed,
                assigned_by=request.user,
            )
        except ValueError as exc:
            raise ValidationError({"bed": str(exc)})

        AuditLog.objects.create(
            facility_id=facility_id,
            user=request.user,
            action="admission_bed_allocated",
            model="Admission",
            object_id=str(admission.pk),
            metadata={
                "encounter_id": admission.encounter_id,
                "assignment_id": assignment.pk,
                "bed_id": bed.pk,
                "status": "ALLOCATED",
            },
        )

        return Response({
            "admission_id": admission.pk,
            "assignment": assignment.pk,
            "bed_id": bed.pk,
            "status": "ALLOCATED",
            "placement_confirmation_pending": True,
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="confirm-placement")
    @transaction.atomic
    def confirm_placement(self, request, pk=None):
        admission = self.get_object()
        facility_id = admission.encounter.facility_id

        self._require_grant(facility_id, "confirm_placement")

        try:
            assignment = confirm_bed_placement(
                admission=admission,
                confirmed_by=request.user,
            )
        except ValueError as exc:
            raise ValidationError({"placement": str(exc)})

        assignment = (
            BedAssignment.objects
            .select_related("bed__room__ward")
            .get(pk=assignment.pk)
        )

        AuditLog.objects.create(
            facility_id=facility_id,
            user=request.user,
            action="admission_placement_confirmed",
            model="Admission",
            object_id=str(admission.pk),
            metadata={
                "encounter_id": admission.encounter_id,
                "assignment_id": assignment.pk,
                "bed_id": assignment.bed_id,
                "status": "PLACED",
            },
        )

        return Response({
            "admission_id": admission.pk,
            "assignment": assignment.pk,
            "bed_id": assignment.bed_id,
            "room_id": assignment.bed.room_id,
            "ward_id": assignment.bed.room.ward_id,
            "status": "PLACED",
            "confirmed_by": request.user.pk,
            "placed_at": assignment.placed_at,
        }, status=status.HTTP_200_OK)

