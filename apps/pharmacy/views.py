from django.db import transaction
from django.db.models import Q, OuterRef, Subquery, Exists, Sum, F, Value, IntegerField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from apps.core.permissions import IsDoctor, IsPharmacy
from apps.clinical.models import Prescription, Treatment
from apps.pharmacy.models import Dispensing, PrescriptionReview, Drug, DrugInventoryMapping
from apps.pharmacy.serializers import (
    DrugCatalogueSerializer,
    PharmacyQueueSerializer,
    PrescriptionQueueSerializer,
    PharmacyStockSerializer,
    PharmacyDispensingSerializer,
)
from apps.supply_chain.models import (
    InventoryItem,
    InventoryPrice,
    StockBatch,
    StoreLocation,
)
from apps.supply_chain.services import issue_stock


def _prescription_review_snapshot(prescription):
    """
    Return the clinically relevant prescription state for review validation.
    Automatically changing timestamps are deliberately excluded.
    """
    return {
        "encounter_id": prescription.encounter_id,
        "patient_id": prescription.patient_id,
        "facility_id": prescription.facility_id,
        "drug": prescription.drug,
        "strength": prescription.strength,
        "dose": prescription.dose,
        "unit": prescription.unit,
        "route": prescription.route,
        "frequency": prescription.frequency,
        "duration_days": prescription.duration_days,
        "quantity": prescription.quantity,
        "indication": prescription.indication,
        "instructions": prescription.instructions,
        "generic_substitution": prescription.generic_substitution,
        "prescribed_by_id": prescription.prescribed_by_id,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsPharmacy])
def pharmacy_queue(request):
    """
    Return facility-scoped legacy treatments and structured prescriptions.

    Prescription remaining quantities are calculated cumulatively from
    pharmacy dispensing records to support safe partial fills.
    """
    facility = getattr(request.user, "facility", None)

    if facility is None:
        return Response([])

    dispensed_treatments = Dispensing.objects.filter(
        treatment_id=OuterRef("pk"),
    )

    treatments = (
        Treatment.objects
        .select_related(
            "encounter",
            "encounter__patient",
            "prescribed_by",
        )
        .filter(encounter__facility=facility)
        .filter(~Exists(dispensed_treatments))
        .order_by("-prescribed_at")
    )

    treatment_data = PharmacyQueueSerializer(
        treatments,
        many=True,
    ).data

    for item in treatment_data:
        item["record_type"] = "TREATMENT"

    latest_reviews = (
        PrescriptionReview.objects
        .filter(
            prescription_id=OuterRef("pk"),
            facility=facility,
        )
        .order_by("-reviewed_at", "-id")
    )

    prescriptions = (
        Prescription.objects
        .select_related(
            "patient",
            "encounter",
            "prescribed_by",
        )
        .annotate(
            review_decision=Subquery(
                latest_reviews.values("decision")[:1]
            ),
            review_notes=Subquery(
                latest_reviews.values("notes")[:1]
            ),
            reviewed_at=Subquery(
                latest_reviews.values("reviewed_at")[:1]
            ),
            reviewed_by=Subquery(
                latest_reviews.values("pharmacist_id")[:1]
            ),
            approved_inventory_item=Subquery(
                latest_reviews.values("approved_inventory_item_id")[:1]
            ),
            approved_item_name=Subquery(
                latest_reviews.values("approved_item_name")[:1]
            ),
            approved_item_unit=Subquery(
                latest_reviews.values("approved_item_unit")[:1]
            ),
            is_substitution=Subquery(
                latest_reviews.values("is_substitution")[:1]
            ),
            substitution_reason=Subquery(
                latest_reviews.values("substitution_reason")[:1]
            ),
        )
        .filter(
            facility=facility,
            status__in=[
                "PENDING_PHARMACY",
                "PARTIALLY_DISPENSED",
            ],
        )
        .annotate(
            remaining_quantity=(
                F("quantity")
                - Coalesce(
                    Sum("dispensing_records__quantity_dispensed"),
                    Value(0),
                    output_field=IntegerField(),
                )
            )
        )
        .filter(remaining_quantity__gt=0)
        .order_by("-prescribed_at", "-id")
    )

    prescription_data = PrescriptionQueueSerializer(
        prescriptions,
        many=True,
    ).data

    combined = list(treatment_data) + list(prescription_data)
    combined.sort(
        key=lambda item: item.get("prescribed_at") or "",
        reverse=True,
    )

    return Response(combined)

@api_view(["GET"])
@permission_classes([IsAuthenticated, IsPharmacy])
def pharmacy_stock(request):
    """
    Return available stock from Supply Chain for the
    authenticated user's facility, restricted to Pharmacy stores.

    Selling price comes from the active InventoryPrice for the
    same facility, item, and Pharmacy location.
    """

    facility = getattr(request.user, "facility", None)

    if facility is None:
        return Response(
            {
                "error": (
                    "Your user account is not assigned "
                    "to a facility."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    now = timezone.now()

    current_selling_price = (
        InventoryPrice.objects
        .filter(
            facility=facility,
            item=OuterRef("item"),
            location=OuterRef("location"),
            is_active=True,
            effective_from__lte=now,
        )
        .filter(
            Q(effective_to__isnull=True)
            | Q(effective_to__gt=now)
        )
        .order_by(
            "-effective_from",
            "-created_at",
            "-id",
        )
        .values("selling_price")[:1]
    )

    queryset = (
        StockBatch.objects
        .select_related(
            "item",
            "location",
        )
        .filter(
            facility=facility,
            location__facility=facility,
            location__location_type=StoreLocation.LocationType.PHARMACY,
            location__is_active=True,
            quantity_available__gt=0,
        )
        .annotate(
            selling_price=Subquery(current_selling_price),
        )
        .order_by(
            "item__name",
            "expiry_date",
            "created_at",
            "id",
        )
    )

    search = request.query_params.get("search", "").strip()

    if search:
        queryset = queryset.filter(
            Q(item__name__icontains=search)
            | Q(item__category__icontains=search)
            | Q(batch_number__icontains=search)
        )

    serializer = PharmacyStockSerializer(
        queryset,
        many=True,
    )

    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsPharmacy])
def dispensing_history(request):
    """
    Return Pharmacy dispensing history for the authenticated
    user's facility.

    Dispensing records are linked to the Supply Chain item,
    stock issue, and pharmacy location for auditability.
    """

    facility = getattr(request.user, "facility", None)

    if facility is None:
        return Response(
            {
                "error": (
                    "Your user account is not assigned "
                    "to a facility."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    queryset = (
        Dispensing.objects
        .select_related(
            "drug",
            "inventory_item",
            "stock_issue",
            "location",
            "dispensed_by",
        )
        .prefetch_related(
            "stock_issue__items__batch_allocations__batch",
        )
        .filter(
            stock_issue__facility=facility,
        )
        .order_by("-dispensed_at")
    )

    serializer = PharmacyDispensingSerializer(
        queryset,
        many=True,
    )

    return Response(serializer.data)

@api_view(["POST"])
@permission_classes([IsAuthenticated, IsPharmacy])
def dispense_drug(request):
    """
    Dispense legacy treatments or structured prescriptions through
    the shared Supply Chain stock service.

    Prescription dispensing supports partial fills and protects
    cumulative quantities through transactional row locking.
    """
    facility = getattr(request.user, "facility", None)

    if facility is None:
        return Response(
            {
                "error": (
                    "Your user account is not assigned "
                    "to a facility."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    treatment_id = request.data.get("treatment_id")
    prescription_id = request.data.get("prescription_id")
    inventory_item_id = request.data.get("inventory_item")
    location_id = request.data.get("location")
    quantity = request.data.get("quantity")

    has_treatment = treatment_id not in (None, "")
    has_prescription = prescription_id not in (None, "")

    if has_treatment == has_prescription:
        return Response(
            {
                "error": (
                    "Provide exactly one of treatment_id "
                    "or prescription_id."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not inventory_item_id:
        return Response(
            {"error": "inventory_item is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not location_id:
        return Response(
            {"error": "location is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        return Response(
            {"error": "quantity must be a positive integer."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if quantity <= 0:
        return Response(
            {"error": "quantity must be greater than zero."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    treatment = None

    if has_treatment:
        treatment = (
            Treatment.objects
            .select_related("encounter")
            .filter(
                id=treatment_id,
                encounter__facility=facility,
            )
            .first()
        )

        if treatment is None:
            return Response(
                {"error": "The selected treatment does not exist."},
                status=status.HTTP_404_NOT_FOUND,
            )

    inventory_item = (
        InventoryItem.objects
        .filter(
            id=inventory_item_id,
            facility=facility,
            category=InventoryItem.Category.DRUG,
        )
        .first()
    )

    if inventory_item is None:
        return Response(
            {
                "error": (
                    "The selected inventory item does not "
                    "belong to your facility."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    location = (
        StoreLocation.objects
        .filter(
            id=location_id,
            facility=facility,
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )
        .first()
    )

    if location is None:
        return Response(
            {
                "error": (
                    "The selected location is not an active "
                    "Pharmacy Store for your facility."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    now = timezone.now()

    selling_price = (
        InventoryPrice.objects
        .filter(
            facility=facility,
            item=inventory_item,
            location=location,
            is_active=True,
            effective_from__lte=now,
        )
        .filter(
            Q(effective_to__isnull=True)
            | Q(effective_to__gt=now)
        )
        .order_by(
            "-effective_from",
            "-created_at",
            "-id",
        )
        .values_list("selling_price", flat=True)
        .first()
    )

    if selling_price is None:
        return Response(
            {
                "error": (
                    "No active selling price is configured for "
                    "this item in the selected Pharmacy Store."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        prescription = None
        issued_to = f"Treatment {treatment.id}" if treatment else None

        if has_prescription:
            prescription = (
                Prescription.objects
                .select_for_update()
                .filter(
                    id=prescription_id,
                    facility=facility,
                )
                .first()
            )

            if prescription is None:
                return Response(
                    {
                        "error": (
                            "The selected prescription does not exist."
                        )
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            if prescription.status == "CANCELLED":
                return Response(
                    {"error": "Cancelled prescriptions cannot be dispensed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if prescription.status not in (
                "PENDING_PHARMACY",
                "PARTIALLY_DISPENSED",
            ):
                return Response(
                    {
                        "error": (
                            "The selected prescription is not "
                            "available for dispensing."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            latest_review = (
                PrescriptionReview.objects
                .filter(
                    prescription=prescription,
                    facility=facility,
                )
                .order_by("-reviewed_at", "-id")
                .first()
            )

            if (
                latest_review is None
                or latest_review.decision
                != PrescriptionReview.Decision.APPROVED
            ):
                return Response(
                    {
                        "error": (
                            "A current pharmacist APPROVED review "
                            "is required before dispensing."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            current_snapshot = _prescription_review_snapshot(
                prescription
            )

            if latest_review.prescription_snapshot != current_snapshot:
                return Response(
                    {
                        "error": (
                            "The prescription has changed since pharmacist "
                            "review. A new review is required."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if (
                latest_review.approved_inventory_item_id is None
                or latest_review.approved_inventory_item_id != inventory_item.id
            ):
                return Response(
                    {
                        "error": (
                            "The selected stock item does not match the "
                            "medicine approved by the pharmacist. A new "
                            "review is required before dispensing."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            already_dispensed = (
                prescription.dispensing_records.aggregate(
                    total=Sum("quantity_dispensed")
                )["total"]
                or 0
            )

            remaining_quantity = (
                prescription.quantity - already_dispensed
            )

            if remaining_quantity <= 0:
                return Response(
                    {
                        "error": (
                            "This prescription has already been "
                            "fully dispensed."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if quantity > remaining_quantity:
                return Response(
                    {
                        "error": (
                            f"Requested quantity exceeds the "
                            f"remaining prescription quantity "
                            f"({remaining_quantity})."
                        ),
                        "remaining_quantity": remaining_quantity,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            issued_to = f"Prescription {prescription.id}"

        issue = issue_stock(
            facility=facility,
            location=location,
            items=[
                {
                    "item": inventory_item,
                    "quantity_issued": quantity,
                }
            ],
            issued_by=request.user,
            issued_to=issued_to,
            exclude_unknown_expiry=True,
        )

        dispensing = Dispensing.objects.create(
            treatment_id=treatment.id if treatment else None,
            prescription=prescription,
            inventory_item=inventory_item,
            stock_issue=issue,
            location=location,
            quantity_dispensed=quantity,
            selling_price=selling_price,
            dispensed_by=request.user,
        )

        if prescription is not None:
            cumulative_dispensed = already_dispensed + quantity

            if cumulative_dispensed >= prescription.quantity:
                prescription.status = "DISPENSED"
            else:
                prescription.status = "PARTIALLY_DISPENSED"

            prescription.save(
                update_fields=["status", "updated_at"]
            )

    serializer = PharmacyDispensingSerializer(
        dispensing,
        context={"request": request},
    )

    return Response(
        serializer.data,
        status=status.HTTP_201_CREATED,
    )

@api_view(["POST"])
@permission_classes([IsAuthenticated, IsPharmacy])
def review_prescription(request, prescription_id):
    """
    Append a pharmacist review decision for a facility-scoped prescription.
    The prescription itself is never modified by this endpoint.
    """
    facility = getattr(request.user, "facility", None)

    if facility is None:
        return Response(
            {"error": "Your user account is not assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    decision = request.data.get("decision")
    notes = request.data.get("notes", "")

    allowed_decisions = {
        PrescriptionReview.Decision.APPROVED,
        PrescriptionReview.Decision.QUERY,
        PrescriptionReview.Decision.REJECTED,
    }

    if decision not in allowed_decisions:
        return Response(
            {
                "error": (
                    "decision must be APPROVED, QUERY, or REJECTED."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not isinstance(notes, str):
        return Response(
            {"error": "notes must be a string."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    notes = notes.strip()

    if decision in {
        PrescriptionReview.Decision.QUERY,
        PrescriptionReview.Decision.REJECTED,
    } and not notes:
        return Response(
            {
                "error": (
                    "Notes are required for QUERY and REJECTED decisions."
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        prescription = (
            Prescription.objects
            .select_for_update()
            .filter(
                id=prescription_id,
                facility=facility,
            )
            .first()
        )

        if prescription is None:
            return Response(
                {"error": "The selected prescription does not exist."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if prescription.status not in (
            "PENDING_PHARMACY",
            "PARTIALLY_DISPENSED",
        ):
            return Response(
                {
                    "error": (
                        "Only pending or partially dispensed "
                        "prescriptions can be reviewed."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        already_dispensed = (
            prescription.dispensing_records.aggregate(
                total=Sum("quantity_dispensed")
            )["total"]
            or 0
        )

        if already_dispensed >= prescription.quantity:
            return Response(
                {"error": "This prescription has already been fully dispensed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        approved_item = None
        approved_item_name = ""
        approved_item_unit = ""
        is_substitution = False
        substitution_reason = ""

        if decision == PrescriptionReview.Decision.APPROVED:
            item_id = request.data.get("inventory_item")
            is_substitution = request.data.get("is_substitution", False)
            substitution_reason = request.data.get("substitution_reason", "")

            if (
                not isinstance(item_id, int)
                or isinstance(item_id, bool)
                or item_id <= 0
            ):
                return Response(
                    {"error": "A valid inventory_item ID is required for approval."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not isinstance(is_substitution, bool):
                return Response(
                    {"error": "is_substitution must be a boolean."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not isinstance(substitution_reason, str):
                return Response(
                    {"error": "substitution_reason must be a string."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            substitution_reason = substitution_reason.strip()

            if is_substitution and not substitution_reason:
                return Response(
                    {"error": "A reason is required when approving a substitution."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not is_substitution and substitution_reason:
                return Response(
                    {"error": "substitution_reason is only valid when is_substitution is true."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            approved_item = InventoryItem.objects.filter(
                id=item_id,
                facility=prescription.facility,
                category=InventoryItem.Category.DRUG,
            ).first()

            if approved_item is None:
                return Response(
                    {
                        "error": (
                            "The selected stock item must be a DRUG item "
                            "belonging to this prescription's facility."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            approved_item_name = approved_item.name
            approved_item_unit = approved_item.unit

        review = PrescriptionReview.objects.create(
            prescription=prescription,
            facility=facility,
            pharmacist=request.user,
            decision=decision,
            notes=notes,
            prescription_snapshot=_prescription_review_snapshot(
                prescription
            ),
            approved_inventory_item=approved_item,
            approved_item_name=approved_item_name,
            approved_item_unit=approved_item_unit,
            is_substitution=is_substitution,
            substitution_reason=substitution_reason,
        )

    return Response(
        {
            "id": review.id,
            "prescription_id": review.prescription_id,
            "decision": review.decision,
            "notes": review.notes,
            "approved_inventory_item": review.approved_inventory_item_id,
            "approved_item_name": review.approved_item_name,
            "approved_item_unit": review.approved_item_unit,
            "is_substitution": review.is_substitution,
            "substitution_reason": review.substitution_reason,
            "reviewed_by": review.pharmacist_id,
            "reviewed_at": review.reviewed_at,
            "message": "Pharmacist review recorded.",
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "POST", "PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def pharmacy_drug_catalogue(request):
    if request.method == "GET":
        if request.user.role not in ("doctor", "pharmacy"):
            return Response(
                {"detail": "You do not have permission to view the drug catalogue."},
                status=status.HTTP_403_FORBIDDEN,
            )

        drugs = Drug.objects.filter(is_active=True)
        search = request.query_params.get("search", "").strip()
        if search:
            drugs = drugs.filter(
                Q(name__icontains=search)
                | Q(generic_name__icontains=search)
                | Q(strength__icontains=search)
                | Q(form__icontains=search)
            )
        drugs = drugs.order_by("name", "strength", "id")
        return Response(DrugCatalogueSerializer(drugs, many=True).data)

    if request.user.role != "admin":
        return Response(
            {"detail": "Only administrators can register or update catalogue drugs."},
            status=status.HTTP_403_FORBIDDEN,
        )

    if request.method == "POST":
        serializer = DrugCatalogueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    drug_id = request.data.get("drug_id") or request.query_params.get("drug_id")
    if not drug_id:
        return Response(
            {"detail": "drug_id is required when updating a catalogue drug."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        drug = Drug.objects.get(pk=drug_id)
    except (Drug.DoesNotExist, ValueError, TypeError):
        return Response(
            {"detail": "Drug catalogue record not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    serializer = DrugCatalogueSerializer(
        drug,
        data=request.data,
        partial=(request.method == "PATCH"),
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)

@api_view(["GET"])
@permission_classes([IsAuthenticated, IsPharmacy])
def pharmacy_mapping_inventory_items(request):
    """Return only this facility's drug inventory items for mapping."""
    facility = getattr(request.user, "facility", None)
    if facility is None:
        return Response(
            {"error": "Your user account is not assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    items = (
        InventoryItem.objects
        .filter(facility=facility, category=InventoryItem.Category.DRUG)
        .order_by("name", "id")
        .values("id", "name", "category", "unit")
    )
    return Response(list(items))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsPharmacy])
def pharmacy_drug_mappings(request):
    """
    List or create facility-scoped clinical-to-inventory drug mappings.

    New mappings are always inactive and require a separate approval action.
    """
    facility = getattr(request.user, "facility", None)
    if facility is None:
        return Response(
            {"error": "Your account must be assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    mappings = (
        DrugInventoryMapping.objects
        .filter(facility=facility)
        .select_related("drug", "inventory_item", "approved_by")
        .order_by("drug__name", "inventory_item__name", "id")
    )

    if request.method == "GET":
        return Response([
            {
                "id": mapping.id,
                "drug_id": mapping.drug_id,
                "drug_name": mapping.drug.name,
                "generic_name": mapping.drug.generic_name,
                "strength": mapping.drug.strength,
                "form": mapping.drug.form,
                "inventory_item_id": mapping.inventory_item_id,
                "inventory_item_name": mapping.inventory_item.name,
                "inventory_item_unit": mapping.inventory_item.unit,
                "is_active": mapping.is_active,
                "approved_by_id": mapping.approved_by_id,
                "approved_at": mapping.approved_at,
                "created_at": mapping.created_at,
            }
            for mapping in mappings
        ])

    forbidden_fields = {"facility", "facility_id", "is_active", "approved_by",
                         "approved_by_id", "approved_at"}
    supplied_forbidden = forbidden_fields.intersection(request.data.keys())
    if supplied_forbidden:
        return Response(
            {
                "error": "Facility and approval fields are managed by the server.",
                "fields": sorted(supplied_forbidden),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    drug_id = request.data.get("drug_id")
    inventory_item_id = request.data.get("inventory_item_id")
    if not drug_id or not inventory_item_id:
        return Response(
            {"error": "drug_id and inventory_item_id are required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        drug = Drug.objects.get(pk=drug_id, is_active=True)
    except (Drug.DoesNotExist, ValueError, TypeError):
        return Response(
            {"error": "An active clinical drug with that ID was not found."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        inventory_item = InventoryItem.objects.get(
            pk=inventory_item_id,
            facility=facility,
            category=InventoryItem.Category.DRUG,
        )
    except (InventoryItem.DoesNotExist, ValueError, TypeError):
        return Response(
            {"error": "A DRUG inventory item in your facility was not found."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if mappings.filter(
        drug=drug,
        inventory_item=inventory_item,
    ).exists():
        return Response(
            {"error": "This drug-to-inventory mapping already exists."},
            status=status.HTTP_409_CONFLICT,
        )

    mapping = DrugInventoryMapping.objects.create(
        facility=facility,
        drug=drug,
        inventory_item=inventory_item,
        is_active=False,
        approved_by=None,
        approved_at=None,
    )

    return Response(
        {
            "id": mapping.id,
            "drug_id": mapping.drug_id,
            "drug_name": drug.name,
            "inventory_item_id": mapping.inventory_item_id,
            "inventory_item_name": inventory_item.name,
            "is_active": mapping.is_active,
            "approved_by_id": mapping.approved_by_id,
            "approved_at": mapping.approved_at,
            "message": "Mapping created inactive; pharmacist approval is required.",
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsPharmacy])
def deactivate_drug_mapping(request, mapping_id):
    """
    Deactivate a facility-scoped drug mapping while preserving its
    last approval metadata for traceability.
    """
    facility = getattr(request.user, "facility", None)
    if facility is None:
        return Response(
            {"error": "Your account must be assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    with transaction.atomic():
        try:
            mapping = (
                DrugInventoryMapping.objects
                .select_for_update()
                .select_related("drug", "inventory_item")
                .get(pk=mapping_id, facility=facility)
            )
        except DrugInventoryMapping.DoesNotExist:
            return Response(
                {"error": "Drug mapping was not found in your facility."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not mapping.is_active:
            return Response(
                {
                    "id": mapping.id,
                    "is_active": False,
                    "approved_by_id": mapping.approved_by_id,
                    "approved_at": mapping.approved_at,
                    "message": "Mapping is already inactive.",
                },
                status=status.HTTP_200_OK,
            )

        mapping.is_active = False
        mapping.save(update_fields=["is_active"])

    return Response(
        {
            "id": mapping.id,
            "drug_id": mapping.drug_id,
            "drug_name": mapping.drug.name,
            "inventory_item_id": mapping.inventory_item_id,
            "inventory_item_name": mapping.inventory_item.name,
            "is_active": False,
            "approved_by_id": mapping.approved_by_id,
            "approved_at": mapping.approved_at,
            "message": "Drug mapping deactivated.",
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsPharmacy])
def approve_drug_mapping(request, mapping_id):
    """
    Activate a facility-scoped drug mapping through pharmacist approval.
    Approval metadata is always assigned by the server.
    """
    facility = getattr(request.user, "facility", None)
    if facility is None:
        return Response(
            {"error": "Your account must be assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    with transaction.atomic():
        try:
            mapping = (
                DrugInventoryMapping.objects
                .select_for_update()
                .select_related("drug", "inventory_item")
                .get(pk=mapping_id, facility=facility)
            )
        except DrugInventoryMapping.DoesNotExist:
            return Response(
                {"error": "Drug mapping was not found in your facility."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if mapping.is_active:
            return Response(
                {
                    "id": mapping.id,
                    "is_active": True,
                    "approved_by_id": mapping.approved_by_id,
                    "approved_at": mapping.approved_at,
                    "message": "Mapping is already approved and active.",
                },
                status=status.HTTP_200_OK,
            )

        mapping.is_active = True
        mapping.approved_by = request.user
        mapping.approved_at = timezone.now()
        mapping.save(
            update_fields=["is_active", "approved_by", "approved_at"]
        )

    return Response(
        {
            "id": mapping.id,
            "drug_id": mapping.drug_id,
            "drug_name": mapping.drug.name,
            "inventory_item_id": mapping.inventory_item_id,
            "inventory_item_name": mapping.inventory_item.name,
            "is_active": mapping.is_active,
            "approved_by_id": mapping.approved_by_id,
            "approved_at": mapping.approved_at,
            "message": "Drug mapping approved and activated.",
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsDoctor | IsPharmacy])
def generic_substitution(request):
    """
    Suggest clinically equivalent catalogue entries only when their
    facility mapping, dispensing-eligible stock, and current selling
    price are all verified from Supply Chain.
    """
    facility = getattr(request.user, "facility", None)
    if facility is None:
        return Response(
            {"error": "Your user account is not assigned to a facility."},
            status=status.HTTP_403_FORBIDDEN,
        )

    raw_drug_id = request.data.get("drug_id")
    if isinstance(raw_drug_id, bool):
        raw_drug_id = None
    try:
        drug_id = int(raw_drug_id)
    except (TypeError, ValueError):
        return Response(
            {"error": "A valid drug_id is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if drug_id <= 0:
        return Response(
            {"error": "A valid drug_id is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    drug = Drug.objects.filter(id=drug_id, is_active=True).first()
    if drug is None:
        return Response(
            {"error": "The selected active catalogue medicine was not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    now = timezone.now()
    today = timezone.localdate()

    def eligible_stock_for(clinical_drug):
        mappings = DrugInventoryMapping.objects.filter(
            facility=facility,
            drug=clinical_drug,
            is_active=True,
            approved_by__isnull=False,
            approved_at__isnull=False,
            inventory_item__facility=facility,
            inventory_item__category=InventoryItem.Category.DRUG,
        ).values_list("inventory_item_id", flat=True)

        current_price = (
            InventoryPrice.objects
            .filter(
                facility=facility,
                item_id=OuterRef("item_id"),
                location_id=OuterRef("location_id"),
                is_active=True,
                effective_from__lte=now,
            )
            .filter(
                Q(effective_to__isnull=True)
                | Q(effective_to__gt=now)
            )
            .order_by("-effective_from", "-created_at", "-id")
            .values("selling_price")[:1]
        )

        return (
            StockBatch.objects
            .filter(
                facility=facility,
                item_id__in=mappings,
                item__facility=facility,
                item__category=InventoryItem.Category.DRUG,
                location__facility=facility,
                location__location_type=StoreLocation.LocationType.PHARMACY,
                location__is_active=True,
                quantity_available__gt=0,
                expiry_date__isnull=False,
                expiry_date__gte=today,
            )
            .annotate(selling_price=Subquery(current_price))
            .filter(selling_price__isnull=False)
            .values(
                "item_id",
                "item__name",
                "location_id",
                "location__name",
                "selling_price",
            )
            .annotate(stock=Sum("quantity_available"))
            .order_by("item__name", "location__name", "selling_price")
        )

    selected_stock = list(eligible_stock_for(drug))
    selected_quantity = sum(row["stock"] for row in selected_stock)
    selected_prices = {
        row["selling_price"] for row in selected_stock
    }
    selected_price = (
        selected_stock[0]["selling_price"]
        if len(selected_prices) == 1 and selected_stock
        else None
    )

    alternatives = []
    if drug.generic_name and drug.strength and drug.form:
        candidate_drugs = (
            Drug.objects
            .filter(
                is_active=True,
                generic_name__iexact=drug.generic_name,
                strength=drug.strength,
                form=drug.form,
            )
            .exclude(id=drug.id)
            .order_by("name", "id")
        )

        for candidate in candidate_drugs:
            for stock_row in eligible_stock_for(candidate):
                alternatives.append({
                    "id": candidate.id,
                    "drug_id": candidate.id,
                    "name": candidate.name,
                    "generic_name": candidate.generic_name,
                    "strength": candidate.strength,
                    "form": candidate.form,
                    "inventory_item_id": stock_row["item_id"],
                    "inventory_item_name": stock_row["item__name"],
                    "location_id": stock_row["location_id"],
                    "location": stock_row["location__name"],
                    "stock": stock_row["stock"],
                    "estimated_cost": stock_row["selling_price"],
                })

    return Response({
        "drug_id": drug.id,
        "drug": drug.name,
        "generic_name": drug.generic_name,
        "stock": selected_quantity,
        "estimated_cost": selected_price,
        "alternatives": alternatives,
        "message": (
            "Alternatives are limited to approved facility mappings "
            "with eligible stock and a current Supply Chain price. "
            "No clinical safety assessment or prescription approval "
            "is performed by this endpoint."
        ),
    })
