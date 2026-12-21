from django.db import transaction
from django.shortcuts import get_object_or_404

from django.db.models import Q

from django.utils import timezone

from django.core.exceptions import ValidationError as DjangoValidationError

from django_filters.rest_framework import DjangoFilterBackend



from rest_framework import filters
from rest_framework import serializers

from rest_framework import viewsets

from rest_framework.decorators import action

from rest_framework.permissions import IsAuthenticated

from apps.core.permissions import IsFinance, IsAdminOrFinance

from apps.finance.services import create_bill

from rest_framework.exceptions import PermissionDenied, ValidationError

from rest_framework.response import Response



from apps.core.models import FacilityLetterhead
from apps.supply_chain.models import InventoryItem, StockBatch, StoreLocation


from .models import (
    LabReferenceRange,
    LabTestTariff,
    LabOrderBilling,
    LabReagentRequest,
)

from .serializers import (
    LabReferenceRangeSerializer,
    LabTestTariffSerializer,
    LabReagentRequestSerializer,
)
from apps.supply_chain.serializers import StockTransferSerializer
from .services import consume_lab_reagent
import uuid



from .models import (

    LabTest,

    LabOrder,

    Sample,

    LabResult,

    LabTestParameter,

)



from .serializers import (

    LabTestSerializer,

    LabOrderSerializer,

    SampleSerializer,

    LabResultSerializer,

    LabTestParameterManagementSerializer,

)



from .permissions import (

    IsLab,

    IsDoctorOrLab,

    IsDoctorOrLabOrAdmin,

    IsLabAdmin,

)





# ==========================================================



# ==========================================================
# READ-ONLY LABORATORY REAGENT STOCK AND EXPIRY
# ==========================================================

class LabStockViewSet(viewsets.ViewSet):
    """Read-only reagent stock for the user's facility."""

    permission_classes = [IsAuthenticated, IsDoctorOrLabOrAdmin]

    def list(self, request):
        facility_id = getattr(request.user, "facility_id", None)
        if not facility_id:
            return Response([])

        today = timezone.localdate()
        from datetime import timedelta
        expiry_cutoff = today + timedelta(days=30)

        location_ids = StoreLocation.objects.filter(
            facility_id=facility_id,
            location_type=StoreLocation.LocationType.LABORATORY,
        ).values_list("id", flat=True)

        items = InventoryItem.objects.filter(
            facility_id=facility_id,
            category=InventoryItem.Category.REAGENT,
        ).order_by("name", "id")

        payload = []
        for item in items:
            batches = list(
                StockBatch.objects.filter(
                    facility_id=facility_id,
                    item_id=item.pk,
                    item__facility_id=facility_id,
                    location_id__in=location_ids,
                    location__facility_id=facility_id,
                )
                .select_related("location")
                .order_by("expiry_date", "batch_number", "id")
            )

            total_available = sum(batch.quantity_available for batch in batches)
            usable_available = sum(
                batch.quantity_available
                for batch in batches
                if batch.expiry_date is not None and batch.expiry_date >= today
            )

            batch_rows = []
            for batch in batches:
                if batch.expiry_date is None:
                    expiry_status = "unknown"
                elif batch.expiry_date < today:
                    expiry_status = "expired"
                elif batch.expiry_date <= expiry_cutoff:
                    expiry_status = "expiring_soon"
                else:
                    expiry_status = "ok"

                batch_rows.append({
                    "batch_id": batch.pk,
                    "batch_number": batch.batch_number,
                    "location_id": batch.location_id,
                    "location": batch.location.name,
                    "expiry_date": (
                        batch.expiry_date.isoformat()
                        if batch.expiry_date else None
                    ),
                    "quantity_available": batch.quantity_available,
                    "expiry_status": expiry_status,
                })

            payload.append({
                "item_id": item.pk,
                "name": item.name,
                "category": item.category,
                "unit": item.unit,
                "reorder_level": item.reorder_level,
                "total_available": total_available,
                "usable_available": usable_available,
                "low_stock": usable_available <= item.reorder_level,
                "batches": batch_rows,
            })

        return Response(payload)


class LabReagentRequestOptionsViewSet(viewsets.ViewSet):
    """Safe, facility-scoped choices for laboratory reagent requests."""

    permission_classes = [IsAuthenticated, IsLab]

    def list(self, request):
        facility_id = getattr(request.user, "facility_id", None)
        if not facility_id:
            return Response({"items": [], "destinations": []})

        items = InventoryItem.objects.filter(
            facility_id=facility_id,
            category=InventoryItem.Category.REAGENT,
        ).order_by("name", "id")

        destinations = StoreLocation.objects.filter(
            facility_id=facility_id,
            location_type=StoreLocation.LocationType.LABORATORY,
            is_active=True,
        ).order_by("name", "id")

        return Response({
            "items": list(items.values("id", "name", "unit")),
            "destinations": list(
                destinations.values("id", "name", "code")
            ),
        })



# LAB TESTS

# ==========================================================



class LabTestTariffViewSet(viewsets.ModelViewSet):

    """Facility-scoped payer tariffs, separate from legacy test prices."""



    serializer_class = LabTestTariffSerializer

    filter_backends = [

        DjangoFilterBackend,

        filters.SearchFilter,

        filters.OrderingFilter,

    ]

    filterset_fields = ["test", "payer_category", "payer_name", "is_active"]

    search_fields = ["test__name", "test__code", "payer_name"]

    ordering_fields = ["price", "effective_from", "updated_at"]

    ordering = ["test__name", "payer_category", "payer_name", "-effective_from"]



    def get_queryset(self):
        facility_id = self.request.user.facility_id

        if not facility_id:
            return LabOrder.objects.none()

        return (
            LabOrder.objects
            .filter(encounter__facility_id=facility_id)
            .select_related(
                "patient",
                "encounter",
                "ordered_by",
                "encounter__doctor",
            )
            .prefetch_related("items")
        )



    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            # Finance may read tariffs; write actions remain restricted.
            return [
                IsAuthenticated(),
                (IsDoctorOrLabOrAdmin | IsFinance)(),
            ]
        return [
            IsAuthenticated(),
            IsAdminOrFinance(),
        ]


    def perform_create(self, serializer):

        facility = getattr(self.request.user, "facility", None)

        if facility is None:

            raise ValidationError(

                "Your user account must be assigned to a facility to manage tariffs."

            )

        serializer.save(

            facility=facility,

            created_by=self.request.user,

            updated_by=self.request.user,

        )



    def perform_update(self, serializer):

        serializer.save(updated_by=self.request.user)



    def destroy(self, request, *args, **kwargs):

        instance = self.get_object()

        if instance.is_active:

            instance.is_active = False

            instance.updated_by = request.user

            instance.save(update_fields=["is_active", "updated_by", "updated_at"])

        return Response({

            "detail": "Tariff deactivated; historical tariff data was retained."

        })





class LabTestViewSet(viewsets.ModelViewSet):

    queryset = LabTest.objects.all()

    serializer_class = LabTestSerializer



    permission_classes = [

        IsAuthenticated,

        IsLab,

    ]



    filter_backends = [

        DjangoFilterBackend,

        filters.SearchFilter,

        filters.OrderingFilter,

    ]



    search_fields = [

        "name",

        "code",

        "category",

    ]



    filterset_fields = [

        "category",

        "specimen_type",

    ]



    ordering_fields = [

        "name",

        "price",

    ]



    ordering = ["name"]



    def get_queryset(self):

        queryset = LabTest.objects.all()

        if getattr(self, "action", None) == "list":

            queryset = queryset.filter(is_active=True)

        return queryset



    def destroy(self, request, *args, **kwargs):

        # Retire tests instead of deleting records that may be referenced

        # by historical orders or clinical records.

        instance = self.get_object()

        if instance.is_active:

            instance.is_active = False

            instance.save(update_fields=["is_active"])

        return Response({"detail": "Test deactivated; historical records were retained."})



    def get_permissions(self):

        if self.action in ["list", "retrieve"]:

            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        return [

            IsAuthenticated(),

            IsLab(),

        ]





class LabTestParameterViewSet(viewsets.ModelViewSet):

    """Manage reusable catalogue parameters without hard-deleting history."""



    serializer_class = LabTestParameterManagementSerializer

    filter_backends = [

        DjangoFilterBackend,

        filters.SearchFilter,

        filters.OrderingFilter,

    ]

    filterset_fields = ["test", "active", "required_for_verification"]

    search_fields = ["name", "code", "test__name", "test__code"]

    ordering_fields = ["name", "display_order"]

    ordering = ["test__name", "display_order", "name"]



    def get_queryset(self):

        queryset = LabTestParameter.objects.select_related("test").all()

        if self.action == "list":

            queryset = queryset.filter(active=True, test__is_active=True)

        return queryset



    def get_permissions(self):

        if self.action in ["list", "retrieve"]:

            return [IsAuthenticated(), IsDoctorOrLabOrAdmin()]

        return [IsAuthenticated(), IsLab()]



    def destroy(self, request, *args, **kwargs):

        instance = self.get_object()

        if instance.active:

            instance.active = False

            instance.save(update_fields=["active"])

        return Response({

            "detail": "Parameter deactivated; historical references were retained."

        })





class LabReferenceRangeViewSet(viewsets.ModelViewSet):

    """

    Reusable parameter reference ranges.

    Lab staff maintain drafts; only an HMIS administrator can approve.

    """

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            return LabReferenceRange.objects.none()

        return (
            LabReferenceRange.objects
            .filter(facility_id=facility_id)
            .select_related(
                "facility",
                "parameter",
                "parameter__test",
                "analyzer_parameter_mapping",
                "analyzer_parameter_mapping__test_mapping",
                "analyzer_parameter_mapping__test_mapping__analyzer",
            )
        )

    serializer_class = LabReferenceRangeSerializer

    filter_backends = [

        filters.SearchFilter,

        filters.OrderingFilter,

    ]

    search_fields = [

        "parameter__name",

        "parameter__code",

        "parameter__test__name",

        "parameter__test__code",

        "display_range",

        "notes",

    ]

    ordering_fields = [

        "created_at",

        "updated_at",

        "min_age_years",

        "max_age_years",

    ]

    # Active ranges appear first; inactive ranges remain visible at the bottom.
    ordering = [
        "-is_active",
        "parameter__test__name",
        "parameter__name",
    ]



    def get_permissions(self):

        if self.action in ["list", "retrieve"]:

            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        if self.action == "approve":

            return [

                IsAuthenticated(),

                IsLabAdmin(),

            ]

        if self.action == "deactivate":

            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        return [

            IsAuthenticated(),

            IsLab(),

        ]



    def perform_create(self, serializer):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            raise ValidationError(
                "Your user account must be assigned to a facility."
            )

        # Never accept facility ownership from client-supplied data.
        serializer.save(facility_id=facility_id)

    def perform_update(self, serializer):

        instance = self.get_object()

        # Any edit to an approved range returns it to draft status.

        # Approval must be an explicit administrator action.

        if instance.is_approved:
            serializer.save(
                is_approved=False,
                approved_by=None,
                approved_at=None,
            )
        else:
            serializer.save()



    def destroy(self, request, *args, **kwargs):
        raise ValidationError(
            "Reference ranges are retained for audit. "
            "Use the deactivate action instead."
        )

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        instance = self.get_object()
        role = getattr(request.user, "role", None)

        if role not in ("lab", "admin"):
            raise PermissionDenied(
                "Only laboratory staff or administrators can deactivate ranges."
            )

        if instance.is_approved and role != "admin":
            raise PermissionDenied(
                "Only an administrator can deactivate an approved range."
            )

        if not instance.is_active:
            return Response(self.get_serializer(instance).data)

        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])

        return Response(self.get_serializer(instance).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        from .models import LabAnalyzerParameterMapping, LabTestParameter

        candidate = self.get_object()
        facility_id = getattr(request.user, "facility_id", None)

        if not facility_id or candidate.facility_id != facility_id:
            raise PermissionDenied(
                "You cannot approve ranges for another facility."
            )

        if not candidate.is_active:
            raise ValidationError(
                "An inactive reference range cannot be approved."
            )

        with transaction.atomic():
            mapping_id = candidate.analyzer_parameter_mapping_id

            if mapping_id is not None:
                # Analyzer-specific approvals serialize on their exact mapping.
                mapping = (
                    LabAnalyzerParameterMapping.objects
                    .select_for_update()
                    .select_related(
                        "parameter",
                        "test_mapping",
                        "test_mapping__analyzer",
                    )
                    .filter(pk=mapping_id)
                    .first()
                )

                if mapping is None:
                    raise ValidationError(
                        "The analyzer parameter mapping no longer exists."
                    )

                analyzer = mapping.test_mapping.analyzer

                if analyzer.facility_id != facility_id:
                    raise PermissionDenied(
                        "The analyzer belongs to another facility."
                    )

                if not (
                    mapping.active
                    and mapping.test_mapping.active
                    and analyzer.active
                    and analyzer.status == "active"
                ):
                    raise ValidationError(
                        "The analyzer and its mappings must all be active "
                        "before this range can be approved."
                    )

                if mapping.parameter_id != candidate.parameter_id:
                    raise ValidationError(
                        "The range does not match its analyzer parameter."
                    )

            else:
                # Generic approvals serialize on the parameter row.
                parameter = (
                    LabTestParameter.objects
                    .select_for_update()
                    .filter(pk=candidate.parameter_id)
                    .first()
                )

                if parameter is None:
                    raise ValidationError(
                        "The laboratory parameter no longer exists."
                    )

            instance = (
                LabReferenceRange.objects
                .select_for_update()
                .filter(
                    pk=candidate.pk,
                    facility_id=facility_id,
                )
                .first()
            )

            if instance is None:
                raise ValidationError(
                    "The reference range is no longer available "
                    "in your facility."
                )

            if not instance.is_active:
                raise ValidationError(
                    "An inactive reference range cannot be approved."
                )

            if (
                instance.analyzer_parameter_mapping_id
                != mapping_id
                or instance.parameter_id != candidate.parameter_id
            ):
                raise ValidationError(
                    "The reference range configuration changed. Reload it."
                )

            if instance.is_approved:
                return Response(self.get_serializer(instance).data)

            if (
                instance.min_age_years is not None
                and instance.min_age_years < 0
            ) or (
                instance.max_age_years is not None
                and instance.max_age_years < 0
            ):
                raise ValidationError("Age limits cannot be negative.")

            if (
                instance.min_age_years is not None
                and instance.max_age_years is not None
                and instance.min_age_years > instance.max_age_years
            ):
                raise ValidationError(
                    "Minimum age cannot exceed maximum age."
                )

            if not instance.display_range and (
                instance.min_value is None
                or instance.max_value is None
            ):
                raise ValidationError(
                    "Enter a display range or both numeric limits "
                    "before approval."
                )

            if (
                instance.min_value is not None
                and instance.max_value is not None
                and instance.min_value > instance.max_value
            ):
                raise ValidationError(
                    "Minimum value cannot exceed maximum value."
                )

            if instance.critical_low is not None and (
                instance.min_value is None
                or instance.critical_low >= instance.min_value
            ):
                raise ValidationError(
                    "Critical low must be strictly below the normal minimum."
                )

            if instance.critical_high is not None and (
                instance.max_value is None
                or instance.critical_high <= instance.max_value
            ):
                raise ValidationError(
                    "Critical high must be strictly above the normal maximum."
                )

            if (
                instance.critical_low is not None
                and instance.critical_high is not None
                and instance.critical_low >= instance.critical_high
            ):
                raise ValidationError(
                    "Critical high must be greater than critical low."
                )

            # Generic and analyzer-specific ranges are separate scopes.
            # Within each scope, approval is unique for overlapping ages
            # and the same sex, parameter and facility.
            approved_ranges = (
                LabReferenceRange.objects
                .filter(
                    facility_id=facility_id,
                    parameter_id=instance.parameter_id,
                    analyzer_parameter_mapping_id=mapping_id,
                    sex=instance.sex,
                    is_approved=True,
                    is_active=True,
                )
                .exclude(pk=instance.pk)
            )

            for existing in approved_ranges:
                age_intervals_overlap = (
                    (
                        existing.max_age_years is None
                        or instance.min_age_years is None
                        or existing.max_age_years >= instance.min_age_years
                    )
                    and (
                        instance.max_age_years is None
                        or existing.min_age_years is None
                        or existing.min_age_years <= instance.max_age_years
                    )
                )

                if age_intervals_overlap:
                    raise ValidationError(
                        "An active approved range already overlaps this "
                        "age interval for the same facility, parameter, "
                        "mapping scope and sex."
                    )

            instance.is_approved = True
            instance.approved_by = request.user
            instance.approved_at = timezone.now()
            instance.save(
                update_fields=[
                    "is_approved",
                    "approved_by",
                    "approved_at",
                    "updated_at",
                ]
            )

            return Response(self.get_serializer(instance).data)



# ==========================================================

# LAB ORDERS

# ==========================================================



class LabOrderViewSet(viewsets.ModelViewSet):

    serializer_class = LabOrderSerializer



    permission_classes = [

        IsAuthenticated,

        IsDoctorOrLab,

    ]



    def get_queryset(self):

        facility_id = self.request.user.facility_id

        if not facility_id:

            return LabOrder.objects.none()



        return (

            LabOrder.objects

            .filter(encounter__doctor__facility_id=facility_id)

            .select_related(

                "patient",

                "encounter",

                "ordered_by",

                "encounter__doctor",

            )

            .prefetch_related("items")

        )



    filter_backends = [

        DjangoFilterBackend,

        filters.SearchFilter,

        filters.OrderingFilter,

    ]



    search_fields = [

        "patient__first_name",

        "patient__last_name",

        "patient__patient_number",

    ]



    filterset_fields = [

        "status",

        "priority",

        "patient",

    ]



    ordering_fields = [

        "created_at",

    ]



    ordering = ["-created_at"]



    def get_permissions(self):

        if self.action == "bill":

            return [

                IsAuthenticated(),

                IsFinance(),

            ]



        if self.action == "report":



            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        if self.action == "create":

            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        # Processing is a laboratory workflow action.

        if self.action == "mark_processing":

            return [

                IsAuthenticated(),

                IsLab(),

            ]

        # Doctors, laboratory staff and administrators may view
        # facility-scoped laboratory orders.
        if self.action in ["list", "retrieve"]:
            return [
                IsAuthenticated(),
                IsDoctorOrLabOrAdmin(),
            ]

        return super().get_permissions()


    def perform_destroy(self, instance):

        if LabOrderBilling.objects.filter(order=instance).exists():

            raise ValidationError({

                "detail": "Billed laboratory orders cannot be deleted."

            })



        if instance.status != "pending":



            raise ValidationError({

                "detail": (

                    "Only pending laboratory orders can be deleted."

                )

            })



        if Sample.objects.filter(order=instance).exists():

            raise ValidationError({

                "detail": (

                    "Laboratory orders with samples cannot be deleted."

                )

            })



        if LabResult.objects.filter(order=instance).exists():

            raise ValidationError({

                "detail": (

                    "Laboratory orders with results cannot be deleted."

                )

            })



        instance.delete()



    def perform_create(self, serializer):

        user = self.request.user

        facility_id = user.facility_id

        encounter = serializer.validated_data["encounter"]



        if not facility_id:

            raise PermissionDenied(

                "Your account is not assigned to a facility."

            )

        if not encounter.doctor_id:

            raise ValidationError({

                "encounter": "The encounter must have an assigned doctor."

            })

        if encounter.doctor.facility_id != facility_id:

            raise PermissionDenied(

                "You cannot create a laboratory order for another facility."

            )



        serializer.save(

            patient=encounter.patient,

            ordered_by=user,

        )



    @action(detail=True, methods=["patch"])

    def mark_processing(self, request, pk=None):

        order = self.get_object()



        # Processing is only valid after sample collection.

        if order.status != "collected":

            return Response(

                {

                    "detail": (

                        "The laboratory order must have a collected "

                        "sample before processing can begin."

                    )

                },

                status=400,

            )



        # A collected status must correspond to an actual Sample.

        if not Sample.objects.filter(order=order).exists():

            return Response(

                {

                    "detail": (

                        "No collected sample exists for this laboratory order."

                    )

                },

                status=400,

            )



        order.status = "processing"

        order.save(update_fields=["status"])



        return Response(

            {

                "status": "processing",

                "order_id": order.id,

            }

        )

    @action(detail=True, methods=["post"])
    def bill(self, request, pk=None):
        from apps.insurance.models import InsuranceProvider, InsurancePlan

        user = request.user
        facility_id = getattr(user, "facility_id", None)

        if not facility_id:
            raise PermissionDenied(
                "Your Finance account must be assigned to a facility."
            )

        initial_order = self.get_object()

        # Determine whether this is dynamic provider-plan billing
        # or legacy payer-category billing.
        provider_id = request.data.get("provider")
        plan_id = request.data.get("plan")
        payer_category = str(
            request.data.get("payer_category", "") or ""
        ).strip()
        payer_name = str(
            request.data.get("payer_name", "") or ""
        ).strip()

        dynamic_mode = bool(provider_id or plan_id)

        provider = None
        plan = None

        if dynamic_mode:
            if not provider_id or not plan_id:
                raise ValidationError({
                    "payer": "Select both an insurance provider and cover plan."
                })

            if payer_category or payer_name:
                raise ValidationError({
                    "payer": (
                        "Provider-plan billing cannot be combined "
                        "with legacy payer fields."
                    )
                })

            provider = InsuranceProvider.objects.filter(
                pk=provider_id,
                facility_id=facility_id,
                is_active=True,
            ).first()

            if provider is None:
                raise ValidationError({
                    "provider": "Select an active provider in your facility."
                })

            plan = InsurancePlan.objects.filter(
                pk=plan_id,
                provider=provider,
                facility_id=facility_id,
                is_active=True,
            ).first()

            if plan is None:
                raise ValidationError({
                    "plan": (
                        "Select an active cover plan belonging to "
                        "the selected provider and facility."
                    )
                })

        else:
            valid_categories = {
                value
                for value, label in LabTestTariff.PayerCategory.choices
            }

            if payer_category not in valid_categories:
                raise ValidationError({
                    "payer_category": "Select a valid payer category."
                })

            if len(payer_name) > 160:
                raise ValidationError({
                    "payer_name": "Payer name cannot exceed 160 characters."
                })

            if (
                payer_category in {
                    "independent_insurance",
                    "corporate",
                }
                and not payer_name
            ):
                raise ValidationError({
                    "payer_name": (
                        "Payer name is required for this payer category."
                    )
                })

        today = timezone.localdate()

        with transaction.atomic():
            try:
                order = (
                    LabOrder.objects.select_for_update()
                    .select_related(
                        "patient",
                        "encounter",
                        "encounter__doctor",
                    )
                    .get(
                        pk=initial_order.pk,
                        encounter__doctor__facility_id=facility_id,
                    )
                )
            except LabOrder.DoesNotExist:
                raise PermissionDenied(
                    "This laboratory order is outside your facility."
                )

            if order.status == "cancelled":
                raise ValidationError({
                    "detail": "Cancelled laboratory orders cannot be billed."
                })

            if LabOrderBilling.objects.filter(order=order).exists():
                raise ValidationError({
                    "detail": "This laboratory order has already been billed."
                })

            items = list(
                order.items.select_related("test").all().order_by("pk")
            )

            if not items:
                raise ValidationError({
                    "detail": "Cannot bill a laboratory order with no items."
                })

            bill_items = []

            for item in items:
                tariff_query = LabTestTariff.objects.filter(
                    facility_id=facility_id,
                    test_id=item.test_id,
                    is_active=True,
                    effective_from__lte=today,
                ).filter(
                    Q(effective_to__isnull=True)
                    | Q(effective_to__gte=today)
                )

                if dynamic_mode:
                    tariff_query = tariff_query.filter(
                        provider=provider,
                        plan=plan,
                        payer_category__isnull=True,
                    )
                else:
                    tariff_query = tariff_query.filter(
                        payer_category=payer_category,
                        payer_name__iexact=payer_name,
                        provider__isnull=True,
                        plan__isnull=True,
                    )

                tariff = tariff_query.order_by(
                    "-effective_from",
                    "-pk",
                ).first()

                if tariff is None:
                    selected_payer = (
                        f"{provider.name} - {plan.name}"
                        if dynamic_mode
                        else payer_name or payer_category
                    )

                    raise ValidationError({
                        "detail": (
                            "No active, effective tariff is configured for "
                            f"laboratory test '{item.test.name}' and "
                            f"'{selected_payer}'. No bill was created."
                        ),
                        "test_id": item.test_id,
                    })

                bill_items.append({
                    "description": item.test.name,
                    "qty": item.quantity,
                    "price": str(tariff.price),
                    "source": "lab",
                    "department": "lab",
                })

            try:
                bill = create_bill(
                    patient_id=order.patient_id,
                    encounter_id=order.encounter_id,
                    items=bill_items,
                )
            except DjangoValidationError as exc:
                detail = (
                    exc.message_dict
                    if hasattr(exc, "message_dict")
                    else exc.messages
                    if hasattr(exc, "messages")
                    else str(exc)
                )
                raise ValidationError(detail)

            billing_record = LabOrderBilling.objects.create(
                order=order,
                bill=bill,
                provider=provider if dynamic_mode else None,
                plan=plan if dynamic_mode else None,
                payer_category=None if dynamic_mode else payer_category,
                payer_name="" if dynamic_mode else payer_name,
                billed_by=user,
            )

            response_data = {
                "detail": "Laboratory order billed successfully.",
                "billing_record_id": billing_record.pk,
                "order_id": order.pk,
                "bill_id": bill.pk,
                "bill_no": bill.bill_no,
                "bill_status": bill.status,
                "total_amount": str(bill.total_amount),
                "payer_category": billing_record.payer_category,
                "payer_name": billing_record.payer_name,
                "provider": provider.pk if dynamic_mode else None,
                "provider_name": provider.name if dynamic_mode else None,
                "plan": plan.pk if dynamic_mode else None,
                "plan_name": plan.name if dynamic_mode else None,
                "billed_at": billing_record.billed_at.isoformat(),
            }

            return Response(response_data, status=201)

    @action(detail=True, methods=["get"])

    def report(self, request, pk=None):

        order = self.get_object()



        result = getattr(order, "laboratory_lab_result", None)

        if result is None:

            return Response(

                {"detail": "No laboratory result exists for this order."},

                status=400,

            )



        if order.status != "completed" or not result.verified_by_id:

            return Response(

                {

                    "detail": (

                        "A final report is available only after the result "

                        "has been verified and the order completed."

                    )

                },

                status=400,

            )



        doctor = getattr(order.encounter, "doctor", None)

        facility = getattr(doctor, "facility", None) if doctor else None

        if facility is None or facility.id != request.user.facility_id:

            raise PermissionDenied(

                "The order facility does not match your assigned facility."

            )



        try:

            letterhead = FacilityLetterhead.objects.get(facility=facility)

        except FacilityLetterhead.DoesNotExist:

            letterhead = None



        logo_url = None

        if letterhead and letterhead.logo:

            logo_url = request.build_absolute_uri(letterhead.logo.url)



        patient = order.patient

        sample = Sample.objects.filter(order=order).select_related(

            "collected_by"

        ).first()

        result_data = LabResultSerializer(

            result, context={"request": request}

        ).data

        order_data = LabOrderSerializer(

            order, context={"request": request}

        ).data



        patient_name = " ".join(

            part for part in (

                getattr(patient, "first_name", ""),

                getattr(patient, "middle_name", ""),

                getattr(patient, "last_name", ""),

            ) if part

        ).strip()



        return Response({

            "facility": {

                "id": facility.id,

                "name": facility.name,

                "facility_code": facility.facility_code,

                "registration_number": facility.registration_number,

                "address": facility.address,

                "location": facility.location,

                "county": facility.county,

                "sub_county": facility.sub_county,

                "phone": facility.phone,

                "email": facility.email,

                "website": facility.website,

                "report_heading": (

                    letterhead.report_heading

                    if letterhead and letterhead.report_heading

                    else "LABORATORY REPORT"

                ),

                "tagline": letterhead.tagline if letterhead else "",

                "report_footer": letterhead.report_footer if letterhead else "",

                "logo_url": logo_url,

            },

            "patient": {

                "id": patient.id,

                "patient_number": getattr(patient, "patient_number", ""),

                "name": patient_name,

                "date_of_birth": (

                    patient.date_of_birth.isoformat()

                    if getattr(patient, "date_of_birth", None)

                    else None

                ),

                "gender": getattr(patient, "gender", ""),

                "phone": getattr(patient, "phone", ""),

            },

            "order": order_data,

            "requesting_doctor": (

                {

                    "name": (

                        f"{doctor.first_name} {doctor.last_name}".strip()

                        or doctor.email

                    ),

                    "email": doctor.email,

                } if doctor else None

            ),

            "sample": (

                {

                    "specimen_id": sample.specimen_id,

                    "collected_at": sample.collected_at.isoformat() if sample.collected_at else None,

                    "collected_by": str(sample.collected_by) if sample.collected_by else None,

                } if sample else None

            ),

            "tests": order_data.get("items", []),

            "result": result_data,

            "report_status": "FINAL",

        })





# ==========================================================

# SAMPLES

# ==========================================================



class SampleViewSet(viewsets.ModelViewSet):

    serializer_class = SampleSerializer



    permission_classes = [
        IsAuthenticated,
        IsLab,
    ]

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [
                IsAuthenticated(),
                IsDoctorOrLabOrAdmin(),
            ]

        # Keep sample collection and other writes lab-only.
        return super().get_permissions()



    def get_queryset(self):

        facility_id = self.request.user.facility_id

        if not facility_id:

            return Sample.objects.none()



        return (

            Sample.objects

            .filter(order__encounter__doctor__facility_id=facility_id)

            .select_related(

                "order",

                "order__encounter__doctor",

                "collected_by",

            )

        )



    filter_backends = [

        DjangoFilterBackend,

        filters.OrderingFilter,

    ]



    filterset_fields = [

        "order",

    ]



    ordering_fields = [

        "collected_at",

    ]



    ordering = ["-collected_at"]



    def perform_create(self, serializer):

        user = self.request.user

        facility_id = user.facility_id

        order = serializer.validated_data["order"]



        if not facility_id:

            raise PermissionDenied(

                "Your account is not assigned to a facility."

            )

        if not order.encounter.doctor_id:

            raise ValidationError({

                "order": "The encounter must have an assigned doctor."

            })

        if order.encounter.doctor.facility_id != facility_id:

            raise PermissionDenied(

                "You cannot collect a sample for another facility."

            )



        serializer.save(collected_by=user)





# ==========================================================

# LAB RESULTS

# ==========================================================



class LabResultViewSet(viewsets.ModelViewSet):

    serializer_class = LabResultSerializer



    def get_queryset(self):

        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:

            return LabResult.objects.none()



        return (

            LabResult.objects

            .filter(order__encounter__doctor__facility_id=facility_id)

            .select_related(

                "order",

                "order__encounter__doctor",

                "verified_by",

            )

        )



    def perform_update(self, serializer):

        result = self.get_object()

        if result.verified_by_id:

            raise ValidationError(

                {"detail": "Verified laboratory results cannot be modified."}

            )

        serializer.save()



    def perform_destroy(self, instance):

        if instance.verified_by_id:

            raise ValidationError(

                {"detail": "Verified laboratory results cannot be deleted."}

            )

        instance.delete()



    def perform_create(self, serializer):

        user = self.request.user

        facility_id = getattr(user, "facility_id", None)



        if not facility_id:

            raise PermissionDenied(

                "Your account must be assigned to a facility to enter lab results."

            )



        order = serializer.validated_data.get("order")

        if order is None:

            raise ValidationError({

                "order": "A laboratory result must be linked to a lab order."

            })



        encounter = getattr(order, "encounter", None)

        doctor = getattr(encounter, "doctor", None) if encounter else None



        if doctor is None:

            raise ValidationError({

                "order": "The lab order must belong to an encounter with an assigned doctor."

            })



        if doctor.facility_id != facility_id:

            raise PermissionDenied(

                "You cannot enter results for another facility's lab order."

            )



        serializer.save()



    permission_classes = [

        IsAuthenticated,

        IsLab,

    ]



    search_fields = [

        "verified_by__first_name",

        "verified_by__last_name",

    ]



    filterset_fields = [

        "verified_by",

        "order",

    ]



    ordering_fields = [

        "created_at",

    ]



    ordering = ["-created_at"]



    def get_permissions(self):

        # Laboratory staff can enter results.

        if self.action == "create":

            return [

                IsAuthenticated(),

                IsLab(),

            ]



        # Only admins can verify laboratory results.

        if self.action == "verify":

            return [

                IsAuthenticated(),

                IsLabAdmin(),

            ]



        # Doctors, laboratory staff and admins

        # can view laboratory results.

        if self.action in ["list", "retrieve"]:

            return [

                IsAuthenticated(),

                IsDoctorOrLabOrAdmin(),

            ]



        # Other modifications remain restricted

        # to laboratory staff.

        return [

            IsAuthenticated(),

            IsLab(),

        ]



    @action(detail=True, methods=["patch"])

    def verify(self, request, pk=None):

        # Resolve through the facility-scoped queryset, then lock the row

        # before checking or changing verification state.

        initial_result = self.get_object()



        with transaction.atomic():

            result = (

                self.get_queryset()

                .select_for_update(of=("self",))

                .get(pk=initial_result.pk)

            )



            # Re-check after obtaining the lock to prevent duplicate

            # verification when requests arrive concurrently.

            if result.verified_by_id:

                return Response({

                    "status": "already_verified",

                    "verified_by": result.verified_by_id,

                })



            order = None

            if result.order_id:

                order = (

                    LabOrder.objects

                    .select_for_update()

                    .get(pk=result.order_id)

                )



                if order.status != "processing":

                    return Response(

                        {

                            "detail": (

                                "Only laboratory orders in processing "

                                "status can have results verified."

                            )

                        },

                        status=400,

                    )



            # Validate the stored result while the relevant rows are locked.

            serializer = self.get_serializer(

                result,

                data={"result_data": result.result_data},

                partial=True,

            )

            serializer.is_valid(raise_exception=True)



            if order is not None:
                def has_result_value(value):

                    if value is None:

                        return False

                    if isinstance(value, str):

                        return bool(value.strip())

                    if isinstance(value, dict):

                        return any(

                            has_result_value(item)

                            for item in value.values()

                        )

                    if isinstance(value, (list, tuple)):

                        return any(

                            has_result_value(item)

                            for item in value

                        )

                    # Numeric zero is a valid entered result.

                    return True



                stored_data = (

                    result.result_data

                    if isinstance(result.result_data, dict)

                    else {}

                )

                normalized_data = {

                    str(key).strip().casefold(): value

                    for key, value in stored_data.items()

                }



                # Recognize the same legacy CBC aliases used by

                # LabResultSerializer when checking verification.

                cbc_result_aliases = {

                    "HB": ("hemoglobin", "hb"),

                    "WBC": ("wbc",),

                    "RBC": ("rbc",),

                    "HCT": ("hematocrit", "hct"),

                    "MCV": ("mcv",),

                    "MCH": ("mch",),

                    "MCHC": ("mchc",),

                    "PLT": ("platelets", "plt"),

                    "NEUT": ("neutrophils", "neut"),

                    "LYMPH": ("lymphocytes", "lymph"),

                    "MONO": ("monocytes", "mono"),

                    "EOS": ("eosinophils", "eos"),

                    "BASO": ("basophils", "baso"),

                }



                missing_parameters = []
                unconfigured_tests = []

                order_items = (
                    order.items
                    .select_related("test", "analyzer_test_mapping__analyzer")
                    .prefetch_related("test__parameters")
                )

                for order_item in order_items:
                    # Mapped items must use their own approved analyzer configuration.
                    if order_item.analyzer_test_mapping_id:
                        mapping = order_item.analyzer_test_mapping
                        analyzer = mapping.analyzer

                        mapping_is_valid = (
                            mapping.test_id == order_item.test_id
                            and mapping.active
                            and mapping.configuration_status == "approved"
                            and analyzer.facility_id == request.user.facility_id
                            and analyzer.active
                            and analyzer.status == "active"
                            and analyzer.configuration_status == "approved"
                        )

                        if not mapping_is_valid:
                            unconfigured_tests.append(order_item.test.name)
                            continue

                        analyzer_parameters = list(
                            mapping.parameter_mappings.filter(
                                active=True,
                                configuration_status="approved",
                                parameter__active=True,
                                parameter__test_id=order_item.test_id,
                            ).select_related("parameter")
                        )

                        required_mappings = [
                            item for item in analyzer_parameters
                            if item.required_for_verification
                        ]

                        if not analyzer_parameters:
                            unconfigured_tests.append(order_item.test.name)
                            continue

                        for item in required_mappings:
                            parameter = item.parameter
                            # Mapped results must use this analyzer's own
                            # parameter identifiers. Catalogue keys must not
                            # satisfy a missing analyzer-specific result.
                            accepted_keys = {
                                str(item.analyzer_parameter_code or "").strip().casefold(),
                                str(item.analyzer_parameter_name or "").strip().casefold(),
                            }
                            accepted_keys.discard("")

                            parameter_entered = any(
                                key in normalized_data
                                and has_result_value(normalized_data[key])
                                for key in accepted_keys
                            )

                            if not parameter_entered:
                                missing_parameters.append(
                                    parameter.name
                                    or item.analyzer_parameter_name
                                    or item.analyzer_parameter_code
                                )

                        continue

                    # Unmapped items retain the existing catalogue-based rules.
                    active_parameters = list(
                        order_item.test.parameters.filter(active=True)
                    )

                    test_code = str(order_item.test.code or "").strip().upper()
                    test_name = str(order_item.test.name or "").strip().casefold()

                    is_cbc_test = (
                        test_code in {"CBC", "FBC", "FHG"}
                        or any(
                            marker in test_name
                            for marker in (
                                "complete blood count",
                                "full blood count",
                                "haemogram",
                                "hemogram",
                            )
                        )
                    )

                    required_parameters = [
                        parameter for parameter in active_parameters
                        if parameter.required_for_verification
                    ]

                    if (
                        (is_cbc_test and not active_parameters)
                        or (active_parameters and not required_parameters)
                    ):
                        unconfigured_tests.append(order_item.test.name)
                        continue

                    for parameter in required_parameters:
                        parameter_code = str(
                            parameter.code or ""
                        ).strip().upper()

                        accepted_keys = {
                            str(parameter.code or "").strip().casefold(),
                            str(parameter.name or "").strip().casefold(),
                        }
                        accepted_keys.discard("")

                        accepted_keys.update(
                            alias.casefold()
                            for alias in cbc_result_aliases.get(
                                parameter_code, ()
                            )
                        )

                        parameter_entered = any(
                            key in normalized_data
                            and has_result_value(normalized_data[key])
                            for key in accepted_keys
                        )

                        if not parameter_entered:
                            missing_parameters.append(parameter.name)

                if unconfigured_tests:
                    return Response(
                        {
                            "detail": (
                                "Laboratory verification blocked. One or more "
                                "tests have no valid approved analyzer configuration "
                                "or no active approved analyzer parameters. Ask the "
                                "laboratory administrator to configure them."
                            ),
                            "unconfigured_tests": unconfigured_tests,
                        },
                        status=400,
                    )

                if missing_parameters:

                    return Response(

                        {

                            "detail": (

                                "Laboratory verification blocked. Enter "

                                "results for all required parameters."

                            ),

                            "missing_parameters": missing_parameters,

                        },

                        status=400,

                    )



            result.verified_by = request.user

            result.save(update_fields=["verified_by"])



            if order is not None:

                order.status = "completed"

                order.save(update_fields=["status"])



        return Response({

            "status": "verified",

            "result_id": result.id,

            "order_id": result.order_id,

            "verified_by": request.user.id,

        })














# ==========================================================
# LABORATORY REAGENT STOCK REQUEST WORKFLOW
# ==========================================================

class LabReagentRequestViewSet(viewsets.ModelViewSet):
    """
    Facility-scoped reagent requests.

    Lab staff submit requests. Administrators review and fulfil them.
    Stock movement is delegated to the existing StockTransferSerializer.
    """

    serializer_class = LabReagentRequestSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)
        if not facility_id:
            return LabReagentRequest.objects.none()

        return (
            LabReagentRequest.objects
            .filter(facility_id=facility_id)
            .select_related(
                "facility",
                "item",
                "destination_location",
                "requested_by",
                "reviewed_by",
                "fulfilled_by",
                "transfer",
            )
        )

    def get_permissions(self):
        if self.action == "create":
            permission_classes = [IsAuthenticated, IsLab]
        elif self.action in ("list", "retrieve"):
            permission_classes = [IsAuthenticated, IsDoctorOrLabOrAdmin]
        else:
            permission_classes = [IsAuthenticated, IsLabAdmin]

        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        if not getattr(self.request.user, "facility_id", None):
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )
        serializer.save()

    def get_locked_request(self):
        # Apply the facility-scoped DRF lookup and object permissions first.
        candidate = self.get_object()
        # Re-fetch the same object under a row lock inside transaction.atomic().
        return get_object_or_404(
            self.filter_queryset(self.get_queryset()).select_for_update(of=("self",)),
            pk=candidate.pk,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        with transaction.atomic():
            obj = self.get_locked_request()

            if obj.status != LabReagentRequest.Status.PENDING:
                raise ValidationError(
                    {"status": "Only pending requests can be approved."}
                )

            obj.status = LabReagentRequest.Status.APPROVED
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
            obj.decision_note = str(
                request.data.get("decision_note", "")
            ).strip()[:255]
            obj.save(update_fields=[
                "status", "reviewed_by", "reviewed_at",
                "decision_note", "updated_at",
            ])

        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        with transaction.atomic():
            obj = self.get_locked_request()

            if obj.status != LabReagentRequest.Status.PENDING:
                raise ValidationError(
                    {"status": "Only pending requests can be rejected."}
                )

            obj.status = LabReagentRequest.Status.REJECTED
            obj.reviewed_by = request.user
            obj.reviewed_at = timezone.now()
            obj.decision_note = str(
                request.data.get("decision_note", "")
            ).strip()[:255]
            obj.save(update_fields=[
                "status", "reviewed_by", "reviewed_at",
                "decision_note", "updated_at",
            ])

        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=["post"])
    def fulfill(self, request, pk=None):
        """
        Expected JSON:
        {
            "source_location": 1,
            "allocations": [
                {"batch": 12, "quantity": 5},
                {"batch": 13, "quantity": 3}
            ]
        }
        Allocation quantities must equal the approved request quantity.
        """
        allocations = request.data.get("allocations")
        source_location_id = request.data.get("source_location")

        if not isinstance(allocations, list) or not allocations:
            raise ValidationError({
                "allocations": "Provide at least one batch allocation."
            })

        try:
            source_location = StoreLocation.objects.get(
                pk=source_location_id,
                facility_id=request.user.facility_id,
                is_active=True,
            )
        except (StoreLocation.DoesNotExist, TypeError, ValueError):
            raise ValidationError({
                "source_location": (
                    "Select an active source location in your facility."
                )
            })

        with transaction.atomic():
            obj = self.get_locked_request()

            if source_location.pk == obj.destination_location_id:
                raise ValidationError({
                    "source_location": (
                        "The source and destination locations must differ."
                    )
                })

            if obj.status != LabReagentRequest.Status.APPROVED:
                raise ValidationError({
                    "status": "Only approved requests can be fulfilled."
                })

            normalized_items = []
            total_quantity = 0
            seen_batch_ids = set()

            for allocation in allocations:
                if not isinstance(allocation, dict):
                    raise ValidationError({
                        "allocations": "Each allocation must be an object."
                    })

                raw_batch_id = allocation.get("batch")
                raw_quantity = allocation.get("quantity")

                def parse_positive_integer(value):
                    if isinstance(value, bool):
                        return None
                    if isinstance(value, int):
                        parsed = value
                    elif isinstance(value, str) and value.isdecimal():
                        parsed = int(value)
                    else:
                        return None
                    return parsed if parsed >= 1 else None

                batch_id = parse_positive_integer(raw_batch_id)
                quantity = parse_positive_integer(raw_quantity)

                if batch_id is None or quantity is None:
                    raise ValidationError({
                        "allocations": (
                            "Each allocation requires positive integer batch "
                            "and quantity values. Booleans and fractional values "
                            "are not accepted."
                        )
                    })

                if batch_id in seen_batch_ids:
                    raise ValidationError({
                        "allocations": (
                            "Each batch may appear only once. Combine quantities "
                            "for the same batch into a single allocation."
                        )
                    })
                seen_batch_ids.add(batch_id)

                batch = StockBatch.objects.filter(
                    pk=batch_id,
                    facility_id=request.user.facility_id,
                    item_id=obj.item_id,
                    location_id=source_location.pk,
                ).first()

                if batch is None:
                    raise ValidationError({
                        "allocations": (
                            "Every batch must belong to the requested reagent "
                            "and selected source location in your facility."
                        )
                    })

                normalized_items.append({
                    "item": obj.item_id,
                    "batch": batch.pk,
                    "quantity": quantity,
                })
                total_quantity += quantity

            if total_quantity != obj.quantity:
                raise ValidationError({
                    "allocations": (
                        f"Allocation total must equal the requested quantity "
                        f"({obj.quantity}); received {total_quantity}."
                    )
                })

            transfer_data = {
                "transfer_no": f"LAB-XFER-{uuid.uuid4().hex.upper()}",
                "source_location": source_location.pk,
                "destination_location": obj.destination_location_id,
                "notes": f"Fulfilment of laboratory request {obj.request_no}",
                "items": normalized_items,
            }

            transfer_serializer = StockTransferSerializer(
                data=transfer_data,
                context={"request": request},
            )
            transfer_serializer.is_valid(raise_exception=True)
            transfer = transfer_serializer.save()

            obj.status = LabReagentRequest.Status.FULFILLED
            obj.fulfilled_by = request.user
            obj.fulfilled_at = timezone.now()
            obj.transfer = transfer
            obj.save(update_fields=[
                "status", "fulfilled_by", "fulfilled_at",
                "transfer", "updated_at",
            ])

        return Response(self.get_serializer(obj).data)






class LabReagentConsumptionInputSerializer(serializers.Serializer):
    """Validate a Laboratory reagent-consumption request."""

    item_id = serializers.IntegerField(min_value=1)
    location_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1)
    idempotency_key = serializers.UUIDField()
    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        trim_whitespace=True,
    )


class LabReagentConsumptionViewSet(viewsets.GenericViewSet):
    """
    Record actual Laboratory reagent consumption.

    Supply Chain remains responsible for the StockIssue, batch allocations,
    batch deductions and StockLedger transaction.
    """

    serializer_class = LabReagentConsumptionInputSerializer
    permission_classes = [IsAuthenticated, IsLab]
    http_method_names = ["post", "options"]

    def create(self, request, *args, **kwargs):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data

        facility = getattr(request.user, "facility", None)

        consumption, replayed = consume_lab_reagent(
            facility=facility,
            user=request.user,
            item_id=data["item_id"],
            location_id=data["location_id"],
            quantity=data["quantity"],
            idempotency_key=data["idempotency_key"],
            notes=data.get("notes", ""),
        )

        response_data = {
            "id": consumption.pk,
            "facility_id": consumption.facility_id,
            "item_id": consumption.item_id,
            "item_name": consumption.item.name,
            "location_id": consumption.location_id,
            "location_name": consumption.location.name,
            "quantity": consumption.quantity,
            "idempotency_key": str(consumption.idempotency_key),
            "stock_issue_id": consumption.stock_issue_id,
            "consumed_by_id": consumption.consumed_by_id,
            "consumed_at": (
                consumption.consumed_at.isoformat()
                if consumption.consumed_at
                else None
            ),
            "notes": consumption.notes,
            "replayed": replayed,
        }

        return Response(
            response_data,
            status=200 if replayed else 201,
        )


# ==========================================================
# FACILITY-SCOPED ANALYZER CONFIGURATION
# Configuration only; no hardware communication is implied.
# ==========================================================

from .models import (
    LabAnalyzer,
    LabAnalyzerTestMapping,
    LabAnalyzerParameterMapping,
)

from .serializers import (
    LabAnalyzerSerializer,
    LabAnalyzerTestMappingSerializer,
    LabAnalyzerParameterMappingSerializer,
)

from .permissions import IsLabConfigurationReadOnly


class LabConfigurationWorkflowMixin:
    """
    Independent submit, verify and approve lifecycle for analyzer
    configuration records. Parent configurations are never approved
    automatically when a child is approved.
    """

    def _lock_configuration_chain(self, candidate):
        """
        Lock the hierarchy consistently: analyzer, test mapping,
        then parameter mapping. The candidate has already been obtained
        through this viewset's facility-scoped queryset.
        """
        facility_id = getattr(self.request.user, "facility_id", None)

        if isinstance(candidate, LabAnalyzer):
            instance = (
                LabAnalyzer.objects.select_for_update()
                .get(pk=candidate.pk, facility_id=facility_id)
            )
            return instance, []

        if isinstance(candidate, LabAnalyzerTestMapping):
            analyzer = (
                LabAnalyzer.objects.select_for_update()
                .get(
                    pk=candidate.analyzer_id,
                    facility_id=facility_id,
                )
            )
            instance = (
                LabAnalyzerTestMapping.objects.select_for_update()
                .get(pk=candidate.pk, analyzer=analyzer)
            )
            return instance, [analyzer]

        if isinstance(candidate, LabAnalyzerParameterMapping):
            analyzer_id = candidate.test_mapping.analyzer_id

            analyzer = (
                LabAnalyzer.objects.select_for_update()
                .get(pk=analyzer_id, facility_id=facility_id)
            )
            test_mapping = (
                LabAnalyzerTestMapping.objects.select_for_update()
                .get(
                    pk=candidate.test_mapping_id,
                    analyzer=analyzer,
                )
            )
            instance = (
                LabAnalyzerParameterMapping.objects.select_for_update()
                .get(pk=candidate.pk, test_mapping=test_mapping)
            )
            return instance, [analyzer, test_mapping]

        raise ValidationError("Unsupported analyzer configuration type.")

    def _reset_descendant_workflows(self, instance):
        """
        Invalidate approvals below an edited parent. Historical mapping
        rows remain present; only their workflow state and audit fields
        are reset.
        """
        now = timezone.now()
        reset_values = {
            "configuration_status": "draft",
            "verified_by": None,
            "verified_at": None,
            "approved_by": None,
            "approved_at": None,
            "updated_at": now,
        }

        if isinstance(instance, LabAnalyzer):
            test_mappings = LabAnalyzerTestMapping.objects.filter(
                analyzer=instance
            )
            parameter_mappings = LabAnalyzerParameterMapping.objects.filter(
                test_mapping__analyzer=instance
            )

            list(test_mappings.select_for_update().values_list("pk", flat=True))
            list(parameter_mappings.select_for_update().values_list("pk", flat=True))

            test_mappings.update(**reset_values)
            parameter_mappings.update(**reset_values)

        elif isinstance(instance, LabAnalyzerTestMapping):
            parameter_mappings = LabAnalyzerParameterMapping.objects.filter(
                test_mapping=instance
            )
            list(parameter_mappings.select_for_update().values_list("pk", flat=True))
            parameter_mappings.update(**reset_values)

    def _workflow_transition(self, transition):
        role = getattr(self.request.user, "role", None)

        allowed_roles = {
            "submit": ("lab",),
            "verify": ("lab",),
            "approve": ("admin",),
        }

        if role not in allowed_roles[transition]:
            raise PermissionDenied(
                "You do not have permission to perform this configuration action."
            )

        candidate = self.get_object()

        with transaction.atomic():
            instance, ancestors = self._lock_configuration_chain(candidate)
            Status = instance.ConfigurationStatus

            if not instance.active:
                raise ValidationError(
                    "Inactive configuration cannot enter the approval workflow."
                )

            if transition == "submit":
                if instance.configuration_status != Status.DRAFT:
                    raise ValidationError(
                        "Only draft configuration can be submitted."
                    )

                instance.configuration_status = Status.PENDING_VERIFICATION
                instance.verified_by = None
                instance.verified_at = None
                instance.approved_by = None
                instance.approved_at = None

            elif transition == "verify":
                if instance.configuration_status != Status.PENDING_VERIFICATION:
                    raise ValidationError(
                        "Only submitted configuration can be verified."
                    )

                instance.configuration_status = Status.VERIFIED
                instance.verified_by = self.request.user
                instance.verified_at = timezone.now()
                instance.approved_by = None
                instance.approved_at = None

            elif transition == "approve":
                if instance.configuration_status != Status.VERIFIED:
                    raise ValidationError(
                        "Only verified configuration can be approved."
                    )

                for parent in ancestors:
                    if (
                        not parent.active
                        or parent.configuration_status != Status.APPROVED
                    ):
                        raise ValidationError(
                            "Every parent configuration must be active and approved first."
                        )

                instance.configuration_status = Status.APPROVED
                instance.approved_by = self.request.user
                instance.approved_at = timezone.now()

            update_fields = [
                "configuration_status",
                "verified_by",
                "verified_at",
                "approved_by",
                "approved_at",
                "updated_at",
            ]

            if isinstance(instance, LabAnalyzer):
                instance.updated_by = self.request.user
                update_fields.append("updated_by")

            instance.save(update_fields=update_fields)

        return Response(self.get_serializer(instance).data)

    def _save_configuration_update(self, serializer, **extra):
        candidate = serializer.instance

        with transaction.atomic():
            instance, _ancestors = self._lock_configuration_chain(candidate)

            # Mapping identity is immutable. Deactivate and create a new
            # mapping when its analyzer/test/parameter association changes.
            immutable_relations = {
                LabAnalyzerTestMapping: ("analyzer",),
                LabAnalyzerParameterMapping: ("test_mapping", "parameter"),
            }

            for field_name in immutable_relations.get(type(instance), ()):
                if field_name in serializer.validated_data:
                    current_value = getattr(instance, field_name)
                    new_value = serializer.validated_data[field_name]

                    if getattr(current_value, "pk", current_value) != getattr(
                        new_value, "pk", new_value
                    ):
                        raise ValidationError({
                            field_name: (
                                "This mapping relationship cannot be changed. "
                                "Deactivate the old mapping and create a new one."
                            )
                        })

            changed = any(
                getattr(instance, field_name) != value
                for field_name, value in serializer.validated_data.items()
            )

            # Ensure DRF saves against the freshly locked row, not the
            # originally fetched, unlocked instance.
            serializer.instance = instance

            if changed:
                serializer.save(
                    configuration_status=instance.ConfigurationStatus.DRAFT,
                    verified_by=None,
                    verified_at=None,
                    approved_by=None,
                    approved_at=None,
                    **extra,
                )
                self._reset_descendant_workflows(instance)
            else:
                serializer.save(**extra)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._workflow_transition("submit")

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        return self._workflow_transition("verify")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._workflow_transition("approve")


class LabAnalyzerViewSet(LabConfigurationWorkflowMixin, viewsets.ModelViewSet):

    serializer_class = LabAnalyzerSerializer
    permission_classes = [IsAuthenticated, IsLabConfigurationReadOnly]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            return LabAnalyzer.objects.none()

        return LabAnalyzer.objects.filter(
            facility_id=facility_id
        ).select_related(
            "facility",
            "created_by",
            "updated_by",
        )

    def perform_create(self, serializer):
        facility = getattr(self.request.user, "facility", None)

        if facility is None:
            raise ValidationError({
                "facility": "Your user account is not assigned to a facility."
            })

        serializer.save(
            facility=facility,
            created_by=self.request.user,
        )

    def perform_update(self, serializer):
        self._save_configuration_update(
            serializer,
            updated_by=self.request.user,
        )

    def destroy(self, request, *args, **kwargs):
        analyzer = self.get_object()
        analyzer.active = False
        analyzer.status = LabAnalyzer.Status.INACTIVE
        analyzer.updated_by = request.user
        analyzer.save(update_fields=[
            "active",
            "status",
            "updated_by",
            "updated_at",
        ])
        return Response({
            "detail": "Analyzer deactivated. Historical mappings were retained."
        })


class LabAnalyzerTestMappingViewSet(LabConfigurationWorkflowMixin, viewsets.ModelViewSet):

    serializer_class = LabAnalyzerTestMappingSerializer
    permission_classes = [IsAuthenticated, IsLabConfigurationReadOnly]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            return LabAnalyzerTestMapping.objects.none()

        return LabAnalyzerTestMapping.objects.filter(
            analyzer__facility_id=facility_id
        ).select_related(
            "analyzer",
            "test",
        )

    def perform_update(self, serializer):
        self._save_configuration_update(serializer)

    def destroy(self, request, *args, **kwargs):
        mapping = self.get_object()
        mapping.active = False
        mapping.save(update_fields=["active", "updated_at"])
        return Response({"detail": "Analyzer test mapping deactivated."})


class LabAnalyzerParameterMappingViewSet(LabConfigurationWorkflowMixin, viewsets.ModelViewSet):

    serializer_class = LabAnalyzerParameterMappingSerializer
    permission_classes = [IsAuthenticated, IsLabConfigurationReadOnly]

    def get_queryset(self):
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            return LabAnalyzerParameterMapping.objects.none()

        return LabAnalyzerParameterMapping.objects.filter(
            test_mapping__analyzer__facility_id=facility_id
        ).select_related(
            "test_mapping__analyzer",
            "test_mapping__test",
            "parameter",
        )

    def perform_update(self, serializer):
        self._save_configuration_update(serializer)

    def destroy(self, request, *args, **kwargs):
        mapping = self.get_object()
        mapping.active = False
        mapping.save(update_fields=["active", "updated_at"])
        return Response({
            "detail": "Analyzer parameter mapping deactivated."
        })

