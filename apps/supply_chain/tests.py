import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from apps.core.models import Facility, User
from .models import (
    InventoryItem,
    StockAdjustment,
    StockAdjustmentItem,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    StoreLocation,
    StockBatch,
    StockTransfer,
    StockTransferItem,
    StockLedger,
    StockIssue,
    StockIssueBatchAllocation,
    PurchaseRequisition,
    PurchaseRequisitionItem,
)
from rest_framework.exceptions import ValidationError

from .serializers import (
    StockReceiptSerializer,
    StockTransferSerializer,
    PurchaseRequisitionSerializer,
    PurchaseOrderSerializer,
    StockIssueSerializer,
    StockAdjustmentSerializer,
)
from .services import issue_stock
from apps.hr.models import Department

class StockReceiptFacilityGuardTests(SimpleTestCase):
    def test_user_without_facility_gets_validation_error_not_attribute_error(self):
        user = SimpleNamespace(
            is_authenticated=True,
            facility=None,
        )
        request = SimpleNamespace(user=user)

        serializer = StockReceiptSerializer(
            context={"request": request}
        )

        # The location deliberately has no facility_id attribute.
        # The missing-facility guard must run before location is inspected.
        location = Mock(spec=[])

        with self.assertRaises(ValidationError) as raised:
            serializer.validate({"location": location})

        self.assertIn(
            "not assigned to a facility",
            str(raised.exception),
        )

class StockTransferExpiryRegressionTests(TestCase):
    """Regression coverage for expired and cross-facility stock transfers."""

    def setUp(self):
        self.facility = Facility.objects.create(
            name="Transfer Test Facility",
            facility_code="TRANSFER-TEST-001",
            type="Hospital",
        )
        self.other_facility = Facility.objects.create(
            name="Other Transfer Facility",
            facility_code="TRANSFER-TEST-002",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email="staff-test-138@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )
        self.request = SimpleNamespace(user=self.user)

        self.source = StoreLocation.objects.create(
            facility=self.facility,
            name="Transfer Test Main Store",
            code="TR-TEST-MAIN",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        self.destination = StoreLocation.objects.create(
            facility=self.facility,
            name="Transfer Test Laboratory",
            code="TR-TEST-LAB",
            location_type=StoreLocation.LocationType.LABORATORY,
        )
        self.other_location = StoreLocation.objects.create(
            facility=self.other_facility,
            name="Other Facility Store",
            code="TR-TEST-OTHER",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )

        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name="Transfer Test Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

    def make_batch(self, item, number, expiry_date, quantity=10, facility=None,
                   location=None):
        return StockBatch.objects.create(
            facility=facility or self.facility,
            item=item,
            location=location or self.source,
            batch_number=number,
            expiry_date=expiry_date,
            quantity_received=quantity,
            quantity_available=quantity,
            unit_cost="12.50",
        )

    def transfer_data(self, transfer_no, items):
        return {
            "transfer_no": transfer_no,
            "source_location": self.source,
            "destination_location": self.destination,
            "items": items,
            "notes": "Automated regression test",
        }

    def serializer(self):
        return StockTransferSerializer(
            context={"request": self.request}
        )


    def test_zero_and_negative_quantities_are_rejected_by_validation(self):
        batch = self.make_batch(
            self.item,
            "TR-INVALID-QUANTITY",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )

        for quantity in (0, -1):
            with self.subTest(quantity=quantity):
                with self.assertRaisesMessage(
                    ValidationError,
                    "Transfer quantity must be at least 1.",
                ):
                    self.serializer().validate(
                        self.transfer_data(
                            f"TR-INVALID-VALIDATE-{abs(quantity)}",
                            [{
                                "item": self.item,
                                "batch": batch,
                                "quantity": quantity,
                            }],
                        )
                    )

    def test_direct_create_rejects_invalid_quantity_without_stock_changes(self):
        batch = self.make_batch(
            self.item,
            "TR-DIRECT-INVALID-QUANTITY",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )

        for quantity in (0, -1):
            with self.subTest(quantity=quantity):
                batch.refresh_from_db()
                before_source_quantity = batch.quantity_available
                before_transfers = StockTransfer.objects.count()
                before_items = StockTransferItem.objects.count()
                before_ledger = StockLedger.objects.count()
                before_destination_batches = StockBatch.objects.filter(
                    facility=self.facility,
                    location=self.destination,
                ).count()

                with self.assertRaisesMessage(
                    ValidationError,
                    "Transfer quantity must be at least 1.",
                ):
                    self.serializer().create(
                        self.transfer_data(
                            f"TR-DIRECT-INVALID-{abs(quantity)}",
                            [{
                                "item": self.item,
                                "batch": batch,
                                "quantity": quantity,
                            }],
                        )
                    )

                batch.refresh_from_db()
                self.assertEqual(
                    batch.quantity_available,
                    before_source_quantity,
                )
                self.assertEqual(
                    StockTransfer.objects.count(),
                    before_transfers,
                )
                self.assertEqual(
                    StockTransferItem.objects.count(),
                    before_items,
                )
                self.assertEqual(StockLedger.objects.count(), before_ledger)
                self.assertEqual(
                    StockBatch.objects.filter(
                        facility=self.facility,
                        location=self.destination,
                    ).count(),
                    before_destination_batches,
                )


    def test_expired_batch_is_rejected_without_stock_or_ledger_changes(self):
        expired = self.make_batch(
            self.item,
            "TR-EXPIRED-001",
            timezone.localdate() - timedelta(days=1),
        )
        before_quantity = expired.quantity_available
        before_transfers = StockTransfer.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaisesMessage(Exception, "has expired"):
            self.serializer().validate(
                self.transfer_data(
                    "TR-EXPIRY-REJECT-001",
                    [{"item": self.item, "batch": expired, "quantity": 2}],
                )
            )

        expired.refresh_from_db()
        self.assertEqual(expired.quantity_available, before_quantity)
        self.assertEqual(StockTransfer.objects.count(), before_transfers)
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_foreign_facility_inventory_item_is_rejected(self):
        foreign_item = InventoryItem.objects.create(
            facility=self.other_facility,
            name="Foreign Facility Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=0,
        )
        foreign_batch = self.make_batch(
            foreign_item,
            "TR-FOREIGN-001",
            timezone.localdate() + timedelta(days=90),
            facility=self.other_facility,
            location=self.other_location,
        )
        before_transfers = StockTransfer.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaisesMessage(Exception, "does not belong to your facility"):
            self.serializer().validate(
                self.transfer_data(
                    "TR-FOREIGN-REJECT-001",
                    [{
                        "item": foreign_item,
                        "batch": foreign_batch,
                        "quantity": 1,
                    }],
                )
            )

        self.assertEqual(StockTransfer.objects.count(), before_transfers)
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_expiry_recheck_rolls_back_prior_transfer_writes(self):
        usable = self.make_batch(
            self.item,
            "TR-ROLLBACK-GOOD",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )
        second_item = InventoryItem.objects.create(
            facility=self.facility,
            name="Second Transfer Test Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=0,
        )
        expired = self.make_batch(
            second_item,
            "TR-ROLLBACK-EXPIRED",
            timezone.localdate() - timedelta(days=1),
            quantity=10,
        )

        before_transfer_count = StockTransfer.objects.count()
        before_transfer_item_count = StockTransferItem.objects.count()
        before_ledger_count = StockLedger.objects.count()
        before_destination_batches = StockBatch.objects.filter(
            facility=self.facility,
            location=self.destination,
        ).count()

        # Deliberately call create directly to exercise its locked-row
        # expiry recheck even if earlier serializer validation was bypassed.
        with self.assertRaisesMessage(Exception, "has expired"):
            self.serializer().create(
                self.transfer_data(
                    "TR-ROLLBACK-001",
                    [
                        {"item": self.item, "batch": usable, "quantity": 3},
                        {"item": second_item, "batch": expired, "quantity": 2},
                    ],
                )
            )

        usable.refresh_from_db()
        expired.refresh_from_db()
        self.assertEqual(usable.quantity_available, 10)
        self.assertEqual(expired.quantity_available, 10)
        self.assertEqual(StockTransfer.objects.count(), before_transfer_count)
        self.assertEqual(
            StockTransferItem.objects.count(),
            before_transfer_item_count,
        )
        self.assertEqual(StockLedger.objects.count(), before_ledger_count)
        self.assertEqual(
            StockBatch.objects.filter(
                facility=self.facility,
                location=self.destination,
            ).count(),
            before_destination_batches,
        )
        self.assertFalse(
            StockTransfer.objects.filter(
                transfer_no="TR-ROLLBACK-001"
            ).exists()
        )


    def test_completed_transfer_cannot_be_updated_or_deleted(self):
        batch = self.make_batch(
            self.item,
            "TR-IMMUTABLE-001",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )

        transfer = self.serializer().create(
            self.transfer_data(
                "TR-IMMUTABLE-001",
                [{"item": self.item, "batch": batch, "quantity": 3}],
            )
        )

        batch.refresh_from_db()
        destination_batch = StockBatch.objects.get(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            batch_number="TR-IMMUTABLE-001",
        )

        source_quantity_before = batch.quantity_available
        destination_quantity_before = destination_batch.quantity_available
        ledger_count_before = StockLedger.objects.count()
        item_count_before = StockTransferItem.objects.filter(
            transfer=transfer
        ).count()

        client = APIClient()
        client.force_authenticate(user=self.user)
        url = f"/api/v1/supply-chain/transfers/{transfer.pk}/"

        patch_response = client.patch(
            url,
            {"status": "cancelled"},
            format="json",
        )
        put_response = client.put(
            url,
            {"status": "cancelled"},
            format="json",
        )
        delete_response = client.delete(url)

        self.assertEqual(patch_response.status_code, 405)
        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)

        transfer.refresh_from_db()
        batch.refresh_from_db()
        destination_batch.refresh_from_db()

        self.assertEqual(transfer.status, StockTransfer.Status.COMPLETED)
        self.assertEqual(batch.quantity_available, source_quantity_before)
        self.assertEqual(
            destination_batch.quantity_available,
            destination_quantity_before,
        )
        self.assertEqual(
            StockTransferItem.objects.filter(transfer=transfer).count(),
            item_count_before,
        )
        self.assertEqual(StockLedger.objects.count(), ledger_count_before)
        self.assertTrue(
            StockTransfer.objects.filter(pk=transfer.pk).exists()
        )

    def test_destination_batch_quantity_and_cost_are_preserved_correctly(self):
        source_batch = self.make_batch(
            self.item,
            "TR-COST-SOURCE-001",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )

        destination_batch = StockBatch.objects.create(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            batch_number=source_batch.batch_number,
            expiry_date=source_batch.expiry_date,
            quantity_received=4,
            quantity_available=4,
            unit_cost=Decimal("20.00"),
        )

        self.serializer().create(
            self.transfer_data(
                "TR-COST-001",
                [{"item": self.item, "batch": source_batch, "quantity": 2}],
            )
        )

        source_batch.refresh_from_db()
        destination_batch.refresh_from_db()

        self.assertEqual(source_batch.quantity_available, 8)
        self.assertEqual(destination_batch.quantity_received, 6)
        self.assertEqual(destination_batch.quantity_available, 6)

        # Existing non-zero destination cost is retained.
        self.assertEqual(destination_batch.unit_cost, Decimal("20.00"))

        # Ledger entries record the source batch's unit cost.
        ledger_entries = StockLedger.objects.filter(
            reference__in=[
                "Transfer-TR-COST-001-OUT",
                "Transfer-TR-COST-001-IN",
            ]
        )
        self.assertEqual(ledger_entries.count(), 2)
        for entry in ledger_entries:
            self.assertEqual(entry.cost_price, Decimal("12.50"))

    def test_inactive_source_location_is_rejected(self):
        self.source.is_active = False
        self.source.save(update_fields=["is_active"])

        serializer = self.serializer()
        data = self.transfer_data(
            "TR-INACTIVE-SOURCE-001",
            [],
        )

        with self.assertRaises(ValidationError) as context:
            serializer.validate(data)

        self.assertIn(
            "inactive source location",
            str(context.exception).lower(),
        )
        self.assertFalse(
            StockTransfer.objects.filter(
                transfer_no="TR-INACTIVE-SOURCE-001"
            ).exists()
        )

    def test_inactive_destination_location_is_rejected(self):
        self.destination.is_active = False
        self.destination.save(update_fields=["is_active"])

        serializer = self.serializer()
        data = self.transfer_data(
            "TR-INACTIVE-DESTINATION-001",
            [],
        )

        with self.assertRaises(ValidationError) as context:
            serializer.validate(data)

        self.assertIn(
            "inactive destination location",
            str(context.exception).lower(),
        )
        self.assertFalse(
            StockTransfer.objects.filter(
                transfer_no="TR-INACTIVE-DESTINATION-001"
            ).exists()
        )

class StockIssueBatchAllocationServiceTests(TestCase):
    """Regression tests for atomic stock issues and batch traceability."""

    def setUp(self):
        self.facility = Facility.objects.create(
            name="Issue Allocation Test Facility",
            facility_code="ISSUE-ALLOC-001",
            type="Hospital",
        )

        self.user = User.objects.create_user(
            email="staff-test-139@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )

        self.location = StoreLocation.objects.create(
            facility=self.facility,
            name="Issue Allocation Store",
            code="ISSUE-ALLOC-STORE",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )

        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name="Issue Allocation Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=2,
        )

    def make_batch(self, number, expiry_date, quantity):
        return StockBatch.objects.create(
            facility=self.facility,
            item=self.item,
            location=self.location,
            batch_number=number,
            expiry_date=expiry_date,
            quantity_received=quantity,
            quantity_available=quantity,
            unit_cost="12.50",
        )

    def issue(self, quantity):
        return issue_stock(
            facility=self.facility,
            location=self.location,
            items=[{
                "item": self.item,
                "quantity_issued": quantity,
            }],
            issued_by=self.user,
            issued_to="Laboratory",
        )

    def test_receipt_batches_are_consumed_by_fefo_with_ledger_reconciliation(self):
        order = PurchaseOrder.objects.create(
            facility=self.facility,
            order_no=f"PO-FEFO-{uuid.uuid4().hex[:8].upper()}",
            status=PurchaseOrder.Status.APPROVED,
            ordered_by=self.user,
        )
        PurchaseOrderItem.objects.create(
            facility=self.facility,
            order=order,
            item=self.item,
            quantity=10,
            unit_price="12.50",
        )

        today = timezone.localdate()

        def receive(batch_number, expiry_date):
            return StockReceiptSerializer(
                context={"request": SimpleNamespace(user=self.user)}
            ).create({
                "purchase_order": order,
                "location": self.location,
                "items": [{
                    "item": self.item,
                    "quantity_received": 5,
                    "batch_number": batch_number,
                    "expiry_date": expiry_date,
                    "unit_cost": "12.50",
                }],
            })

        first_receipt = receive(
            "FEFO-EARLY-BATCH",
            today + timedelta(days=10),
        )
        second_receipt = receive(
            "FEFO-LATE-BATCH",
            today + timedelta(days=20),
        )

        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.Status.RECEIVED)

        first_batch = first_receipt.items.get().batch
        second_batch = second_receipt.items.get().batch

        issue = self.issue(7)

        first_batch.refresh_from_db()
        second_batch.refresh_from_db()

        issue_item = issue.items.get(item=self.item)
        allocations = list(
            StockIssueBatchAllocation.objects
            .filter(issue_item=issue_item)
            .order_by("batch__expiry_date")
        )

        self.assertEqual(
            [(allocation.batch_id, allocation.quantity_issued)
             for allocation in allocations],
            [(first_batch.id, 5), (second_batch.id, 2)],
        )

        self.assertEqual(first_batch.quantity_available, 0)
        self.assertEqual(second_batch.quantity_available, 3)

        receipt_ledger = StockLedger.objects.filter(
            transaction_type=StockLedger.TransactionType.RECEIPT,
            reference__in=[
                f"PO-{order.order_no}-Receipt-{first_receipt.id}",
                f"PO-{order.order_no}-Receipt-{second_receipt.id}",
            ],
        )

        issue_ledger = StockLedger.objects.get(
            transaction_type=StockLedger.TransactionType.ISSUE,
            reference=f"ISSUE-{issue.id}",
        )

        self.assertEqual(receipt_ledger.count(), 2)
        self.assertEqual(
            sum(entry.quantity for entry in receipt_ledger),
            10,
        )
        self.assertEqual(issue_ledger.quantity, -7)
        self.assertEqual(issue_ledger.cost_price, Decimal("12.50"))

        self.assertEqual(
            sum(entry.quantity for entry in receipt_ledger)
            + issue_ledger.quantity,
            3,
        )
        self.assertEqual(
            sum(
                entry.quantity * entry.cost_price
                for entry in receipt_ledger
            )
            + issue_ledger.quantity * issue_ledger.cost_price,
            Decimal("37.50"),
        )

    def test_issue_records_exact_allocations_across_multiple_batches(self):
        today = timezone.localdate()

        first = self.make_batch(
            "ALLOC-FIRST",
            today + timedelta(days=10),
            5,
        )
        second = self.make_batch(
            "ALLOC-SECOND",
            today + timedelta(days=20),
            10,
        )

        second.unit_cost = "15.00"
        second.save(update_fields=["unit_cost"])

        issue = self.issue(13)

        issue_item = issue.items.get(item=self.item)
        allocations = list(
            StockIssueBatchAllocation.objects
            .filter(issue_item=issue_item)
            .order_by("batch__expiry_date")
        )

        self.assertEqual(issue.items.count(), 1)
        self.assertEqual(
            [(a.batch_id, a.quantity_issued) for a in allocations],
            [(first.id, 5), (second.id, 8)],
        )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertEqual(first.quantity_available, 0)
        self.assertEqual(second.quantity_available, 2)

        ledger_entries = StockLedger.objects.filter(
            reference=f"ISSUE-{issue.id}",
            transaction_type=StockLedger.TransactionType.ISSUE,
        )

        self.assertEqual(ledger_entries.count(), 1)
        self.assertEqual(ledger_entries.get().quantity, -13)

        self.assertEqual(
            ledger_entries.get().cost_price,
            Decimal("14.04"),
        )

    def test_expired_batch_is_not_used(self):
        today = timezone.localdate()

        expired = self.make_batch(
            "ALLOC-EXPIRED",
            today - timedelta(days=1),
            10,
        )
        valid = self.make_batch(
            "ALLOC-VALID",
            today + timedelta(days=10),
            6,
        )

        issue = self.issue(4)

        expired.refresh_from_db()
        valid.refresh_from_db()

        self.assertEqual(expired.quantity_available, 10)
        self.assertEqual(valid.quantity_available, 2)

        allocation = StockIssueBatchAllocation.objects.get(
            issue_item__issue=issue
        )
        self.assertEqual(allocation.batch_id, valid.id)
        self.assertEqual(allocation.quantity_issued, 4)

    def test_zero_quantity_is_rejected_without_creating_issue(self):
        self.make_batch(
            "ALLOC-ZERO",
            timezone.localdate() + timedelta(days=10),
            10,
        )

        before_issues = StockIssue.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError):
            self.issue(0)

        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_negative_quantity_is_rejected_without_creating_issue(self):
        self.make_batch(
            "ALLOC-NEGATIVE",
            timezone.localdate() + timedelta(days=10),
            10,
        )

        before_issues = StockIssue.objects.count()

        with self.assertRaises(ValidationError):
            self.issue(-2)

        self.assertEqual(StockIssue.objects.count(), before_issues)

    def test_insufficient_stock_rolls_back_issue_and_all_deductions(self):
        batch = self.make_batch(
            "ALLOC-INSUFFICIENT",
            timezone.localdate() + timedelta(days=10),
            5,
        )

        before_issues = StockIssue.objects.count()
        before_items = self.item.stockissueitem_set.count()
        before_allocations = StockIssueBatchAllocation.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError):
            self.issue(8)

        batch.refresh_from_db()

        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(
            self.item.stockissueitem_set.count(),
            before_items,
        )
        self.assertEqual(
            StockIssueBatchAllocation.objects.count(),
            before_allocations,
        )
        self.assertEqual(StockLedger.objects.count(), before_ledger)
    def test_strict_expiry_policy_rejects_unknown_expiry_batch(self):
        batch = self.make_batch(
            "ALLOC-UNKNOWN-EXPIRY",
            None,
            10,
        )

        before_issues = StockIssue.objects.count()
        before_allocations = StockIssueBatchAllocation.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError) as context:
            issue_stock(
                facility=self.facility,
                location=self.location,
                items=[{
                    "item": self.item,
                    "quantity_issued": 1,
                }],
                issued_by=self.user,
                issued_to="Pharmacy",
                exclude_unknown_expiry=True,
            )

        self.assertIn("Insufficient stock", str(context.exception))

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(
            StockIssueBatchAllocation.objects.count(),
            before_allocations,
        )
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_issue_rejects_forged_item_with_cross_facility_batch(self):
        other_facility = Facility.objects.create(
            name="Other Issue Facility",
            facility_code="ISSUE-ALLOC-OTHER",
            type="Hospital",
        )
        other_item = InventoryItem.objects.create(
            facility=other_facility,
            name="Foreign Facility Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=0,
        )
        batch = StockBatch.objects.create(
            facility=self.facility,
            item=other_item,
            location=self.location,
            batch_number="ALLOC-CROSS-FACILITY",
            expiry_date=timezone.localdate() + timedelta(days=10),
            quantity_received=5,
            quantity_available=5,
            unit_cost="12.50",
        )

        forged_item = InventoryItem.objects.get(pk=other_item.pk)
        forged_item.facility_id = self.facility.id

        before_issues = StockIssue.objects.count()
        before_allocations = StockIssueBatchAllocation.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError):
            issue_stock(
                facility=self.facility,
                location=self.location,
                items=[{
                    "item": forged_item,
                    "quantity_issued": 2,
                }],
                issued_by=self.user,
                issued_to="Pharmacy",
            )

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(
            StockIssueBatchAllocation.objects.count(),
            before_allocations,
        )
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_duplicate_item_lines_are_rejected_without_stock_changes(self):
        batch = self.make_batch(
            "ALLOC-DUPLICATE",
            timezone.localdate() + timedelta(days=10),
            10,
        )

        before_issues = StockIssue.objects.count()
        before_items = self.item.stockissueitem_set.count()
        before_allocations = StockIssueBatchAllocation.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError) as raised:
            issue_stock(
                facility=self.facility,
                location=self.location,
                items=[
                    {"item": self.item, "quantity_issued": 2},
                    {"item": self.item, "quantity_issued": 3},
                ],
                issued_by=self.user,
                issued_to="Pharmacy",
            )

        self.assertIn("appears more than once", str(raised.exception))
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(self.item.stockissueitem_set.count(), before_items)
        self.assertEqual(
            StockIssueBatchAllocation.objects.count(),
            before_allocations,
        )
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_inactive_location_is_rejected_without_stock_changes(self):
        batch = self.make_batch(
            "ALLOC-INACTIVE-LOCATION",
            timezone.localdate() + timedelta(days=10),
            10,
        )
        self.location.is_active = False
        self.location.save(update_fields=["is_active"])

        before_issues = StockIssue.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError) as raised:
            issue_stock(
                facility=self.facility,
                location=self.location,
                items=[{"item": self.item, "quantity_issued": 2}],
                issued_by=self.user,
                issued_to="Pharmacy",
            )

        self.assertIn("invalid, inactive", str(raised.exception))
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_foreign_facility_location_is_rejected_without_stock_changes(self):
        batch = self.make_batch(
            "ALLOC-FOREIGN-LOCATION",
            timezone.localdate() + timedelta(days=10),
            10,
        )
        other_facility = Facility.objects.create(
            name="Other Issue Location Facility",
            facility_code=f"ISSUE-LOC-{uuid.uuid4().hex[:8].upper()}",
            type="Hospital",
        )
        foreign_location = StoreLocation.objects.create(
            facility=other_facility,
            name="Foreign Issue Store",
            code=f"FOREIGN-{uuid.uuid4().hex[:8].upper()}",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )

        before_issues = StockIssue.objects.count()
        before_ledger = StockLedger.objects.count()

        with self.assertRaises(ValidationError) as raised:
            issue_stock(
                facility=self.facility,
                location=foreign_location,
                items=[{"item": self.item, "quantity_issued": 2}],
                issued_by=self.user,
                issued_to="Pharmacy",
            )

        self.assertIn("does not belong to your facility", str(raised.exception))
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(StockIssue.objects.count(), before_issues)
        self.assertEqual(StockLedger.objects.count(), before_ledger)

    def test_stock_issue_status_is_read_only(self):
        serializer = StockIssueSerializer()

        self.assertTrue(
            serializer.fields["status"].read_only
        )

    def test_api_rejects_patch_put_and_delete_without_changing_stock(self):
        batch = self.make_batch(
            "ALLOC-API-LIFECYCLE",
            timezone.localdate() + timedelta(days=10),
            10,
        )

        issue = self.issue(4)
        batch.refresh_from_db()

        client = APIClient()

        client.force_authenticate(user=self.user)

        url = f"/api/v1/supply-chain/issues/{issue.pk}/"

        before_batch_quantity = batch.quantity_available
        before_issue_items = list(
            issue.items.values_list("item_id", "quantity_issued")
        )
        before_allocations = list(
            StockIssueBatchAllocation.objects.filter(
                issue_item__issue=issue
            ).values_list(
                "batch_id",
                "quantity_issued",
            )
        )
        before_ledger = list(
            StockLedger.objects.filter(
                reference=f"ISSUE-{issue.id}",
                transaction_type=StockLedger.TransactionType.ISSUE,
            ).values_list(
                "id",
                "quantity",
                "cost_price",
            )
        )

        patch_response = client.patch(
            url,
            {"status": "cancelled"},
            format="json",
        )
        put_response = client.put(
            url,
            {"status": "cancelled"},
            format="json",
        )
        delete_response = client.delete(url)

        self.assertEqual(patch_response.status_code, 405)
        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)

        issue.refresh_from_db()
        batch.refresh_from_db()

        self.assertEqual(issue.status, "issued")
        self.assertEqual(
            batch.quantity_available,
            before_batch_quantity,
        )
        self.assertEqual(
            list(
                issue.items.values_list(
                    "item_id",
                    "quantity_issued",
                )
            ),
            before_issue_items,
        )
        self.assertEqual(
            list(
                StockIssueBatchAllocation.objects.filter(
                    issue_item__issue=issue
                ).values_list(
                    "batch_id",
                    "quantity_issued",
                )
            ),
            before_allocations,
        )
        self.assertEqual(
            list(
                StockLedger.objects.filter(
                    reference=f"ISSUE-{issue.id}",
                    transaction_type=StockLedger.TransactionType.ISSUE,
                ).values_list(
                    "id",
                    "quantity",
                    "cost_price",
                )
            ),
            before_ledger,
        )


class PurchaseRequisitionCreationTests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Requisition Test Facility",
            facility_code="REQ-TEST-001",
            type="Hospital",
        )

        self.user = User.objects.create_user(
            email="requisition-test@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )

        self.department = Department.objects.create(
            facility=self.facility,
            name="Pharmacy",
        )

        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name="Requisition Test Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

        self.request = SimpleNamespace(user=self.user)

    def test_create_requisition_saves_parent_and_items(self):
        serializer = PurchaseRequisitionSerializer(
            data={
                "requisition_no": "REQ-TEST-001",
                "department": self.department.id,
                "priority": "normal",
                "justification": "Routine stock replenishment",
                "items": [
                    {
                        "item": self.item.id,
                        "quantity_requested": 5,
                        "notes": "Urgent replenishment",
                    }
                ],
            },
            context={"request": self.request},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

        requisition = serializer.save()

        self.assertEqual(requisition.facility, self.facility)
        self.assertEqual(requisition.requested_by, self.user)
        self.assertEqual(requisition.status, PurchaseRequisition.Status.DRAFT)

        self.assertEqual(requisition.items.count(), 1)

        requisition_item = requisition.items.get()

        self.assertEqual(requisition_item.facility, self.facility)
        self.assertEqual(requisition_item.item, self.item)
        self.assertEqual(requisition_item.quantity_requested, 5)

    def test_create_requisition_rejects_user_without_facility(self):
        user_without_facility = User.objects.create_user(
            email="requisition-no-facility@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
        )

        serializer = PurchaseRequisitionSerializer(
            context={
                "request": SimpleNamespace(user=user_without_facility)
            }
        )

        with self.assertRaises(ValidationError) as raised:
            serializer.create({
                "requisition_no": "REQ-NO-FACILITY",
                "department": self.department,
                "items": [],
            })

        self.assertIn(
            "not assigned to a facility",
            str(raised.exception),
        )

        self.assertFalse(
            PurchaseRequisition.objects.filter(
                requisition_no="REQ-NO-FACILITY"
            ).exists()
        )

class PurchaseRequisitionApprovalTests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Approval Test Facility",
            facility_code=f"REQ-AP-{uuid.uuid4().hex[:8].upper()}",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email=f"requisition-approval-{uuid.uuid4().hex}@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )
        self.department = Department.objects.create(
            facility=self.facility,
            name="Pharmacy",
        )
        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name="Approval Test Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def create_submitted_requisition(self, requisition_no):
        requisition_no = (
            f"{requisition_no}-{uuid.uuid4().hex[:8].upper()}"
        )
        requisition = PurchaseRequisition.objects.create(
            facility=self.facility,
            requisition_no=requisition_no,
            department=self.department,
            requested_by=self.user,
            status=PurchaseRequisition.Status.SUBMITTED,
            priority="normal",
            justification="Approval regression test",
        )
        item = PurchaseRequisitionItem.objects.create(
            facility=self.facility,
            requisition=requisition,
            item=self.item,
            quantity_requested=5,
        )
        return requisition, item

    def approve(self, requisition, item, quantity=3):
        return self.client.post(
            f"/api/v1/supply-chain/requisitions/{requisition.pk}/approve/",
            {
                "items": [
                    {
                        "requisition_item": item.pk,
                        "quantity_approved": quantity,
                    }
                ]
            },
            format="json",
        )

    def reject(self, requisition):
        return self.client.post(
            f"/api/v1/supply-chain/requisitions/{requisition.pk}/reject/",
            {"rejection_reason": "Insufficient justification"},
            format="json",
        )

    def test_approval_locks_parent_and_items(self):
        requisition, item = self.create_submitted_requisition(
            "REQ-LOCK-001"
        )

        with CaptureQueriesContext(connection) as captured:
            response = self.approve(requisition, item)

        self.assertEqual(response.status_code, 200, response.data)

        lock_queries = [
            query["sql"]
            for query in captured.captured_queries
            if "FOR UPDATE" in query["sql"].upper()
        ]

        self.assertGreaterEqual(
            len(lock_queries),
            2,
            "Approval should lock both the requisition and its items.",
        )

        requisition.refresh_from_db()
        item.refresh_from_db()

        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.APPROVED,
        )
        self.assertEqual(item.quantity_approved, 3)

    def test_fractional_approval_quantity_is_rejected(self):
        requisition, item = self.create_submitted_requisition(
            "REQ-FRACTION-001"
        )

        response = self.approve(requisition, item, quantity=2.5)

        self.assertEqual(response.status_code, 400)

        requisition.refresh_from_db()
        item.refresh_from_db()

        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.SUBMITTED,
        )
        self.assertIsNone(item.quantity_approved)

    def test_approval_cannot_overwrite_rejected_status(self):
        requisition, item = self.create_submitted_requisition(
            "REQ-STATUS-001"
        )

        reject_response = self.reject(requisition)
        self.assertEqual(
            reject_response.status_code,
            200,
            reject_response.data,
        )

        approval_response = self.approve(requisition, item)

        self.assertEqual(approval_response.status_code, 400)

        requisition.refresh_from_db()
        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.REJECTED,
        )

    def test_rejection_cannot_overwrite_approved_status(self):
        requisition, item = self.create_submitted_requisition(
            "REQ-STATUS-002"
        )

        approval_response = self.approve(requisition, item)
        self.assertEqual(
            approval_response.status_code,
            200,
            approval_response.data,
        )

        rejection_response = self.reject(requisition)

        self.assertEqual(rejection_response.status_code, 400)

        requisition.refresh_from_db()
        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.APPROVED,
        )

    def test_fractional_requisition_item_id_is_rejected(self):
        requisition, item = self.create_submitted_requisition(
            "REQ-FRACTION-ID-001"
        )

        response = self.client.post(
            f"/api/v1/supply-chain/requisitions/{requisition.pk}/approve/",
            {
                "items": [
                    {
                        "requisition_item": item.pk + 0.5,
                        "quantity_approved": 3,
                    }
                ]
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        requisition.refresh_from_db()
        item.refresh_from_db()

        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.SUBMITTED,
        )
        self.assertIsNone(item.quantity_approved)


    def test_approved_requisition_converts_to_linked_purchase_order(self):
        requisition, requisition_item = self.create_submitted_requisition(
            "REQ-CONVERT-001"
        )

        approval_response = self.approve(
            requisition,
            requisition_item,
            quantity=3,
        )
        self.assertEqual(
            approval_response.status_code,
            200,
            approval_response.data,
        )

        supplier = Supplier.objects.create(
            facility=self.facility,
            name="Integration Test Supplier",
            supplier_code=f"SUP-{uuid.uuid4().hex[:8].upper()}",
        )

        order_no = f"PO-CONVERT-{uuid.uuid4().hex[:8].upper()}"

        conversion_response = self.client.post(
            f"/api/v1/supply-chain/requisitions/{requisition.pk}/convert/",
            {
                "order_no": order_no,
                "supplier": supplier.pk,
                "items": [
                    {
                        "requisition_item": requisition_item.pk,
                        "quantity": 3,
                        "unit_price": "125.50",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(
            conversion_response.status_code,
            201,
            conversion_response.data,
        )

        requisition.refresh_from_db()
        requisition_item.refresh_from_db()

        order = PurchaseOrder.objects.get(order_no=order_no)
        order_item = PurchaseOrderItem.objects.get(order=order)

        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.CONVERTED,
        )
        self.assertEqual(
            requisition_item.quantity_approved,
            3,
        )
        self.assertEqual(order.facility, self.facility)
        self.assertEqual(order.requisition, requisition)
        self.assertEqual(order.supplier, supplier)
        self.assertEqual(order.ordered_by, self.user)
        self.assertEqual(order.status, PurchaseOrder.Status.DRAFT)
        self.assertEqual(order_item.facility, self.facility)
        self.assertEqual(order_item.item, self.item)
        self.assertEqual(order_item.quantity, 3)
        self.assertEqual(order_item.unit_price, Decimal("125.50"))


    def test_end_to_end_requisition_to_purchase_order_and_stock_receipt(self):
        requisition, requisition_item = self.create_submitted_requisition(
            "REQ-E2E-001"
        )

        approval_response = self.approve(
            requisition,
            requisition_item,
            quantity=5,
        )
        self.assertEqual(
            approval_response.status_code,
            200,
            approval_response.data,
        )

        supplier = Supplier.objects.create(
            facility=self.facility,
            name="End-to-End Integration Supplier",
            supplier_code=f"E2E-SUP-{uuid.uuid4().hex[:8].upper()}",
        )
        order_no = f"PO-E2E-{uuid.uuid4().hex[:8].upper()}"

        conversion_response = self.client.post(
            f"/api/v1/supply-chain/requisitions/{requisition.pk}/convert/",
            {
                "order_no": order_no,
                "supplier": supplier.pk,
                "items": [
                    {
                        "requisition_item": requisition_item.pk,
                        "quantity": 5,
                        "unit_price": "125.50",
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(
            conversion_response.status_code,
            201,
            conversion_response.data,
        )

        order = PurchaseOrder.objects.get(order_no=order_no)
        self.assertEqual(order.status, PurchaseOrder.Status.DRAFT)

        order_approval_response = self.client.patch(
            f"/api/v1/supply-chain/orders/{order.pk}/approve/",
            {},
            format="json",
        )
        self.assertEqual(
            order_approval_response.status_code,
            200,
            order_approval_response.data,
        )

        location = StoreLocation.objects.create(
            facility=self.facility,
            name="E2E Main Store",
            code=f"E2E-{uuid.uuid4().hex[:8].upper()}",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        batch_number = f"E2E-BATCH-{uuid.uuid4().hex[:8].upper()}"
        expiry_date = (
            timezone.localdate() + timedelta(days=180)
        )

        receipt_response = self.client.post(
            "/api/v1/supply-chain/receipts/",
            {
                "purchase_order": order.pk,
                "location": location.pk,
                "items": [
                    {
                        "item": self.item.pk,
                        "quantity_received": 5,
                        "batch_number": batch_number,
                        "expiry_date": expiry_date.isoformat(),
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(
            receipt_response.status_code,
            201,
            receipt_response.data,
        )

        requisition.refresh_from_db()
        requisition_item.refresh_from_db()
        order.refresh_from_db()

        batch = StockBatch.objects.get(
            facility=self.facility,
            item=self.item,
            location=location,
            batch_number=batch_number,
        )

        self.assertEqual(
            requisition.status,
            PurchaseRequisition.Status.CONVERTED,
        )
        self.assertEqual(requisition_item.quantity_approved, 5)
        self.assertEqual(order.facility, self.facility)
        self.assertEqual(order.requisition, requisition)
        self.assertEqual(order.supplier, supplier)
        self.assertEqual(order.status, PurchaseOrder.Status.RECEIVED)

        self.assertEqual(batch.quantity_received, 5)
        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(batch.unit_cost, Decimal("125.50"))

        receipt_id = receipt_response.data["id"]
        ledger_reference = f"PO-{order.order_no}-Receipt-{receipt_id}"
        ledger_entries = StockLedger.objects.filter(
            facility=self.facility,
            item=self.item,
            location=location,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            reference=ledger_reference,
        )

        self.assertEqual(ledger_entries.count(), 1)
        ledger_entry = ledger_entries.get()
        self.assertEqual(ledger_entry.quantity, 5)
        self.assertEqual(
            ledger_entry.cost_price,
            Decimal("125.50"),
        )
        self.assertEqual(
            ledger_entry.quantity * ledger_entry.cost_price,
            Decimal("627.50"),
        )
        self.assertEqual(ledger_entry.performed_by, self.user)

class StockReceiptTenantRegressionTests(TestCase):
    """Tenant and location isolation tests for stock receipt creation."""

    def setUp(self):
        self.facility = Facility.objects.create(
            name="Receipt Test Facility",
            facility_code="RECEIPT-TEST-001",
            type="Hospital",
        )
        self.other_facility = Facility.objects.create(
            name="Other Receipt Facility",
            facility_code="RECEIPT-TEST-002",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email="staff-test-140@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )
        self.request = SimpleNamespace(user=self.user)

        self.source = StoreLocation.objects.create(
            facility=self.facility,
            name="Receipt Test Main Store",
            code="RCPT-TEST-MAIN",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        self.destination = StoreLocation.objects.create(
            facility=self.facility,
            name="Receipt Test Laboratory",
            code="RCPT-TEST-LAB",
            location_type=StoreLocation.LocationType.LABORATORY,
        )

        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name="Receipt Test Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

    def make_purchase_order(self, item, order_no):
        order = PurchaseOrder.objects.create(
            facility=self.facility,
            order_no=order_no,
            status=PurchaseOrder.Status.APPROVED,
            ordered_by=self.user,
        )
        PurchaseOrderItem.objects.create(
            facility=self.facility,
            order=order,
            item=item,
            quantity=10,
            unit_price="12.50",
        )
        return order

    def make_batch(self, location, batch_number):
        expiry_date = timezone.localdate() + timedelta(days=90)
        return StockBatch.objects.create(
            facility=self.facility,
            item=self.item,
            location=location,
            batch_number=batch_number,
            expiry_date=expiry_date,
            quantity_received=5,
            quantity_available=5,
            unit_cost="12.50",
        )

    def create_receipt(self, order, batch_number, unit_cost="12.50"):
        expiry_date = timezone.localdate() + timedelta(days=90)
        serializer = StockReceiptSerializer(
            context={"request": self.request}
        )
        return serializer.create({
            "purchase_order": order,
            "location": self.destination,
            "items": [{
                "item": self.item,
                "quantity_received": 2,
                "batch_number": batch_number,
                "expiry_date": expiry_date,
                "unit_cost": unit_cost,
            }],
        })

    def test_validation_rejects_inventory_item_from_another_facility(self):
        foreign_item = InventoryItem.objects.create(
            facility=self.other_facility,
            name="Foreign Receipt Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )
        order = self.make_purchase_order(
            foreign_item,
            "RCPT-FOREIGN-ITEM-001",
        )
        serializer = StockReceiptSerializer(
            context={"request": self.request}
        )

        with self.assertRaises(ValidationError):
            serializer.validate({
                "location": self.destination,
                "purchase_order": order,
                "items": [{
                    "item": foreign_item,
                    "quantity_received": 1,
                    "batch_number": "FOREIGN-ITEM-BATCH",
                }],
            })

    def test_same_batch_number_at_another_location_creates_separate_batch(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-LOCATION-ISOLATION-001",
        )
        source_batch = self.make_batch(
            self.source,
            "SHARED-BATCH-NUMBER",
        )

        receipt = self.create_receipt(
            order,
            "SHARED-BATCH-NUMBER",
        )

        receipt_item = receipt.items.get(item=self.item)
        source_batch.refresh_from_db()

        self.assertEqual(receipt.facility_id, self.facility.id)
        self.assertNotEqual(receipt_item.batch_id, source_batch.id)
        self.assertEqual(
            receipt_item.batch.location_id,
            self.destination.id,
        )
        self.assertEqual(source_batch.quantity_received, 5)
        self.assertEqual(source_batch.quantity_available, 5)
        self.assertEqual(receipt_item.batch.quantity_received, 2)
        self.assertEqual(receipt_item.batch.quantity_available, 2)

    def test_existing_batch_at_receipt_location_is_reused(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-SAME-LOCATION-001",
        )
        destination_batch = self.make_batch(
            self.destination,
            "DESTINATION-BATCH-001",
        )

        receipt = self.create_receipt(
            order,
            "DESTINATION-BATCH-001",
        )

        receipt_item = receipt.items.get(item=self.item)
        destination_batch.refresh_from_db()

        self.assertEqual(receipt_item.batch_id, destination_batch.id)
        self.assertEqual(destination_batch.quantity_received, 7)
        self.assertEqual(destination_batch.quantity_available, 7)

    def test_created_receipt_is_assigned_to_user_facility(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-FACILITY-ASSIGNMENT-001",
        )

        receipt = self.create_receipt(
            order,
            "FACILITY-ASSIGNMENT-BATCH",
        )

        self.assertEqual(receipt.facility_id, self.facility.id)

    def test_pharmacy_receipt_appears_in_stock_api_with_facility_isolation(self):
        pharmacy_user = User.objects.create_user(
            email="staff-test-141@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="pharmacy",
        )

        pharmacy_location = StoreLocation.objects.create(
            facility=self.facility,
            name="Receipt Test Pharmacy",
            code="RCPT-TEST-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )

        drug_item = InventoryItem.objects.create(
            facility=self.facility,
            name="Receipt Integration Test Medicine",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )

        order = self.make_purchase_order(
            drug_item,
            "RCPT-PHARMACY-INTEGRATION-001",
        )

        expiry_date = timezone.localdate() + timedelta(days=90)
        serializer = StockReceiptSerializer(
            context={"request": self.request}
        )
        receipt = serializer.create({
            "purchase_order": order,
            "location": pharmacy_location,
            "items": [{
                "item": drug_item,
                "quantity_received": 2,
                "batch_number": "RCPT-PHARMACY-INTEGRATION-BATCH",
                "expiry_date": expiry_date,
                "unit_cost": "12.50",
            }],
        })

        receipt_item = receipt.items.get(item=drug_item)

        foreign_location = StoreLocation.objects.create(
            facility=self.other_facility,
            name="Foreign Receipt Pharmacy",
            code="RCPT-FOREIGN-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )
        foreign_item = InventoryItem.objects.create(
            facility=self.other_facility,
            name="Foreign Facility Medicine",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        StockBatch.objects.create(
            facility=self.other_facility,
            item=foreign_item,
            location=foreign_location,
            batch_number="RCPT-FOREIGN-BATCH",
            expiry_date=expiry_date,
            quantity_received=5,
            quantity_available=5,
        )

        client = APIClient()
        client.force_authenticate(user=pharmacy_user)
        response = client.get("/api/v1/pharmacy/stock/")

        self.assertEqual(response.status_code, 200)
        stock_by_item = {
            row["item"]: row
            for row in response.data
        }

        self.assertIn(drug_item.id, stock_by_item)
        self.assertNotIn(foreign_item.id, stock_by_item)

        stock_row = stock_by_item[drug_item.id]
        self.assertEqual(stock_row["id"], receipt_item.batch_id)
        self.assertEqual(stock_row["available_quantity"], 2)
        self.assertEqual(
            stock_row["item_category"],
            InventoryItem.Category.DRUG,
        )

        ledger_reference = (
            f"PO-{order.order_no}-Receipt-{receipt.id}"
        )
        receipt_entries = StockLedger.objects.filter(
            transaction_type=StockLedger.TransactionType.RECEIPT,
            reference=ledger_reference,
        )
        self.assertEqual(receipt_entries.count(), 1)
        self.assertEqual(receipt_entries.get().quantity, 2)

    def test_receipt_serializer_ignores_client_status_changes(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-STATUS-READONLY-001",
        )
        receipt = self.create_receipt(
            order,
            "STATUS-READONLY-BATCH",
        )

        serializer = StockReceiptSerializer(
            instance=receipt,
            data={"status": "rejected"},
            partial=True,
            context={"request": self.request},
        )

        self.assertTrue(serializer.fields["status"].read_only)
        self.assertNotIn(
            "status",
            serializer.to_internal_value({"status": "rejected"}),
        )

    def test_receipt_api_blocks_normal_updates_and_deletion(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-API-IMMUTABLE-001",
        )
        receipt = self.create_receipt(
            order,
            "API-IMMUTABLE-BATCH",
        )
        receipt_item = receipt.items.get()
        batch = receipt_item.batch
        ledger_reference = (
            f"PO-{order.order_no}-Receipt-{receipt.id}"
        )

        client = APIClient()
        client.force_authenticate(user=self.user)
        url = f"/api/v1/supply-chain/receipts/{receipt.id}/"

        responses = (
            client.put(url, {"status": "rejected"}, format="json"),
            client.patch(url, {"status": "rejected"}, format="json"),
            client.delete(url),
        )

        for response in responses:
            self.assertEqual(response.status_code, 405)

        receipt.refresh_from_db()
        batch.refresh_from_db()

        self.assertEqual(receipt.status, receipt.Status.RECEIVED)
        self.assertEqual(batch.quantity_received, 2)
        self.assertEqual(batch.quantity_available, 2)
        self.assertEqual(
            StockLedger.objects.filter(
                transaction_type=StockLedger.TransactionType.RECEIPT,
                reference=ledger_reference,
            ).count(),
            1,
        )

    def test_receipt_verification_succeeds_only_once(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-VERIFY-ONCE-001",
        )
        receipt = self.create_receipt(
            order,
            "VERIFY-ONCE-BATCH",
        )
        batch = receipt.items.get().batch
        ledger_reference = (
            f"PO-{order.order_no}-Receipt-{receipt.id}"
        )

        client = APIClient()
        client.force_authenticate(user=self.user)
        url = (
            f"/api/v1/supply-chain/receipts/"
            f"{receipt.id}/verify/"
        )

        first_response = client.patch(url, {}, format="json")
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(first_response.data, {"status": "verified"})

        second_response = client.patch(url, {}, format="json")
        self.assertEqual(second_response.status_code, 409)

        receipt.refresh_from_db()
        batch.refresh_from_db()

        self.assertEqual(receipt.status, receipt.Status.VERIFIED)
        self.assertEqual(batch.quantity_received, 2)
        self.assertEqual(batch.quantity_available, 2)
        self.assertEqual(
            StockLedger.objects.filter(
                transaction_type=StockLedger.TransactionType.RECEIPT,
                reference=ledger_reference,
            ).count(),
            1,
        )

    def test_rejected_receipt_cannot_be_verified(self):
        order = self.make_purchase_order(
            self.item,
            "RCPT-VERIFY-REJECTED-001",
        )
        receipt = self.create_receipt(
            order,
            "VERIFY-REJECTED-BATCH",
        )
        receipt.status = receipt.Status.REJECTED
        receipt.save(update_fields=["status"])

        client = APIClient()
        client.force_authenticate(user=self.user)
        url = (
            f"/api/v1/supply-chain/receipts/"
            f"{receipt.id}/verify/"
        )

        response = client.patch(url, {}, format="json")

        self.assertEqual(response.status_code, 409)

        receipt.refresh_from_db()
        self.assertEqual(receipt.status, receipt.Status.REJECTED)


    def test_receipt_preserves_existing_batch_cost_and_records_incoming_cost(self):
        batch = self.make_batch(
            self.destination,
            "COST-CONSISTENCY-BATCH",
        )
        order = self.make_purchase_order(
            self.item,
            "RCPT-COST-CONSISTENCY-001",
        )

        receipt = self.create_receipt(
            order,
            "COST-CONSISTENCY-BATCH",
            unit_cost="15.00",
        )

        batch.refresh_from_db()
        receipt_entry = StockLedger.objects.get(
            transaction_type=StockLedger.TransactionType.RECEIPT,
            reference=f"PO-{order.order_no}-Receipt-{receipt.id}",
        )

        self.assertEqual(batch.quantity_received, 7)
        self.assertEqual(batch.quantity_available, 7)
        self.assertEqual(batch.unit_cost, Decimal("12.50"))
        self.assertEqual(receipt_entry.quantity, 2)
        self.assertEqual(receipt_entry.cost_price, Decimal("15.00"))

    def test_inventory_valuation_uses_stored_batch_cost(self):
        batch = self.make_batch(
            self.destination,
            "VALUATION-STORED-COST-BATCH",
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.get(
            "/api/v1/supply-chain/stock/valuation/"
        )

        self.assertEqual(response.status_code, 200)

        valued_batch = next(
            row for row in response.data["batches"]
            if row["batch_id"] == batch.id
        )

        self.assertEqual(
            Decimal(str(valued_batch["unit_cost"])),
            Decimal("12.50"),
        )
        self.assertEqual(
            Decimal(str(valued_batch["stock_value"])),
            Decimal("62.50"),
        )
        self.assertEqual(
            Decimal(str(response.data["total_inventory_value"])),
            Decimal("62.50"),
        )

    def test_stock_summary_quantity_reconciles_with_batch_valuation(self):
        batch = self.make_batch(
            self.destination,
            "STOCK-RECONCILIATION-BATCH",
        )

        StockLedger.objects.create(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            quantity=5,
            reference="STOCK-RECONCILIATION-RECEIPT",
            cost_price=Decimal("12.50"),
            performed_by=self.user,
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        stock_response = client.get(
            "/api/v1/supply-chain/stock/"
        )
        valuation_response = client.get(
            "/api/v1/supply-chain/stock/valuation/"
        )

        self.assertEqual(stock_response.status_code, 200)
        self.assertEqual(valuation_response.status_code, 200)

        stock_item = next(
            row for row in stock_response.data
            if row["item"] == self.item.name
        )

        valued_batch = next(
            row for row in valuation_response.data["batches"]
            if row["batch_id"] == batch.id
        )

        self.assertEqual(stock_item["stock"], 5)
        self.assertEqual(valued_batch["quantity_available"], 5)
        self.assertEqual(
            stock_item["stock"],
            valued_batch["quantity_available"],
        )

    def test_stock_adjustment_reconciles_stock_summary_and_valuation(self):
        batch = self.make_batch(
            self.destination,
            "STOCK-ADJUSTMENT-RECONCILIATION-BATCH",
        )

        # Establish the original stock balance in the ledger.
        StockLedger.objects.create(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            quantity=5,
            reference="STOCK-ADJUSTMENT-RECONCILIATION-RECEIPT",
            cost_price=Decimal("12.50"),
            performed_by=self.user,
        )

        # Adjust the physical stock from 5 to 8.
        serializer = StockAdjustmentSerializer(
            data={
                "location": self.destination.pk,
                "adjustment_no": "STOCK-ADJUSTMENT-RECON-001",
                "reason": "Stock reconciliation test",
                "items": [
                    {
                        "item": self.item.pk,
                        "batch": batch.pk,
                        "adjusted_quantity": 8,
                    }
                ],
            },
            context={"request": self.request},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        adjustment = serializer.save()

        batch.refresh_from_db()

        self.assertEqual(batch.quantity_available, 8)

        adjustment_ledger = StockLedger.objects.get(
            reference=f"Adjustment-{adjustment.adjustment_no}"
        )

        self.assertEqual(adjustment_ledger.quantity, 3)
        self.assertEqual(
            adjustment_ledger.transaction_type,
            StockLedger.TransactionType.ADJUSTMENT,
        )

        # Verify that stock summary and valuation agree after adjustment.
        client = APIClient()
        client.force_authenticate(user=self.user)

        stock_response = client.get(
            "/api/v1/supply-chain/stock/"
        )
        valuation_response = client.get(
            "/api/v1/supply-chain/stock/valuation/"
        )

        self.assertEqual(stock_response.status_code, 200)
        self.assertEqual(valuation_response.status_code, 200)

        stock_item = next(
            row for row in stock_response.data
            if row["item"] == self.item.name
        )

        valued_batch = next(
            row for row in valuation_response.data["batches"]
            if row["batch_id"] == batch.id
        )

        self.assertEqual(stock_item["stock"], 8)
        self.assertEqual(valued_batch["quantity_available"], 8)
        self.assertEqual(
            stock_item["stock"],
            valued_batch["quantity_available"],
        )

    def test_partial_and_final_receipts_reconcile_po_batch_and_ledger(self):
        order = self.make_purchase_order(
            self.item,
            f"RCPT-PARTIAL-{uuid.uuid4().hex[:8].upper()}",
        )
        batch_number = "PARTIAL-RECEIPT-INTEGRATION-BATCH"
        expiry_date = timezone.localdate() + timedelta(days=90)

        def receive(quantity):
            serializer = StockReceiptSerializer(
                context={"request": self.request}
            )
            return serializer.create({
                "purchase_order": order,
                "location": self.destination,
                "items": [{
                    "item": self.item,
                    "quantity_received": quantity,
                    "batch_number": batch_number,
                    "expiry_date": expiry_date,
                    "unit_cost": "12.50",
                }],
            })

        first_receipt = receive(4)

        order.refresh_from_db()
        batch = StockBatch.objects.get(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            batch_number=batch_number,
        )

        self.assertEqual(order.status, PurchaseOrder.Status.APPROVED)
        self.assertEqual(batch.quantity_received, 4)
        self.assertEqual(batch.quantity_available, 4)

        second_receipt = receive(6)

        order.refresh_from_db()
        batch.refresh_from_db()

        self.assertEqual(order.status, PurchaseOrder.Status.RECEIVED)
        self.assertEqual(batch.quantity_received, 10)
        self.assertEqual(batch.quantity_available, 10)
        self.assertEqual(batch.unit_cost, Decimal("12.50"))

        first_reference = (
            f"PO-{order.order_no}-Receipt-{first_receipt.id}"
        )
        second_reference = (
            f"PO-{order.order_no}-Receipt-{second_receipt.id}"
        )

        ledger_entries = StockLedger.objects.filter(
            transaction_type=StockLedger.TransactionType.RECEIPT,
            reference__in=[first_reference, second_reference],
        )

        self.assertEqual(ledger_entries.count(), 2)
        self.assertEqual(
            sum(entry.quantity for entry in ledger_entries),
            10,
        )
        self.assertEqual(
            sum(
                entry.quantity * entry.cost_price
                for entry in ledger_entries
            ),
            Decimal("125.00"),
        )

    def test_receipt_transfer_inventory_and_ledger_reconcile(self):
        order = self.make_purchase_order(
            self.item,
            f"RCPT-TRANSFER-{uuid.uuid4().hex[:8].upper()}",
        )

        receipt = StockReceiptSerializer(
            context={"request": self.request}
        ).create({
            "purchase_order": order,
            "location": self.source,
            "items": [{
                "item": self.item,
                "quantity_received": 10,
                "batch_number": "RECEIPT-TRANSFER-INTEGRATION",
                "expiry_date": timezone.localdate() + timedelta(days=90),
                "unit_cost": "12.50",
            }],
        })

        source_batch = receipt.items.get().batch

        transfer_no = (
            f"TR-RECEIPT-{uuid.uuid4().hex[:8].upper()}"
        )

        transfer = StockTransferSerializer(
            context={"request": self.request}
        ).create({
            "transfer_no": transfer_no,
            "source_location": self.source,
            "destination_location": self.destination,
            "items": [{
                "item": self.item,
                "batch": source_batch,
                "quantity": 4,
            }],
        })

        order.refresh_from_db()
        source_batch.refresh_from_db()

        destination_batch = StockBatch.objects.get(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            batch_number=source_batch.batch_number,
        )

        destination_batch.refresh_from_db()

        self.assertEqual(order.status, PurchaseOrder.Status.RECEIVED)
        self.assertEqual(source_batch.quantity_received, 10)
        self.assertEqual(source_batch.quantity_available, 6)
        self.assertEqual(destination_batch.quantity_received, 4)
        self.assertEqual(destination_batch.quantity_available, 4)
        self.assertEqual(
            source_batch.quantity_available
            + destination_batch.quantity_available,
            10,
        )

        self.assertEqual(source_batch.unit_cost, Decimal("12.50"))
        self.assertEqual(destination_batch.unit_cost, Decimal("12.50"))
        self.assertEqual(transfer.items.get().quantity, 4)

        receipt_reference = (
            f"PO-{order.order_no}-Receipt-{receipt.id}"
        )
        transfer_out_reference = f"Transfer-{transfer_no}-OUT"
        transfer_in_reference = f"Transfer-{transfer_no}-IN"

        ledger_entries = StockLedger.objects.filter(
            reference__in=[
                receipt_reference,
                transfer_out_reference,
                transfer_in_reference,
            ]
        )

        self.assertEqual(ledger_entries.count(), 3)
        self.assertEqual(
            sum(entry.quantity for entry in ledger_entries),
            10,
        )
        self.assertEqual(
            sum(
                entry.quantity * entry.cost_price
                for entry in ledger_entries
            ),
            Decimal("125.00"),
        )

        source_net = sum(
            entry.quantity
            for entry in ledger_entries
            if entry.location_id == self.source.id
        )
        destination_net = sum(
            entry.quantity
            for entry in ledger_entries
            if entry.location_id == self.destination.id
        )

        self.assertEqual(source_net, 6)
        self.assertEqual(destination_net, 4)

    def test_stock_ledger_api_only_returns_current_facility_entries(self):
        other_item = InventoryItem.objects.create(
            facility=self.other_facility,
            name="Other Facility Reagent",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

        own_entry = StockLedger.objects.create(
            facility=self.facility,
            item=self.item,
            location=self.destination,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            quantity=5,
            reference="LEDGER-TENANT-OWN",
            cost_price=Decimal("12.50"),
            performed_by=self.user,
        )

        other_entry = StockLedger.objects.create(
            facility=self.other_facility,
            item=other_item,
            transaction_type=StockLedger.TransactionType.RECEIPT,
            quantity=9,
            reference="LEDGER-TENANT-OTHER",
            cost_price=Decimal("15.00"),
            performed_by=self.user,
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.get("/api/v1/supply-chain/ledger/")

        self.assertEqual(response.status_code, 200)

        returned_ids = {
            row["id"] for row in response.data
        }

        self.assertIn(own_entry.id, returned_ids)
        self.assertNotIn(other_entry.id, returned_ids)

    def test_stock_ledger_api_returns_empty_for_admin_without_facility(self):
        user_without_facility = User.objects.create_user(
            email="ledger-no-facility@example.com",
            password="Strong-Test-Password-123!",
            facility=None,
            role="admin",
        )

        client = APIClient()
        client.force_authenticate(user=user_without_facility)

        response = client.get("/api/v1/supply-chain/ledger/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_non_admin_cannot_access_stock_ledger_api(self):
        non_admin = User.objects.create_user(
            email="ledger-non-admin@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="doctor",
        )

        client = APIClient()
        client.force_authenticate(user=non_admin)

        response = client.get("/api/v1/supply-chain/ledger/")

        self.assertEqual(response.status_code, 403)

    def test_stock_ledger_api_rejects_write_operations(self):
        client = APIClient()
        client.force_authenticate(user=self.user)

        url = "/api/v1/supply-chain/ledger/"

        responses = [
            client.post(url, {}, format="json"),
            client.put(url, {}, format="json"),
            client.patch(url, {}, format="json"),
            client.delete(url),
        ]

        for response in responses:
            self.assertEqual(response.status_code, 405)

class PurchaseOrderRegressionTests(TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex[:10].upper()

        self.facility = Facility.objects.create(
            name="Purchase Order Test Facility",
            facility_code=f"PO-TEST-{suffix}",
            type="Hospital",
        )
        self.other_facility = Facility.objects.create(
            name="Other Purchase Order Facility",
            facility_code=f"PO-OTHER-{suffix}",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email=f"po-admin-{suffix.lower()}@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )
        self.request = SimpleNamespace(user=self.user)

        self.supplier = Supplier.objects.create(
            facility=self.facility,
            name=f"Test Supplier {suffix}",
            supplier_code=f"SUP-{suffix}",
            is_active=True,
        )
        self.item = InventoryItem.objects.create(
            facility=self.facility,
            name=f"Test Inventory Item {suffix}",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )

    def make_payload(self, **overrides):
        payload = {
            "order_no": f"PO-{uuid.uuid4().hex[:12].upper()}",
            "supplier": self.supplier.pk,
            "status": PurchaseOrder.Status.DRAFT,
            "items": [
                {
                    "item": self.item.pk,
                    "quantity": 5,
                    "unit_price": "12.50",
                }
            ],
        }
        payload.update(overrides)
        return payload

    def make_serializer(self, payload):
        return PurchaseOrderSerializer(
            data=payload,
            context={"request": self.request},
        )

    def test_creation_assigns_facility_to_order_and_items(self):
        serializer = self.make_serializer(self.make_payload())

        self.assertTrue(serializer.is_valid(), serializer.errors)
        order = serializer.save()

        self.assertEqual(order.facility_id, self.facility.id)
        self.assertEqual(order.ordered_by_id, self.user.id)

        order_item = order.items.get()
        self.assertEqual(order_item.facility_id, self.facility.id)
        self.assertEqual(order_item.item_id, self.item.id)

    def test_creation_rejects_supplier_from_another_facility(self):
        foreign_supplier = Supplier.objects.create(
            facility=self.other_facility,
            name=f"Foreign Supplier {uuid.uuid4().hex[:8]}",
            supplier_code=f"FOREIGN-{uuid.uuid4().hex[:8]}",
        )

        serializer = self.make_serializer(
            self.make_payload(supplier=foreign_supplier.pk)
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("supplier", serializer.errors)

    def test_creation_rejects_inactive_supplier(self):
        self.supplier.is_active = False
        self.supplier.save(update_fields=["is_active"])

        serializer = self.make_serializer(self.make_payload())

        self.assertFalse(serializer.is_valid())
        self.assertIn("supplier", serializer.errors)

    def test_creation_rejects_inventory_item_from_another_facility(self):
        foreign_item = InventoryItem.objects.create(
            facility=self.other_facility,
            name=f"Foreign Item {uuid.uuid4().hex[:8]}",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )

        serializer = self.make_serializer(
            self.make_payload(
                items=[
                    {
                        "item": foreign_item.pk,
                        "quantity": 2,
                        "unit_price": "10.00",
                    }
                ]
            )
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("items", serializer.errors)

    def test_creation_rejects_later_workflow_statuses(self):
        for status in (
            PurchaseOrder.Status.APPROVED,
            PurchaseOrder.Status.RECEIVED,
            PurchaseOrder.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                serializer = self.make_serializer(
                    self.make_payload(
                        order_no=f"PO-{uuid.uuid4().hex[:12].upper()}",
                        status=status,
                    )
                )

                self.assertFalse(serializer.is_valid())
                self.assertIn("status", serializer.errors)

    def test_creation_rejects_empty_items(self):
        serializer = self.make_serializer(
            self.make_payload(items=[])
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("items", serializer.errors)

    def test_approval_endpoint_approves_valid_order(self):
        order = PurchaseOrder.objects.create(
            facility=self.facility,
            order_no=f"PO-{uuid.uuid4().hex[:12].upper()}",
            supplier=self.supplier,
            status=PurchaseOrder.Status.DRAFT,
            ordered_by=self.user,
        )
        PurchaseOrderItem.objects.create(
            facility=self.facility,
            order=order,
            item=self.item,
            quantity=5,
            unit_price=Decimal("12.50"),
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.patch(
            f"/api/v1/supply-chain/orders/{order.pk}/approve/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "approved"})

        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.Status.APPROVED)

    def test_approval_endpoint_rejects_order_without_items(self):
        order = PurchaseOrder.objects.create(
            facility=self.facility,
            order_no=f"PO-{uuid.uuid4().hex[:12].upper()}",
            supplier=self.supplier,
            status=PurchaseOrder.Status.DRAFT,
            ordered_by=self.user,
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.patch(
            f"/api/v1/supply-chain/orders/{order.pk}/approve/"
        )

        self.assertEqual(response.status_code, 400)

        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.Status.DRAFT)

    def test_approval_endpoint_rejects_already_approved_order(self):
        order = PurchaseOrder.objects.create(
            facility=self.facility,
            order_no=f"PO-{uuid.uuid4().hex[:12].upper()}",
            supplier=self.supplier,
            status=PurchaseOrder.Status.APPROVED,
            ordered_by=self.user,
        )
        PurchaseOrderItem.objects.create(
            facility=self.facility,
            order=order,
            item=self.item,
            quantity=5,
            unit_price=Decimal("12.50"),
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.patch(
            f"/api/v1/supply-chain/orders/{order.pk}/approve/"
        )

        self.assertEqual(response.status_code, 400)

        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.Status.APPROVED)

    def test_approval_endpoint_cannot_access_another_facility_order(self):
        foreign_order = PurchaseOrder.objects.create(
            facility=self.other_facility,
            order_no=f"PO-{uuid.uuid4().hex[:12].upper()}",
            status=PurchaseOrder.Status.DRAFT,
        )

        client = APIClient()
        client.force_authenticate(user=self.user)

        response = client.patch(
            f"/api/v1/supply-chain/orders/{foreign_order.pk}/approve/"
        )

        self.assertEqual(response.status_code, 404)


class StockAdjustmentImmutabilityAPITests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Adjustment Test Facility",
            facility_code="ADJUSTMENT-TEST-001",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email="adjustment-test@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
            role="admin",
        )
        self.location = StoreLocation.objects.create(
            facility=self.facility,
            name="Adjustment Test Store",
            code="ADJ-TEST-STORE",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        self.adjustment = StockAdjustment.objects.create(
            facility=self.facility,
            adjustment_no="ADJ-IMMUTABLE-001",
            location=self.location,
            reason="Physical stock count",
            adjusted_by=self.user,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = (
            f"/api/v1/supply-chain/adjustments/"
            f"{self.adjustment.pk}/"
        )

    def test_adjustment_cannot_be_updated_or_deleted(self):
        patch_response = self.client.patch(
            self.url,
            {"reason": "Changed reason"},
            format="json",
        )
        put_response = self.client.put(
            self.url,
            {"reason": "Changed reason"},
            format="json",
        )
        delete_response = self.client.delete(self.url)

        self.assertEqual(patch_response.status_code, 405)
        self.assertEqual(put_response.status_code, 405)
        self.assertEqual(delete_response.status_code, 405)

        self.adjustment.refresh_from_db()
        self.assertEqual(
            self.adjustment.reason,
            "Physical stock count",
        )
        self.assertTrue(
            StockAdjustment.objects.filter(
                pk=self.adjustment.pk
            ).exists()
        )

    def test_inactive_location_is_rejected(self):
        self.location.is_active = False
        self.location.save(update_fields=["is_active"])

        serializer = StockAdjustmentSerializer(
            data={
                "location": self.location.pk,
                "adjustment_no": "ADJ-INACTIVE-001",
                "reason": "Inactive location test",
                "items": [],
            },
            context={"request": SimpleNamespace(user=self.user)},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("location", serializer.errors)
        self.assertIn(
            "inactive store location",
            str(serializer.errors["location"]).lower(),
        )

    def test_status_is_read_only(self):
        serializer = StockAdjustmentSerializer(
            instance=self.adjustment,
            context={"request": SimpleNamespace(user=self.user)},
        )

        self.assertIn("status", serializer.fields)
        self.assertTrue(serializer.fields["status"].read_only)

    def make_adjustment_batch(self, batch_number):
        item = InventoryItem.objects.create(
            facility=self.facility,
            name=f"Adjustment Test Item {batch_number}",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

        batch = StockBatch.objects.create(
            facility=self.facility,
            item=item,
            location=self.location,
            batch_number=batch_number,
            quantity_received=10,
            quantity_available=5,
            unit_cost=Decimal("12.50"),
        )

        return item, batch

    def test_stock_increase_creates_positive_adjustment_ledger_entry(self):
        item, batch = self.make_adjustment_batch("ADJ-INCREASE-001")

        serializer = StockAdjustmentSerializer(
            data={
                "location": self.location.pk,
                "adjustment_no": "ADJ-INCREASE-001",
                "reason": "Physical stock count increase",
                "items": [
                    {
                        "item": item.pk,
                        "batch": batch.pk,
                        "adjusted_quantity": 8,
                    }
                ],
            },
            context={
                "request": SimpleNamespace(user=self.user)
            },
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        adjustment = serializer.save()

        batch.refresh_from_db()

        self.assertEqual(batch.quantity_available, 8)

        ledger = StockLedger.objects.get(
            reference=f"Adjustment-{adjustment.adjustment_no}"
        )
        self.assertEqual(ledger.quantity, 3)
        self.assertEqual(ledger.transaction_type, "adjustment")
        self.assertEqual(ledger.item_id, item.pk)
        self.assertEqual(ledger.location_id, self.location.pk)
        self.assertEqual(ledger.cost_price, Decimal("12.50"))

    def test_stock_decrease_creates_negative_adjustment_ledger_entry(self):
        item, batch = self.make_adjustment_batch("ADJ-DECREASE-001")

        serializer = StockAdjustmentSerializer(
            data={
                "location": self.location.pk,
                "adjustment_no": "ADJ-DECREASE-001",
                "reason": "Physical stock count decrease",
                "items": [
                    {
                        "item": item.pk,
                        "batch": batch.pk,
                        "adjusted_quantity": 3,
                    }
                ],
            },
            context={
                "request": SimpleNamespace(user=self.user)
            },
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        adjustment = serializer.save()

        batch.refresh_from_db()

        self.assertEqual(batch.quantity_available, 3)

        ledger = StockLedger.objects.get(
            reference=f"Adjustment-{adjustment.adjustment_no}"
        )
        self.assertEqual(ledger.quantity, -2)
        self.assertEqual(ledger.transaction_type, "adjustment")

    def test_unchanged_stock_creates_no_adjustment_ledger_entry(self):
        item, batch = self.make_adjustment_batch("ADJ-UNCHANGED-001")

        serializer = StockAdjustmentSerializer(
            data={
                "location": self.location.pk,
                "adjustment_no": "ADJ-UNCHANGED-001",
                "reason": "Physical stock count unchanged",
                "items": [
                    {
                        "item": item.pk,
                        "batch": batch.pk,
                        "adjusted_quantity": 5,
                    }
                ],
            },
            context={
                "request": SimpleNamespace(user=self.user)
            },
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        adjustment = serializer.save()

        batch.refresh_from_db()

        self.assertEqual(batch.quantity_available, 5)

        self.assertFalse(
            StockLedger.objects.filter(
                reference=f"Adjustment-{adjustment.adjustment_no}"
            ).exists()
        )

        adjustment_item = StockAdjustmentItem.objects.get(
            adjustment=adjustment,
            batch=batch,
        )
        self.assertEqual(adjustment_item.previous_quantity, 5)
        self.assertEqual(adjustment_item.adjusted_quantity, 5)
        self.assertEqual(adjustment_item.difference, 0)