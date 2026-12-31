from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction, models
from django.utils import timezone
from rest_framework import serializers

from .models import (
    InventoryItem,
    StockBatch,
    StockIssue,
    StockIssueBatchAllocation,
    StockIssueItem,
    StockLedger,
    StoreLocation,
)


def issue_stock(
    *,
    facility,
    location,
    items,
    issued_by,
    issued_to,
    exclude_unknown_expiry=False,
):
    """
    Authoritative atomic Supply Chain stock-out transaction.

    Creates one StockIssue, one StockIssueItem per inventory item,
    exact batch-allocation records, and one StockLedger issue entry
    per item line.
    """

    if facility is None:
        raise serializers.ValidationError(
            "A facility is required to issue stock."
        )

    if location is None:
        raise serializers.ValidationError(
            "A stock location is required."
        )

    location = (
        StoreLocation.objects
        .filter(
            id=location.id,
            facility=facility,
            is_active=True,
        )
        .first()
    )

    if location is None:
        raise serializers.ValidationError(
            "The selected stock location is invalid, inactive, "
            "or does not belong to your facility."
        )

    items = list(items or [])

    if not items:
        raise serializers.ValidationError({
            "items": "At least one stock item is required."
        })

    seen_item_ids = set()

    for item_data in items:
        supplied_item = item_data.get("item")
        quantity = item_data.get("quantity_issued")

        if supplied_item is None or supplied_item.pk is None:
            raise serializers.ValidationError({
                "items": "Each issue line must contain a valid inventory item."
            })

        item = InventoryItem.objects.filter(
            pk=supplied_item.pk,
            facility=facility,
        ).first()

        if item is None:
            raise serializers.ValidationError({
                "items": (
                    "The selected inventory item does not belong "
                    "to your facility or no longer exists."
                )
            })

        item_data["item"] = item

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            raise serializers.ValidationError({
                "items": (
                    f"Issue quantity for {item.name} "
                    "must be a positive whole number."
                )
            })

        if item.pk in seen_item_ids:
            raise serializers.ValidationError({
                "items": (
                    f"{item.name} appears more than once. "
                    "Combine its quantity into one issue line."
                )
            })

        seen_item_ids.add(item.pk)

    with transaction.atomic():
        # Acquire inventory-item locks in a stable order to reduce
        # deadlock risk when concurrent issues contain overlapping items.
        locked_items = {}

        for item_id in sorted(seen_item_ids):
            verified_item = (
                InventoryItem.objects
                .select_for_update()
                .filter(
                    pk=item_id,
                    facility=facility,
                )
                .first()
            )

            if verified_item is None:
                raise serializers.ValidationError({
                    "items": (
                        "An inventory item no longer belongs "
                        "to your facility."
                    )
                })

            locked_items[item_id] = verified_item

        # Keep the submitted issue-line order while using the locked rows.
        for item_data in items:
            item_data["item"] = locked_items[item_data["item"].pk]

        issue = StockIssue.objects.create(
            facility=facility,
            issued_to=issued_to,
            issued_by=issued_by,
            location=location,
        )

        today = timezone.localdate()

        for item_data in items:
            item = item_data["item"]
            quantity = item_data["quantity_issued"]

            batch_queryset = (
                StockBatch.objects
                .select_for_update()
                .filter(
                    facility=facility,
                    location=location,
                    item=item,
                    quantity_available__gt=0,
                )
            )

            if exclude_unknown_expiry:
                batch_queryset = batch_queryset.filter(
                    expiry_date__isnull=False,
                    expiry_date__gte=today,
                )
            else:
                batch_queryset = batch_queryset.filter(
                    models.Q(expiry_date__isnull=True)
                    | models.Q(expiry_date__gte=today)
                )

            batches = list(
                batch_queryset.order_by(
                    "expiry_date",
                    "created_at",
                    "id",
                )
            )

            available_stock = sum(
                batch.quantity_available
                for batch in batches
            )

            if quantity > available_stock:
                raise serializers.ValidationError({
                    "items": (
                        f"Insufficient stock for {item.name}. "
                        f"Available: {available_stock}, "
                        f"requested: {quantity}."
                    )
                })

            issue_item = StockIssueItem.objects.create(
                issue=issue,
                facility=facility,
                item=item,
                quantity_issued=quantity,
            )

            remaining = quantity
            total_cost = Decimal("0.00")

            for batch in batches:
                if remaining == 0:
                    break

                deducted = min(
                    batch.quantity_available,
                    remaining,
                )

                total_cost += Decimal(deducted) * batch.unit_cost

                batch.quantity_available -= deducted
                batch.save(
                    update_fields=["quantity_available"]
                )

                StockIssueBatchAllocation.objects.create(
                    facility=facility,
                    issue_item=issue_item,
                    batch=batch,
                    quantity_issued=deducted,
                )

                remaining -= deducted

            if remaining != 0:
                # Defensive guard: transaction.atomic() rolls back
                # the issue, item, allocations and batch deductions.
                raise serializers.ValidationError({
                    "items": (
                        f"Could not fully allocate stock for {item.name}."
                    )
                })

            unit_cost = (
                total_cost / Decimal(quantity)
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )

            StockLedger.objects.create(
                item=item,
                transaction_type=StockLedger.TransactionType.ISSUE,
                quantity=-quantity,
                cost_price=unit_cost,
                reference=f"ISSUE-{issue.id}",
                performed_by=issued_by,
                facility=facility,
                location=location,
            )

        return issue


def post_issue(issue):
    """
    Compatibility wrapper for existing callers.

    New stock issues should use issue_stock() directly.
    """
    for item in issue.items.all():
        StockLedger.objects.create(
            item=item.item,
            transaction_type=StockLedger.TransactionType.ISSUE,
            quantity=-item.quantity_issued,
            reference=f"ISSUE-{issue.id}",
            performed_by=issue.issued_by,
            facility=issue.facility,
            location=issue.location,
        )


def post_receipt(receipt):
    """
    Legacy receipt ledger helper.

    Existing receipt transaction logic remains unchanged for now.
    """
    for item in receipt.items.all():
        StockLedger.objects.create(
            item=item.item,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            quantity=item.quantity_received,
            reference=f"RECEIPT-{receipt.id}",
            performed_by=receipt.received_by,
            facility=receipt.facility,
        )
