from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.models import Facility
from apps.supply_chain.models import InventoryItem, StoreLocation
from apps.supply_chain.services import issue_stock

from .models import LabReagentConsumption


@transaction.atomic
def consume_lab_reagent(
    *,
    facility,
    user,
    item_id,
    location_id,
    quantity,
    idempotency_key,
    notes="",
):
    """
    Record actual Laboratory reagent consumption.

    Supply Chain remains authoritative for stock deductions,
    batch allocations, StockIssue and StockLedger entries.
    """

    if facility is None or getattr(facility, "pk", None) is None:
        raise ValidationError(
            {"facility": "Your account must be assigned to a facility."}
        )

    if user is None or not getattr(user, "is_authenticated", False):
        raise ValidationError({"user": "An authenticated user is required."})

    if getattr(user, "facility_id", None) != facility.pk:
        raise ValidationError({
            "facility": "The authenticated user does not belong to this facility."
        })

    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise ValidationError({"quantity": "Quantity must be a positive whole number."})

    notes = str(notes or "").strip()[:255]

    # Serialize consumption attempts within a facility. This makes
    # the idempotency check and subsequent stock deduction one sequence.
    try:
        locked_facility = Facility.objects.select_for_update().get(
            pk=facility.pk
        )
    except Facility.DoesNotExist:
        raise ValidationError({"facility": "Facility was not found."})

    existing = (
        LabReagentConsumption.objects
        .select_related("stock_issue", "item", "location")
        .filter(
            facility=locked_facility,
            idempotency_key=idempotency_key,
        )
        .first()
    )

    if existing is not None:
        same_request = (
            existing.item_id == item_id
            and existing.location_id == location_id
            and existing.quantity == quantity
            and existing.notes == notes
        )

        if not same_request:
            raise ValidationError({
                "idempotency_key": (
                    "This key has already been used for a different "
                    "consumption request."
                )
            })

        return existing, True

    item = (
        InventoryItem.objects
        .filter(
            facility_id=locked_facility.pk,
            pk=item_id,
            category=InventoryItem.Category.REAGENT,
        )
        .first()
    )
    if item is None:
        raise ValidationError({
            "item_id": "Select a Laboratory reagent belonging to your facility."
        })

    location = (
        StoreLocation.objects
        .filter(
            facility_id=locked_facility.pk,
            pk=location_id,
            location_type=StoreLocation.LocationType.LABORATORY,
            is_active=True,
        )
        .first()
    )
    if location is None:
        raise ValidationError({
            "location_id": (
                "Select an active Laboratory store belonging to your facility."
            )
        })

    # This creates one StockIssue, allocates eligible batches in FEFO
    # order, deducts their quantities and posts one issue ledger entry.
    # Unknown-expiry batches remain excluded, matching the Lab stock view.
    stock_issue = issue_stock(
        facility=locked_facility,
        location=location,
        items=[
            {
                "item": item,
                "quantity_issued": quantity,
            }
        ],
        issued_by=user,
        issued_to="Laboratory reagent consumption",
        exclude_unknown_expiry=True,
    )

    # This record and the Supply Chain issue share the outer transaction.
    # If this insert fails, the stock issue and its deductions roll back.
    consumption = LabReagentConsumption.objects.create(
        facility=locked_facility,
        item=item,
        location=location,
        quantity=quantity,
        idempotency_key=idempotency_key,
        stock_issue=stock_issue,
        consumed_by=user,
        notes=notes,
    )
    return consumption, False
