from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.clinical.models import (
    DischargePlan,
    DischargeBarrier,
    DischargeChecklist,
    MedicationReconciliation,
    MedicationChange,
)

from apps.clinical.serializers import (
    DischargePlanSerializer,
    DischargeBarrierSerializer,
    DischargeChecklistSerializer,
    MedicationReconciliationSerializer,
    MedicationChangeSerializer,
)

from apps.clinical.api.ward_views import (
    GrantProtectedModelViewSet,
    _facility_queryset,
    _require_grant,
)

from apps.clinical.services.discharge import DEFAULT_CHECKLIST

from apps.core.models import AuditLog


def _audit_discharge(request, admission, action_name, model_name, object_id, metadata=None):
    AuditLog.objects.create(
        facility_id=admission.encounter.facility_id,
        user=request.user,
        action=action_name,
        model=model_name,
        object_id=str(object_id),
        metadata=metadata or {},
    )


def _ensure_plan_editable(plan):
    if plan.status in ("READY", "DISCHARGED", "CANCELLED"):
        raise ValidationError(
            "This discharge plan is no longer editable."
        )


class DischargePlanViewSet(GrantProtectedModelViewSet):
    serializer_class = DischargePlanSerializer
    permission_module = "clinical_discharge"

    def get_queryset(self):
        queryset = DischargePlan.objects.select_related(
            "admission",
            "admission__encounter",
            "created_by",
            "approved_by",
        ).all().order_by("-created_at")

        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    @transaction.atomic
    def perform_create(self, serializer):
        plan = serializer.save(created_by=self.request.user)

        from apps.clinical.services.discharge import (
            create_default_discharge_checklist,
        )

        create_default_discharge_checklist(plan)

        MedicationReconciliation.objects.get_or_create(
            admission=plan.admission,
        )

        _audit_discharge(
            self.request,
            plan.admission,
            "discharge_plan_created",
            "DischargePlan",
            plan.pk,
        )

    @transaction.atomic
    def perform_update(self, serializer):
        instance = serializer.instance

        plan = (
            DischargePlan.objects
            .select_for_update()
            .select_related("admission")
            .get(pk=instance.pk)
        )

        _ensure_plan_editable(plan)

        updated_plan = serializer.save()

        _audit_discharge(
            self.request,
            updated_plan.admission,
            "discharge_plan_updated",
            "DischargePlan",
            updated_plan.pk,
        )
    @action(detail=True, methods=["post"], url_path="mark-ready")
    @transaction.atomic
    def mark_ready(self, request, pk=None):
        _require_grant(request, "clinical_discharge", "update")

        plan = get_object_or_404(
            self.get_queryset().select_for_update(of=("self",)),
            pk=pk,
        )

        if plan.status != "PLANNED":
            raise ValidationError(
                "Only a planned discharge can be marked ready."
            )

        required_items = [
            item for item in DEFAULT_CHECKLIST
            if plan.transport_required or item != "Transport arranged"
        ]

        checklist_rows = list(
            DischargeChecklist.objects.filter(
                plan=plan,
                item__in=required_items,
            ).values("item", "completed")
        )

        existing_items = {row["item"] for row in checklist_rows}
        missing_items = [
            item for item in required_items
            if item not in existing_items
        ]
        incomplete_items = [
            row["item"] for row in checklist_rows
            if not row["completed"]
        ]

        if missing_items or incomplete_items:
            raise ValidationError({
                "checklist": {
                    "message": "Every required discharge checklist item must exist and be completed.",
                    "missing_items": missing_items,
                    "incomplete_items": incomplete_items,
                }
            })
        unresolved_barriers = list(
            DischargeBarrier.objects.filter(
                plan=plan,
                resolved=False,
            ).values_list("description", flat=True)
        )

        if unresolved_barriers:
            raise ValidationError({
                "barriers": {
                    "message": "Resolve all discharge barriers before approval.",
                    "unresolved": unresolved_barriers,
                }
            })

        reconciliation = (
            MedicationReconciliation.objects
            .filter(admission=plan.admission)
            .first()
        )

        if reconciliation is None or reconciliation.status != "APPROVED":
            raise ValidationError({
                "medication_reconciliation":
                    "Medication reconciliation must be completed and approved."
            })

        plan.status = "READY"
        plan.approved_by = request.user
        plan.save(
            update_fields=["status", "approved_by", "updated_at"]
        )

        _audit_discharge(
            request,
            plan.admission,
            "discharge_plan_ready",
            "DischargePlan",
            plan.pk,
            {
                "status": "READY",
                "approved_by": request.user.pk,
            },
        )

        return Response(
            self.get_serializer(plan).data,
            status=status.HTTP_200_OK,
        )


class DischargeBarrierViewSet(GrantProtectedModelViewSet):
    serializer_class = DischargeBarrierSerializer
    permission_module = "clinical_discharge"

    def get_queryset(self):
        queryset = DischargeBarrier.objects.select_related(
            "plan",
            "plan__admission",
            "plan__admission__encounter",
        ).all().order_by("-created_at")

        return _facility_queryset(
            queryset,
            self.request,
            relation="plan__admission__encounter__",
        )

    @transaction.atomic
    def perform_create(self, serializer):
        barrier = serializer.save()
        plan = (
            DischargePlan.objects.select_for_update()
            .get(pk=barrier.plan_id)
        )
        _ensure_plan_editable(plan)

        _audit_discharge(
            self.request,
            plan.admission,
            "discharge_barrier_created",
            "DischargeBarrier",
            barrier.pk,
        )

    @transaction.atomic
    def perform_update(self, serializer):
        instance = self.get_object()
        plan = (
            DischargePlan.objects.select_for_update()
            .get(pk=instance.plan_id)
        )
        _ensure_plan_editable(plan)

        barrier = serializer.save(
            resolved_at=(
                timezone.now()
                if serializer.validated_data.get(
                    "resolved",
                    instance.resolved,
                )
                else None
            )
        )

        _audit_discharge(
            self.request,
            plan.admission,
            "discharge_barrier_updated",
            "DischargeBarrier",
            barrier.pk,
            {"resolved": barrier.resolved},
        )


class DischargeChecklistViewSet(GrantProtectedModelViewSet):
    serializer_class = DischargeChecklistSerializer
    permission_module = "clinical_discharge"

    def get_queryset(self):
        queryset = DischargeChecklist.objects.select_related(
            "plan",
            "plan__admission",
            "plan__admission__encounter",
        ).all().order_by("-id")

        return _facility_queryset(
            queryset,
            self.request,
            relation="plan__admission__encounter__",
        )

    @transaction.atomic
    def perform_create(self, serializer):
        checklist = serializer.save()
        plan = (
            DischargePlan.objects.select_for_update()
            .get(pk=checklist.plan_id)
        )
        _ensure_plan_editable(plan)

        _audit_discharge(
            self.request,
            plan.admission,
            "discharge_checklist_created",
            "DischargeChecklist",
            checklist.pk,
        )

    @transaction.atomic
    def perform_update(self, serializer):
        instance = self.get_object()
        plan = (
            DischargePlan.objects.select_for_update()
            .get(pk=instance.plan_id)
        )
        _ensure_plan_editable(plan)

        completed = serializer.validated_data.get(
            "completed",
            instance.completed,
        )

        checklist = serializer.save(
            completed_by=self.request.user if completed else None,
            completed_at=timezone.now() if completed else None,
        )

        _audit_discharge(
            self.request,
            plan.admission,
            "discharge_checklist_updated",
            "DischargeChecklist",
            checklist.pk,
            {"completed": checklist.completed},
        )


def _lock_editable_plan_for_admission(admission_id):
    plan = (
        DischargePlan.objects
        .select_for_update()
        .filter(admission_id=admission_id)
        .first()
    )
    if plan:
        _ensure_plan_editable(plan)
    return plan


class MedicationReconciliationViewSet(GrantProtectedModelViewSet):
    serializer_class = MedicationReconciliationSerializer
    permission_module = "clinical_discharge"

    def get_queryset(self):
        queryset = MedicationReconciliation.objects.select_related(
            "admission",
            "admission__encounter",
            "completed_by",
            "approved_by",
        ).all().order_by("-created_at")

        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    def _lock_reconciliation(self, pk):
        # Read through the facility-scoped queryset before acquiring locks.
        snapshot = self.get_queryset().get(pk=pk)

        # Lock order: discharge plan first, reconciliation second.
        _lock_editable_plan_for_admission(snapshot.admission_id)

        return MedicationReconciliation.objects.select_for_update().get(
            pk=snapshot.pk
        )

    @transaction.atomic
    def perform_create(self, serializer):
        admission = serializer.validated_data["admission"]

        # Prevent creation while an associated plan is no longer editable.
        _lock_editable_plan_for_admission(admission.pk)

        reconciliation = serializer.save()
        _audit_discharge(
            self.request,
            reconciliation.admission,
            "medication_reconciliation_created",
            "MedicationReconciliation",
            reconciliation.pk,
        )

    @transaction.atomic
    def perform_update(self, serializer):
        reconciliation = self._lock_reconciliation(
            serializer.instance.pk
        )

        if reconciliation.status != "PENDING":
            raise ValidationError(
                "Only a pending medication reconciliation can be edited."
            )

        serializer.instance = reconciliation
        reconciliation = serializer.save()

        _audit_discharge(
            self.request,
            reconciliation.admission,
            "medication_reconciliation_updated",
            "MedicationReconciliation",
            reconciliation.pk,
        )

    @action(detail=True, methods=["post"], url_path="complete")
    @transaction.atomic
    def complete(self, request, pk=None):
        _require_grant(request, "clinical_discharge", "update")

        reconciliation = self._lock_reconciliation(pk)

        if reconciliation.status != "PENDING":
            raise ValidationError(
                "Only a pending reconciliation can be completed."
            )

        reconciliation.status = "COMPLETED"
        reconciliation.completed_by = request.user
        reconciliation.completed_at = timezone.now()
        reconciliation.save(
            update_fields=[
                "status",
                "completed_by",
                "completed_at",
            ]
        )

        _audit_discharge(
            request,
            reconciliation.admission,
            "medication_reconciliation_completed",
            "MedicationReconciliation",
            reconciliation.pk,
        )

        return Response(
            self.get_serializer(reconciliation).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="approve")
    @transaction.atomic
    def approve(self, request, pk=None):
        _require_grant(request, "clinical_discharge", "update")

        reconciliation = self._lock_reconciliation(pk)

        if reconciliation.status != "COMPLETED":
            raise ValidationError(
                "Only a completed reconciliation can be approved."
            )

        reconciliation.status = "APPROVED"
        reconciliation.approved_by = request.user
        reconciliation.approved_at = timezone.now()
        reconciliation.save(
            update_fields=[
                "status",
                "approved_by",
                "approved_at",
            ]
        )

        _audit_discharge(
            request,
            reconciliation.admission,
            "medication_reconciliation_approved",
            "MedicationReconciliation",
            reconciliation.pk,
        )

        return Response(
            self.get_serializer(reconciliation).data,
            status=status.HTTP_200_OK,
        )


class MedicationChangeViewSet(GrantProtectedModelViewSet):
    serializer_class = MedicationChangeSerializer
    permission_module = "clinical_discharge"

    def get_queryset(self):
        queryset = MedicationChange.objects.select_related(
            "reconciliation",
            "reconciliation__admission",
            "reconciliation__admission__encounter",
        ).all().order_by("-id")

        return _facility_queryset(
            queryset,
            self.request,
            relation="reconciliation__admission__encounter__",
        )

    def _lock_editable_reconciliation(self, reconciliation_id):
        snapshot = MedicationReconciliation.objects.select_related(
            "admission"
        ).get(pk=reconciliation_id)

        # Lock order is the same as reconciliation and mark-ready operations.
        _lock_editable_plan_for_admission(snapshot.admission_id)

        reconciliation = (
            MedicationReconciliation.objects.select_for_update()
            .get(pk=snapshot.pk)
        )

        if reconciliation.status != "PENDING":
            raise ValidationError(
                "Medication changes cannot be edited after reconciliation is completed."
            )

        return reconciliation

    @transaction.atomic
    def perform_create(self, serializer):
        submitted_reconciliation = serializer.validated_data["reconciliation"]

        reconciliation = self._lock_editable_reconciliation(
            submitted_reconciliation.pk
        )

        change = serializer.save(reconciliation=reconciliation)

        _audit_discharge(
            self.request,
            reconciliation.admission,
            "discharge_medication_change_created",
            "MedicationChange",
            change.pk,
        )

    @transaction.atomic
    def perform_update(self, serializer):
        instance = self.get_object()

        reconciliation = self._lock_editable_reconciliation(
            instance.reconciliation_id
        )

        change = serializer.save()

        _audit_discharge(
            self.request,
            reconciliation.admission,
            "discharge_medication_change_updated",
            "MedicationChange",
            change.pk,
        )

