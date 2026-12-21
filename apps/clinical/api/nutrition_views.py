from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.models import AuditLog

from apps.clinical.models import (
    Admission,
    BedAssignment,
    NutritionAssessment,
    NutritionDiagnosis,
    NutritionIntervention,
    NutritionMonitoring,
    DietOrder,
    KitchenProduction,
    MealTicket,
    MealIntake,
)

from apps.clinical.serializers import (
    NutritionAssessmentSerializer,
    NutritionDiagnosisSerializer,
    NutritionInterventionSerializer,
    NutritionMonitoringSerializer,
    DietOrderSerializer,
    KitchenProductionSerializer,
    MealTicketSerializer,
    MealIntakeSerializer,
)

from apps.clinical.services import emit_event
from apps.clinical.api.ward_views import (
    GrantProtectedModelViewSet,
    _facility_queryset,
    _require_grant,
)


class NutritionAssessmentViewSet(GrantProtectedModelViewSet):
    serializer_class = NutritionAssessmentSerializer
    permission_module = "clinical_nutrition"

    def get_queryset(self):
        queryset = NutritionAssessment.objects.select_related(
            "admission",
            "dietitian",
            "admission__encounter",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    def perform_create(self, serializer):
        assessment = serializer.save(dietitian=self.request.user)

        emit_event(
            "nutrition_assessment_created",
            {
                "admission": assessment.admission.id,
                "bmi": assessment.bmi,
            },
        )


class NutritionDiagnosisViewSet(GrantProtectedModelViewSet):
    serializer_class = NutritionDiagnosisSerializer
    permission_module = "clinical_nutrition"

    def get_queryset(self):
        queryset = NutritionDiagnosis.objects.select_related(
            "assessment",
            "assessment__admission",
            "assessment__admission__encounter",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation="assessment__admission__encounter__",
        )

    def perform_create(self, serializer):
        diagnosis = serializer.save()

        emit_event(
            "nutrition_diagnosis_created",
            {
                "assessment": diagnosis.assessment.id,
                "problem": diagnosis.nutrition_problem,
            },
        )


class NutritionInterventionViewSet(GrantProtectedModelViewSet):
    serializer_class = NutritionInterventionSerializer
    permission_module = "clinical_nutrition"

    def get_queryset(self):
        queryset = NutritionIntervention.objects.select_related(
            "diagnosis",
            "diagnosis__assessment",
            "diagnosis__assessment__admission",
            "diagnosis__assessment__admission__encounter",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation=(
                "diagnosis__assessment__admission__encounter__"
            ),
        )

    def perform_create(self, serializer):
        intervention = serializer.save()

        emit_event(
            "nutrition_intervention_created",
            {
                "diagnosis": intervention.diagnosis.id,
                "diet": intervention.diet_order,
            },
        )


class NutritionMonitoringViewSet(GrantProtectedModelViewSet):
    serializer_class = NutritionMonitoringSerializer
    permission_module = "clinical_nutrition"

    def get_queryset(self):
        queryset = NutritionMonitoring.objects.select_related(
            "intervention",
            "intervention__diagnosis",
            "intervention__diagnosis__assessment",
            "intervention__diagnosis__assessment__admission",
            "intervention__diagnosis__assessment__admission__encounter",
        )
        return _facility_queryset(
            queryset,
            self.request,
            relation=(
                "intervention__diagnosis__assessment__"
                "admission__encounter__"
            ),
        )

    def perform_create(self, serializer):
        monitoring = serializer.save()

        emit_event(
            "nutrition_monitoring_created",
            {
                "intervention": monitoring.intervention.id,
                "weight": monitoring.weight,
            },
        )


class DietOrderViewSet(GrantProtectedModelViewSet):
    serializer_class = DietOrderSerializer
    permission_module = "clinical_nutrition"

    def perform_create(self, serializer):
        serializer.save(ordered_by=self.request.user)

    def get_queryset(self):
        queryset = DietOrder.objects.select_related(
            "admission",
            "admission__encounter",
            "intervention",
            "ordered_by",
        ).order_by("-created_at")

        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )


class KitchenProductionViewSet(GrantProtectedModelViewSet):
    serializer_class = KitchenProductionSerializer
    permission_module = "clinical_kitchen"

    def perform_create(self, serializer):
        serializer.save(generated_by=self.request.user)

    def get_queryset(self):
        queryset = KitchenProduction.objects.select_related(
            "generated_by",
        ).order_by("-meal_date", "-generated_at")

        return _facility_queryset(
            queryset,
            self.request,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="generate-tickets",
    )
    @transaction.atomic
    def generate_tickets(self, request, pk=None):
        _require_grant(request, "clinical_kitchen", "create")

        production = self.get_object()

        # Serialize concurrent generation requests for this production.
        production = KitchenProduction.objects.select_for_update().get(
            pk=production.pk
        )

        if not production.facility_id:
            return Response(
                {"detail": "Kitchen production must belong to a facility."},
                status=400,
            )

        diet_orders = (
            DietOrder.objects.filter(
                status="ACTIVE",
                admission__status="PLACED",
                admission__is_active=True,
                admission__encounter__facility_id=production.facility_id,
            )
            .select_related(
                "admission",
                "admission__encounter",
                "admission__encounter__patient",
            )
            .order_by("admission_id", "id")
        )

        created_ids = []
        skipped = {
            "no_confirmed_bed": 0,
            "ambiguous_bed": 0,
            "invalid_location": 0,
            "already_exists": 0,
        }

        for diet_order in diet_orders:
            admission = diet_order.admission

            assignments = list(
                BedAssignment.objects.filter(
                    admission_id=admission.pk,
                    is_active=True,
                    placed_at__isnull=False,
                    released_at__isnull=True,
                )
                .select_related("bed__room__ward")
                .order_by("-placed_at", "-assigned_at")
            )

            if not assignments:
                skipped["no_confirmed_bed"] += 1
                continue

            if len(assignments) != 1:
                skipped["ambiguous_bed"] += 1
                continue

            assignment = assignments[0]
            bed = assignment.bed
            room = bed.room if bed else None
            ward = room.ward if room else None

            if (
                not bed
                or not room
                or not ward
                or ward.facility_id != production.facility_id
            ):
                skipped["invalid_location"] += 1
                continue

            already_exists = MealTicket.objects.filter(
                production=production,
                admission=admission,
                diet_order=diet_order,
            ).exists()

            if already_exists:
                skipped["already_exists"] += 1
                continue

            ticket = MealTicket.objects.create(
                production=production,
                admission=admission,
                diet_order=diet_order,
                ward=ward,
                room=room,
                bed=bed,
                status="PENDING",
            )

            created_ids.append(ticket.pk)

            AuditLog.objects.create(
                facility_id=production.facility_id,
                user=request.user,
                action="meal_ticket_created",
                model="MealTicket",
                object_id=str(ticket.pk),
                metadata={
                    "admission_id": admission.pk,
                    "production_id": production.pk,
                    "diet_order_id": diet_order.pk,
                    "status": ticket.status,
                    "source": "kitchen_production_generation",
                },
            )

        AuditLog.objects.create(
            facility_id=production.facility_id,
            user=request.user,
            action="meal_tickets_generated",
            model="KitchenProduction",
            object_id=str(production.pk),
            metadata={
                "created_count": len(created_ids),
                "created_ticket_ids": created_ids,
                "skipped": skipped,
                "meal_date": production.meal_date.isoformat(),
                "meal_time": production.meal_time,
            },
        )

        return Response(
            {
                "production_id": production.pk,
                "created_count": len(created_ids),
                "created_ticket_ids": created_ids,
                "skipped": skipped,
            },
            status=200,
        )


class MealTicketViewSet(GrantProtectedModelViewSet):
    serializer_class = MealTicketSerializer
    permission_module = "clinical_kitchen"
    view_permission_modules = ("clinical_kitchen", "clinical_nursing")

    def get_queryset(self):
        queryset = MealTicket.objects.select_related(
            "production",
            "admission",
            "admission__encounter",
            "admission__encounter__patient",
            "diet_order",
            "ward",
            "room",
            "bed",
        ).order_by("-production__meal_date")

        return _facility_queryset(
            queryset,
            self.request,
            relation="admission__encounter__",
        )

    def perform_create(self, serializer):
        ticket = serializer.save(status="PENDING")

        AuditLog.objects.create(
            facility_id=ticket.admission.encounter.facility_id,
            user=self.request.user,
            action="meal_ticket_created",
            model="MealTicket",
            object_id=str(ticket.pk),
            metadata={
                "admission_id": ticket.admission_id,
                "production_id": ticket.production_id,
                "status": ticket.status,
            },
        )

    @transaction.atomic
    def _transition(
        self,
        request,
        pk,
        expected_status,
        target_status,
        timestamp_field,
        permission_module,
    ):
        _require_grant(request, permission_module, "update")

        ticket = self.get_object()

        # Lock the row so concurrent requests cannot complete the same
        # transition twice.
        ticket = MealTicket.objects.select_for_update().get(pk=ticket.pk)

        if ticket.status != expected_status:
            from rest_framework.exceptions import ValidationError

            raise ValidationError({
                "status": (
                    f"This action requires status {expected_status}; "
                    f"the current status is {ticket.status}."
                )
            })

        now = timezone.now()
        ticket.status = target_status
        setattr(ticket, timestamp_field, now)
        ticket.save(update_fields=["status", timestamp_field])

        facility_id = ticket.admission.encounter.facility_id

        AuditLog.objects.create(
            facility_id=facility_id,
            user=request.user,
            action=f"meal_ticket_{target_status.lower()}",
            model="MealTicket",
            object_id=str(ticket.pk),
            metadata={
                "admission_id": ticket.admission_id,
                "production_id": ticket.production_id,
                "previous_status": expected_status,
                "status": target_status,
                "timestamp": now.isoformat(),
            },
        )

        return Response({
            "id": ticket.pk,
            "status": ticket.status,
            timestamp_field: now,
        })

    @action(detail=True, methods=["post"])
    def prepare(self, request, pk=None):
        return self._transition(
            request,
            pk,
            "PENDING",
            "PREPARED",
            "prepared_at",
            "clinical_kitchen",
        )

    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        return self._transition(
            request,
            pk,
            "PREPARED",
            "DELIVERED",
            "delivered_at",
            "clinical_kitchen",
        )

    @action(detail=True, methods=["post"])
    def serve(self, request, pk=None):
        return self._transition(
            request,
            pk,
            "DELIVERED",
            "SERVED",
            "served_at",
            "clinical_nursing",
        )


class MealIntakeViewSet(GrantProtectedModelViewSet):
    serializer_class = MealIntakeSerializer
    permission_module = "clinical_nursing"

    def perform_create(self, serializer):
        serializer.save(nurse=self.request.user)

    def get_queryset(self):
        queryset = MealIntake.objects.select_related(
            "ticket",
            "ticket__admission",
            "ticket__admission__encounter",
            "nurse",
        ).order_by("-recorded_at")

        return _facility_queryset(
            queryset,
            self.request,
            relation="ticket__admission__encounter__",
        )
