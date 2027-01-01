from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied
from django.db import transaction
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from django.utils import timezone

from .models import (
    InventoryItem,
    Supplier,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    PurchaseOrder,
    PurchaseOrderItem,
    StockReceipt,
    StockIssue,
    StockBatch,
    StockAdjustment,
    StockLedger,
    StoreLocation,
    StockTransfer,
    InventoryPrice,
)

from .serializers import (
    InventoryItemSerializer,
    SupplierSerializer,
    PurchaseRequisitionSerializer,
    PurchaseOrderSerializer,
    StockReceiptSerializer,
    StockIssueSerializer,
    StockAdjustmentSerializer,
    StockLedgerSerializer,
    StoreLocationSerializer,
    PurchaseOrderFromRequisitionSerializer,
    StockTransferSerializer,
    InventoryPriceSerializer,
)

from apps.core.permissions import IsAdmin


class FacilityScopedSupplyChainViewSet(viewsets.ModelViewSet):
    """
    Base ViewSet for Supply Chain records belonging to a facility.

    The facility is always taken from the authenticated user.
    The frontend cannot choose another facility.
    """

    permission_classes = [IsAuthenticated, IsAdmin]

    def get_user_facility(self):
        return getattr(self.request.user, "facility", None)

    def get_queryset(self):
        facility = self.get_user_facility()

        if facility is None:
            return self.queryset.none()

        return self.queryset.filter(facility=facility)

    def perform_create(self, serializer):
        facility = self.get_user_facility()

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        serializer.save(facility=facility)

class StoreLocationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = StoreLocation.objects.all()
    serializer_class = StoreLocationSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        facility = getattr(self.request.user, "facility", None)

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        return self.queryset.filter(
            facility=facility,
            is_active=True,
        ).order_by("name")


class SupplierViewSet(FacilityScopedSupplyChainViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer


class InventoryItemViewSet(FacilityScopedSupplyChainViewSet):
    queryset = InventoryItem.objects.all()
    serializer_class = InventoryItemSerializer

class InventoryPriceViewSet(FacilityScopedSupplyChainViewSet):
    """
    Manage selling prices for inventory items by store/location.

    Procurement cost remains on StockBatch.unit_cost.
    Selling price is maintained separately through InventoryPrice.
    """

    queryset = (
        InventoryPrice.objects
        .select_related("item", "location")
        .all()
    )
    serializer_class = InventoryPriceSerializer

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("item", "location")
            .order_by(
                "item__name",
                "location__name",
                "-created_at",
            )
        )

class PurchaseRequisitionViewSet(FacilityScopedSupplyChainViewSet):
    queryset = (
        PurchaseRequisition.objects
        .select_related(
            "department",
            "requested_by",
            "approved_by",
        )
        .prefetch_related(
            "items__item",
        )
        .all()
    )
    serializer_class = PurchaseRequisitionSerializer

    def perform_create(self, serializer):
        facility = self.get_user_facility()

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        serializer.save()

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        requisition = self.get_object()

        if requisition.status != PurchaseRequisition.Status.DRAFT:
            return Response(
                {
                    "detail": (
                        "Only draft requisitions can be submitted."
                    )
                },
                status=400,
            )

        if not requisition.items.exists():
            return Response(
                {
                    "detail": (
                        "A requisition must contain at least one "
                        "item before submission."
                    )
                },
                status=400,
            )

        requisition.status = PurchaseRequisition.Status.SUBMITTED
        requisition.save(update_fields=["status", "updated_at"])

        return Response({
            "status": requisition.status,
            "requisition_no": requisition.requisition_no,
        })

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        requisition = self.get_object()

        submitted_items = request.data.get("items")

        if not isinstance(submitted_items, list) or not submitted_items:
            return Response(
                {
                    "items": (
                        "Approved quantities must be provided for "
                        "all requisition items."
                    )
                },
                status=400,
            )

        with transaction.atomic():
            requisition = (
                PurchaseRequisition.objects
                .select_for_update()
                .get(
                    pk=requisition.pk,
                    facility=request.user.facility,
                )
            )

            if requisition.status != PurchaseRequisition.Status.SUBMITTED:
                return Response(
                    {
                        "detail": (
                            "Only submitted requisitions can be approved."
                        )
                    },
                    status=400,
                )

            requisition_items = list(
                requisition.items.select_for_update().all()
            )

            if len(submitted_items) != len(requisition_items):
                return Response(
                    {
                        "items": (
                            "Approved quantities must be provided for "
                            "every requisition item."
                        )
                    },
                    status=400,
                )

            item_map = {
                item.id: item
                for item in requisition_items
            }

            approved_quantities = {}
            approved_item_ids = set()

            for entry in submitted_items:
                if not isinstance(entry, dict):
                    return Response(
                        {"items": "Each approved item must be an object."},
                        status=400,
                    )

                raw_item_id = entry.get("requisition_item")

                if isinstance(raw_item_id, bool):
                    return Response(
                        {"items": "Invalid requisition item ID."},
                        status=400,
                    )

                try:
                    decimal_item_id = Decimal(str(raw_item_id))

                    if (
                        not decimal_item_id.is_finite()
                        or decimal_item_id != decimal_item_id.to_integral_value()
                    ):
                        raise InvalidOperation

                    requisition_item_id = int(decimal_item_id)

                except (InvalidOperation, TypeError, ValueError, OverflowError):
                    return Response(
                        {
                            "items": (
                                f"Invalid requisition item ID: {raw_item_id}."
                            )
                        },
                        status=400,
                    )

                if requisition_item_id in approved_item_ids:
                    return Response(
                        {
                            "items": (
                                "The same requisition item cannot be "
                                "approved more than once."
                            )
                        },
                        status=400,
                    )

                requisition_item = item_map.get(requisition_item_id)

                if requisition_item is None:
                    return Response(
                        {
                            "items": (
                                f"Requisition item {raw_item_id} "
                                "does not belong to this requisition."
                            )
                        },
                        status=400,
                    )

                raw_quantity = entry.get("quantity_approved")

                try:
                    decimal_quantity = Decimal(str(raw_quantity))

                    if (
                        isinstance(raw_quantity, bool)
                        or not decimal_quantity.is_finite()
                        or decimal_quantity != decimal_quantity.to_integral_value()
                    ):
                        raise InvalidOperation

                    quantity_approved = int(decimal_quantity)

                except (InvalidOperation, TypeError, ValueError, OverflowError):
                    return Response(
                        {
                            "items": (
                                f"Invalid approved quantity for "
                                f"requisition item {requisition_item.id}. "
                                "A whole number is required."
                            )
                        },
                        status=400,
                    )

                if quantity_approved < 1:
                    return Response(
                        {
                            "items": (
                                f"Approved quantity for requisition item "
                                f"{requisition_item.id} must be at least 1."
                            )
                        },
                        status=400,
                    )

                if quantity_approved > requisition_item.quantity_requested:
                    return Response(
                        {
                            "items": (
                                f"Approved quantity for requisition item "
                                f"{requisition_item.id} cannot exceed the "
                                f"requested quantity "
                                f"({requisition_item.quantity_requested})."
                            )
                        },
                        status=400,
                    )

                approved_item_ids.add(requisition_item_id)
                approved_quantities[requisition_item_id] = quantity_approved

            if approved_item_ids != set(item_map.keys()):
                return Response(
                    {
                        "items": (
                            "Approved quantities must be provided for "
                            "every requisition item."
                        )
                    },
                    status=400,
                )

            for item_id, quantity in approved_quantities.items():
                requisition_item = item_map[item_id]
                requisition_item.quantity_approved = quantity
                requisition_item.save(
                    update_fields=["quantity_approved"]
                )

            requisition.status = PurchaseRequisition.Status.APPROVED
            requisition.approved_by = request.user
            requisition.approved_at = timezone.now()
            requisition.rejection_reason = None

            requisition.save(
                update_fields=[
                    "status",
                    "approved_by",
                    "approved_at",
                    "rejection_reason",
                    "updated_at",
                ]
            )

        return Response({
            "status": requisition.status,
            "requisition_no": requisition.requisition_no,
            "approved_by": (
                request.user.get_full_name()
                or request.user.email
            ),
            "approved_at": requisition.approved_at,
            "items": [
                {
                    "requisition_item": item.id,
                    "quantity_requested": item.quantity_requested,
                    "quantity_approved": item.quantity_approved,
                }
                for item in requisition.items.all()
            ],
        })


    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        requisition = self.get_object()

        rejection_reason = str(
            request.data.get("rejection_reason") or ""
        ).strip()

        if not rejection_reason:
            return Response(
                {
                    "rejection_reason": (
                        "A rejection reason is required."
                    )
                },
                status=400,
            )

        with transaction.atomic():
            requisition = (
                PurchaseRequisition.objects
                .select_for_update()
                .get(
                    pk=requisition.pk,
                    facility=request.user.facility,
                )
            )

            if requisition.status != PurchaseRequisition.Status.SUBMITTED:
                return Response(
                    {
                        "detail": (
                            "Only submitted requisitions can be rejected."
                        )
                    },
                    status=400,
                )

            requisition.status = PurchaseRequisition.Status.REJECTED
            requisition.rejection_reason = rejection_reason
            requisition.approved_by = None
            requisition.approved_at = None

            requisition.save(
                update_fields=[
                    "status",
                    "rejection_reason",
                    "approved_by",
                    "approved_at",
                    "updated_at",
                ]
            )

        return Response({
            "status": requisition.status,
            "requisition_no": requisition.requisition_no,
            "rejection_reason": requisition.rejection_reason,
        })

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        requisition = self.get_object()

        if requisition.status != PurchaseRequisition.Status.APPROVED:
            return Response(
                {
                    "detail": (
                        "Only approved requisitions can be converted "
                        "to a purchase order."
                    )
                },
                status=400,
            )

        serializer = PurchaseOrderFromRequisitionSerializer(
            data=request.data,
            context={
                "request": request,
                "requisition": requisition,
            },
        )

        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            requisition = (
                PurchaseRequisition.objects
                .select_for_update()
                .prefetch_related("items__item")
                .get(pk=requisition.pk)
            )

            if requisition.status != PurchaseRequisition.Status.APPROVED:
                return Response(
                    {
                        "detail": (
                            "Only approved requisitions can be converted "
                            "to a purchase order."
                        )
                    },
                    status=400,
                )

            validated_data = serializer.validated_data

            order = PurchaseOrder.objects.create(
                facility=requisition.facility,
                requisition=requisition,
                order_no=validated_data["order_no"],
                supplier=validated_data["supplier"],
                status=PurchaseOrder.Status.DRAFT,
                ordered_by=request.user,
            )

            requisition_items = {
                item.id: item
                for item in requisition.items.all()
            }

            for entry in validated_data["items"]:
                requisition_item = requisition_items[
                    entry["requisition_item"]
                ]

                PurchaseOrderItem.objects.create(
                    order=order,
                    facility=requisition.facility,
                    item=requisition_item.item,
                    quantity=int(entry["quantity"]),
                    unit_price=entry["unit_price"],
                )

            requisition.status = PurchaseRequisition.Status.CONVERTED
            requisition.save(
                update_fields=["status", "updated_at"]
            )

        return Response(
            PurchaseOrderSerializer(
                order,
                context={"request": request},
            ).data,
            status=201,
        )

class PurchaseOrderViewSet(FacilityScopedSupplyChainViewSet):
    queryset = PurchaseOrder.objects.all()
    serializer_class = PurchaseOrderSerializer

    @action(detail=True, methods=["patch"])
    def approve(self, request, pk=None):
        with transaction.atomic():
            order = self.get_queryset().select_for_update().get(
                pk=self.get_object().pk
            )

            allowed_statuses = (
                PurchaseOrder.Status.DRAFT,
                PurchaseOrder.Status.SUBMITTED,
            )

            if order.status not in allowed_statuses:
                return Response(
                    {
                        "detail": (
                            "Only draft or submitted purchase orders "
                            "can be approved."
                        )
                    },
                    status=400,
                )

            if not order.items.exists():
                return Response(
                    {
                        "detail": (
                            "A purchase order must contain at least "
                            "one item before approval."
                        )
                    },
                    status=400,
                )

            order.status = PurchaseOrder.Status.APPROVED
            order.save(update_fields=["status"])

        return Response({"status": "approved"})


class StockReceiptViewSet(FacilityScopedSupplyChainViewSet):
    queryset = StockReceipt.objects.all()
    serializer_class = StockReceiptSerializer

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

    @action(detail=True, methods=["patch"])
    def verify(self, request, pk=None):
        with transaction.atomic():
            receipt = self.get_object()
            receipt = (
                StockReceipt.objects
                .select_for_update()
                .get(
                    pk=receipt.pk,
                    facility=self.get_user_facility(),
                )
            )

            if receipt.status != StockReceipt.Status.RECEIVED:
                return Response(
                    {"detail": "Only received receipts can be verified."},
                    status=status.HTTP_409_CONFLICT,
                )

            receipt.status = StockReceipt.Status.VERIFIED
            receipt.save(update_fields=["status"])

        return Response({"status": "verified"})


class StockIssueViewSet(FacilityScopedSupplyChainViewSet):
    queryset = StockIssue.objects.all()
    serializer_class = StockIssueSerializer

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

class StockTransferViewSet(FacilityScopedSupplyChainViewSet):
    queryset = StockTransfer.objects.all()
    serializer_class = StockTransferSerializer

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")


class StockViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, IsAdmin]

    def list(self, request):
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        data = []

        items = InventoryItem.objects.filter(
            facility=facility
        )

        for item in items:
            stock = StockLedger.objects.filter(
                facility=facility,
                item=item,
            ).aggregate(
                total=Sum("quantity")
            )["total"] or 0

            data.append({
                "item": item.name,
                "category": item.category,
                "stock": stock,
                "reorder_level": item.reorder_level,
                "low_stock": stock < item.reorder_level,
            })

        return Response(data)

    @action(detail=False, methods=["get"], url_path="valuation")
    def valuation(self, request):
        facility = getattr(request.user, "facility", None)

        if facility is None:
            raise PermissionDenied(
                "Your user account is not assigned to a facility."
            )

        batches = (
            StockBatch.objects
            .filter(
                facility=facility,
                quantity_available__gt=0,
            )
            .select_related("item", "location")
            .order_by("location__name", "item__name", "batch_number")
        )

        data = []
        total_value = 0

        for batch in batches:
            value = batch.quantity_available * batch.unit_cost
            total_value += value

            data.append({
                "batch_id": batch.id,
                "item": batch.item.name,
                "category": batch.item.category,
                "location": batch.location.name,
                "batch_number": batch.batch_number,
                "expiry_date": batch.expiry_date,
                "quantity_available": batch.quantity_available,
                "unit_cost": batch.unit_cost,
                "stock_value": value,
            })

        return Response({
            "facility": facility.id,
            "total_inventory_value": total_value,
            "batches": data,
        })

class StockAdjustmentViewSet(FacilityScopedSupplyChainViewSet):
    queryset = StockAdjustment.objects.all()
    serializer_class = StockAdjustmentSerializer

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PUT")

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed("PATCH")

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE")

class StockLedgerViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only stock movement history for the authenticated user's facility.
    """

    queryset = StockLedger.objects.all()
    serializer_class = StockLedgerSerializer
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        facility = getattr(self.request.user, "facility", None)

        if facility is None:
            return self.queryset.none()

        return (
            self.queryset
            .filter(facility=facility)
            .select_related("item", "performed_by")
            .order_by("-created_at")
        )
