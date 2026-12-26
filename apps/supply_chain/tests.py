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
    PurchaseOrder,
    PurchaseOrderItem,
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

    def create_receipt(self, order, batch_number):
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
                "unit_cost": "12.50",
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
