from datetime import date

from django.test import SimpleTestCase, TestCase
from unittest.mock import patch
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.patients.models import Patient
from apps.clinical.models import (
    Admission,
    Bed,
    BedAssignment,
    Encounter,
    Prescription,
    Room,
    Ward,
)
from apps.clinical.services.admission import (
    assign_bed_to_admission,
    confirm_bed_placement,
    release_bed_from_admission,
)

from apps.clinical.api.views import discharge_patient
from rest_framework.exceptions import ValidationError
from apps.clinical.services.bed_transfer import (
    confirm_bed_transfer,
    transfer_patient_to_bed,
)
from apps.clinical.views import admit_patient, transfer_bed


class InpatientBedAssignmentTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility

        User = get_user_model()

        self.facility = Facility.objects.create(
            name="Inpatient Transfer Test Facility",
            facility_code="IP-TRANSFER-TEST",
            type="CLINIC",
        )
        self.transfer_user = User.objects.create_user(
            email="staff-test-12@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility,
        )

        self.patient = Patient.objects.create(
            first_name="Test",
            last_name="Patient",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="TEST-INPATIENT-001",
        )
        self.encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="TEST-IP-001",
            encounter_type="IPD",
            facility=self.facility,
        )
        self.admission = Admission.objects.create(
            encounter=self.encounter,
            status="APPROVED",
            is_active=True,
        )
        self.ward = Ward.objects.create(
            name="Test Medical Ward",
            ward_type="MEDICAL",
            capacity=10,
            facility=self.facility,
        )
        self.room = Room.objects.create(
            ward=self.ward,
            room_number="TEST-101",
            capacity=2,
        )
        self.bed = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-01",
            status="AVAILABLE",
            is_occupied=False,
        )

    def _place_current_bed(self):
        assignment = assign_bed_to_admission(
            self.admission,
            self.bed,
            assigned_by=self.transfer_user,
        )
        confirm_bed_placement(
            self.admission,
            confirmed_by=self.transfer_user,
        )
        return assignment

    def test_assignment_reserves_bed_until_placement_confirmation(self):
        assignment = assign_bed_to_admission(
            self.admission,
            self.bed,
            assigned_by=self.transfer_user,
        )

        self.assertIsInstance(assignment, BedAssignment)
        self.assertEqual(assignment.admission_id, self.admission.id)
        self.assertEqual(assignment.bed_id, self.bed.id)

        self.bed.refresh_from_db()
        self.admission.refresh_from_db()
        assignment.refresh_from_db()

        self.assertFalse(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "RESERVED")
        self.assertEqual(self.admission.status, "ALLOCATED")
        self.assertEqual(self.admission.room_id, self.room.id)
        self.assertTrue(assignment.is_active)
        self.assertIsNone(assignment.placed_at)

        confirm_bed_placement(
            self.admission,
            confirmed_by=self.transfer_user,
        )

        self.bed.refresh_from_db()
        self.admission.refresh_from_db()
        assignment.refresh_from_db()

        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertEqual(self.admission.status, "PLACED")
        self.assertIsNotNone(assignment.placed_at)
        self.assertEqual(assignment.placed_by_id, self.transfer_user.pk)

    def test_assignment_rejects_second_active_assignment(self):
        assign_bed_to_admission(self.admission, self.bed)

        # Exercise the duplicate-allocation guard rather than the status guard.
        self.admission.status = "APPROVED"
        self.admission.save(update_fields=["status"])

        another_bed = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="AVAILABLE",
            is_occupied=False,
        )

        with self.assertRaisesMessage(
            ValueError,
            "Admission already has an active bed allocation; "
            "use the transfer workflow.",
        ):
            assign_bed_to_admission(self.admission, another_bed)

        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            1,
        )
        another_bed.refresh_from_db()
        self.assertFalse(another_bed.is_occupied)
        self.assertEqual(another_bed.status, "AVAILABLE")

    def test_assignment_rejects_non_available_bed(self):
        self.bed.status = "CLEANING"
        self.bed.save(update_fields=["status"])

        with self.assertRaisesMessage(
            ValueError, "Bed is not available for allocation."
        ):
            assign_bed_to_admission(self.admission, self.bed)

        self.assertFalse(
            BedAssignment.objects.filter(admission=self.admission).exists()
        )

    def test_release_records_timestamp_and_frees_occupied_bed(self):
        assignment = assign_bed_to_admission(self.admission, self.bed)

        released_bed = release_bed_from_admission(self.admission)

        assignment.refresh_from_db()
        released_bed.refresh_from_db()

        self.assertFalse(assignment.is_active)
        self.assertIsNotNone(assignment.released_at)
        self.assertFalse(released_bed.is_occupied)
        self.assertEqual(released_bed.status, "AVAILABLE")

    def test_release_preserves_cleaning_status(self):
        assignment = BedAssignment.objects.create(
            admission=self.admission,
            bed=self.bed,
        )
        self.bed.is_occupied = True
        self.bed.status = "CLEANING"
        self.bed.save(update_fields=["is_occupied", "status"])

        release_bed_from_admission(self.admission)

        assignment.refresh_from_db()
        self.bed.refresh_from_db()

        self.assertFalse(assignment.is_active)
        self.assertIsNotNone(assignment.released_at)
        self.assertFalse(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "CLEANING")


    def test_discharge_plan_serializer_accepts_confirmed_active_admission(self):
        from types import SimpleNamespace
        from apps.clinical.serializers import DischargePlanSerializer

        self._place_current_bed()
        request = SimpleNamespace(user=self.transfer_user)
        serializer = DischargePlanSerializer(
            data={
                "admission": self.admission.pk,
                "expected_discharge_date": date.today(),
            },
            context={"request": request},
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_discharge_plan_serializer_rejects_admission_without_confirmed_placement(self):
        from types import SimpleNamespace
        from apps.clinical.serializers import DischargePlanSerializer

        request = SimpleNamespace(user=self.transfer_user)
        serializer = DischargePlanSerializer(
            data={
                "admission": self.admission.pk,
                "expected_discharge_date": date.today(),
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("admission", serializer.errors)

    def test_discharge_plan_serializer_prevents_admission_reassignment(self):
        from types import SimpleNamespace
        from apps.clinical.models import DischargePlan
        from apps.clinical.serializers import DischargePlanSerializer

        plan = DischargePlan.objects.create(
            admission=self.admission,
            expected_discharge_date=date.today(),
        )
        another_encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="TEST-IP-002",
            encounter_type="IPD",
            facility=self.facility,
        )
        another_admission = Admission.objects.create(
            encounter=another_encounter,
            status="APPROVED",
            is_active=True,
        )

        request = SimpleNamespace(user=self.transfer_user)
        serializer = DischargePlanSerializer(
            plan,
            data={"admission": another_admission.pk},
            partial=True,
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("admission", serializer.errors)

    def _prepare_discharge_readiness(self):
        from django.utils import timezone
        from apps.core.models import UserAccessGrant
        from apps.clinical.models import (
            DischargePlan,
            MedicationReconciliation,
        )
        from apps.clinical.services.discharge import (
            DEFAULT_CHECKLIST,
            create_default_discharge_checklist,
        )

        UserAccessGrant.objects.get_or_create(
            facility=self.facility,
            user=self.transfer_user,
            module="clinical_admissions",
            action="discharge",
            defaults={"granted_by": self.transfer_user},
        )

        plan = DischargePlan.objects.create(
            admission=self.admission,
            expected_discharge_date=date.today(),
            transport_required=False,
            status="READY",
            created_by=self.transfer_user,
            approved_by=self.transfer_user,
        )

        create_default_discharge_checklist(plan)

        completed_at = timezone.now()
        required_items = [
            item for item in DEFAULT_CHECKLIST
            if item != "Transport arranged"
        ]

        from apps.clinical.models import DischargeChecklist

        DischargeChecklist.objects.filter(
            plan=plan,
            item__in=required_items,
        ).update(
            completed=True,
            completed_by=self.transfer_user,
            completed_at=completed_at,
        )

        MedicationReconciliation.objects.create(
            admission=self.admission,
            completed_by=self.transfer_user,
            approved_by=self.transfer_user,
            status="APPROVED",
            completed_at=completed_at,
            approved_at=completed_at,
        )

        return plan

    def _submit_discharge(self):
        request = APIRequestFactory().post(
            "/api/v1/clinical/discharge/",
            {"encounter": self.encounter.id},
            format="json",
        )
        force_authenticate(request, user=self.transfer_user)
        return discharge_patient(request)

    def _discharge_permission_api_client(self):
        from rest_framework.test import APIClient
        from apps.core.models import UserAccessGrant

        self.assertFalse(self.transfer_user.is_superuser)
        self.assertFalse(
            UserAccessGrant.objects.filter(
                facility=self.facility,
                user=self.transfer_user,
                module="clinical_discharge",
            ).exists()
        )

        client = APIClient()
        client.force_authenticate(user=self.transfer_user)
        return client

    def _make_permission_test_discharge_plan(self):
        from apps.clinical.models import DischargePlan

        return DischargePlan.objects.create(
            admission=self.admission,
            expected_discharge_date=date.today(),
            created_by=self.transfer_user,
        )

    def test_discharge_plan_list_requires_view_grant(self):
        client = self._authorized_discharge_permission_api_client()

        response = client.get("/api/v1/clinical/discharge-plans/")

        self.assertEqual(response.status_code, 403)

    def test_discharge_plan_create_requires_create_grant(self):
        client = self._authorized_discharge_permission_api_client()

        response = client.post(
            "/api/v1/clinical/discharge-plans/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        from apps.clinical.models import DischargePlan
        self.assertFalse(
            DischargePlan.objects.filter(admission=self.admission).exists()
        )

    def test_discharge_plan_update_requires_update_grant(self):
        plan = self._make_permission_test_discharge_plan()
        client = self._authorized_discharge_permission_api_client()

        response = client.patch(
            f"/api/v1/clinical/discharge-plans/{plan.id}/",
            {"notes": "Unauthorized update attempt"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        plan.refresh_from_db()
        self.assertEqual(plan.notes, "")

    def test_mark_discharge_plan_ready_requires_update_grant(self):
        plan = self._make_permission_test_discharge_plan()
        client = self._authorized_discharge_permission_api_client()

        response = client.post(
            f"/api/v1/clinical/discharge-plans/{plan.id}/mark-ready/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        plan.refresh_from_db()
        self.assertEqual(plan.status, "PLANNED")

    def test_complete_medication_reconciliation_requires_update_grant(self):
        from apps.clinical.models import MedicationReconciliation

        reconciliation = MedicationReconciliation.objects.create(
            admission=self.admission,
            status="PENDING",
        )
        client = self._authorized_discharge_permission_api_client()

        response = client.post(
            f"/api/v1/clinical/medication-reconciliation/{reconciliation.id}/complete/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        reconciliation.refresh_from_db()
        self.assertEqual(reconciliation.status, "PENDING")

    def test_approve_medication_reconciliation_requires_update_grant(self):
        from apps.clinical.models import MedicationReconciliation

        reconciliation = MedicationReconciliation.objects.create(
            admission=self.admission,
            status="COMPLETED",
        )
        client = self._authorized_discharge_permission_api_client()

        response = client.post(
            f"/api/v1/clinical/medication-reconciliation/{reconciliation.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        reconciliation.refresh_from_db()
        self.assertEqual(reconciliation.status, "COMPLETED")
    def _grant_discharge_action(self, action):
        from apps.core.models import UserAccessGrant

        UserAccessGrant.objects.get_or_create(
            facility=self.facility,
            user=self.transfer_user,
            module="clinical_discharge",
            action=action,
            defaults={"granted_by": self.transfer_user},
        )

    def _authorized_discharge_permission_api_client(self):
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(user=self.transfer_user)
        return client
    def test_discharge_plan_list_allowed_with_view_grant(self):
        from apps.clinical.models import DischargePlan

        self._grant_discharge_action("view")
        plan = self._make_permission_test_discharge_plan()
        client = self._authorized_discharge_permission_api_client()

        response = client.get("/api/v1/clinical/discharge-plans/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            any(item["id"] == plan.id for item in response.data)
        )

    def test_discharge_plan_create_allowed_with_create_grant(self):
        from apps.clinical.models import (
            DischargePlan,
            DischargeChecklist,
            MedicationReconciliation,
        )

        self._grant_discharge_action("create")
        self._place_current_bed()
        self.encounter.status = "ADMITTED"
        self.encounter.save(update_fields=["status"])

        client = self._authorized_discharge_permission_api_client()
        response = client.post(
            "/api/v1/clinical/discharge-plans/",
            {
                "admission": self.admission.id,
                "expected_discharge_date": date.today().isoformat(),
                "destination": "HOME",
                "transport_required": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        plan = DischargePlan.objects.get(admission=self.admission)
        self.assertEqual(plan.created_by_id, self.transfer_user.id)
        self.assertTrue(
            DischargeChecklist.objects.filter(plan=plan).exists()
        )
        self.assertTrue(
            MedicationReconciliation.objects.filter(
                admission=self.admission
            ).exists()
        )


    def test_discharge_plan_update_rejected_after_ready(self):
        self._grant_discharge_action("update")
        plan = self._make_permission_test_discharge_plan()

        plan.status = "READY"
        plan.notes = "Approved discharge plan"
        plan.save(update_fields=["status", "notes"])

        client = self._authorized_discharge_permission_api_client()

        response = client.patch(
            f"/api/v1/clinical/discharge-plans/{plan.id}/",
            {"notes": "Attempted post-approval change"},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)

        plan.refresh_from_db()
        self.assertEqual(plan.status, "READY")
        self.assertEqual(plan.notes, "Approved discharge plan")

    def test_discharge_plan_update_allowed_with_update_grant(self):
        self._grant_discharge_action("update")
        plan = self._make_permission_test_discharge_plan()
        client = self._authorized_discharge_permission_api_client()

        response = client.patch(
            f"/api/v1/clinical/discharge-plans/{plan.id}/",
            {"notes": "Updated discharge planning notes"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        plan.refresh_from_db()
        self.assertEqual(
            plan.notes,
            "Updated discharge planning notes",
        )
    def test_discharge_denied_without_explicit_discharge_grant(self):
        self.assertFalse(self.transfer_user.is_superuser)

        assignment = self._place_current_bed()

        self.encounter.status = "ADMITTED"
        self.encounter.save(update_fields=["status"])

        response = self._submit_discharge()

        self.assertEqual(response.status_code, 403)
        self.assertIn(
            "clinical_admissions.discharge",
            str(response.data),
        )

        self.encounter.refresh_from_db()
        self.admission.refresh_from_db()
        assignment.refresh_from_db()
        self.bed.refresh_from_db()

        self.assertEqual(self.encounter.status, "ADMITTED")
        self.assertTrue(self.admission.is_active)
        self.assertEqual(self.admission.status, "PLACED")
        self.assertTrue(assignment.is_active)
        self.assertIsNone(assignment.released_at)
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "OCCUPIED")
    def test_discharge_releases_bed_and_updates_admission(self):
        assignment = self._place_current_bed()
        self._prepare_discharge_readiness()

        response = self._submit_discharge()

        self.assertEqual(response.status_code, 200)

        self.encounter.refresh_from_db()
        self.admission.refresh_from_db()
        assignment.refresh_from_db()
        self.bed.refresh_from_db()

        self.assertEqual(self.encounter.status, "CLOSED")
        self.assertFalse(self.admission.is_active)
        self.assertEqual(self.admission.status, "DISCHARGED")
        self.assertIsNotNone(self.admission.discharge_date)
        self.assertFalse(assignment.is_active)
        self.assertIsNotNone(assignment.released_at)
        self.assertFalse(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "AVAILABLE")

    def test_discharge_releases_all_active_bed_assignments(self):
        first_assignment = BedAssignment.objects.create(
            admission=self.admission,
            bed=self.bed,
            is_active=True,
        )
        second_bed = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="OCCUPIED",
            is_occupied=True,
        )
        second_assignment = BedAssignment.objects.create(
            admission=self.admission,
            bed=second_bed,
            is_active=True,
        )

        self.bed.status = "OCCUPIED"
        self.bed.is_occupied = True
        self.bed.save(update_fields=["is_occupied", "status"])

        self.admission.status = "PLACED"
        self.admission.save(update_fields=["status"])
        self.encounter.status = "ADMITTED"
        self.encounter.save(update_fields=["status"])

        self._prepare_discharge_readiness()

        response = self._submit_discharge()

        self.assertEqual(response.status_code, 200)

        for assignment in (first_assignment, second_assignment):
            assignment.refresh_from_db()
            self.assertFalse(assignment.is_active)
            self.assertIsNotNone(assignment.released_at)

        for bed in (self.bed, second_bed):
            bed.refresh_from_db()
            self.assertFalse(bed.is_occupied)
            self.assertEqual(bed.status, "AVAILABLE")

    def test_discharge_rejects_admission_without_discharge_plan(self):
        self._place_current_bed()

        from apps.core.models import UserAccessGrant

        UserAccessGrant.objects.get_or_create(
            facility=self.facility,
            user=self.transfer_user,
            module="clinical_admissions",
            action="discharge",
            defaults={"granted_by": self.transfer_user},
        )

        response = self._submit_discharge()

        self.assertEqual(response.status_code, 400)
        self.assertIn("discharge plan", response.data["error"].lower())

        self.admission.refresh_from_db()
        self.encounter.refresh_from_db()
        self.bed.refresh_from_db()

        self.assertTrue(self.admission.is_active)
        self.assertEqual(self.admission.status, "PLACED")
        self.assertEqual(self.encounter.status, "ADMITTED")
        self.assertTrue(self.bed.is_occupied)

    def test_transfer_reserves_destination_then_confirms_and_releases_source(self):
        from apps.core.models import AuditLog

        old_assignment = self._place_current_bed()
        new_bed = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="AVAILABLE",
            is_occupied=False,
        )

        new_assignment = transfer_patient_to_bed(
            self.admission,
            new_bed,
            assigned_by=self.transfer_user,
            reason="Clinical monitoring",
        )

        old_assignment.refresh_from_db()
        new_assignment.refresh_from_db()
        self.bed.refresh_from_db()
        new_bed.refresh_from_db()
        self.admission.refresh_from_db()

        # Reservation must not release or occupy the source/destination prematurely.
        self.assertTrue(old_assignment.is_active)
        self.assertIsNone(old_assignment.released_at)
        self.assertTrue(new_assignment.is_active)
        self.assertIsNone(new_assignment.placed_at)
        self.assertEqual(new_assignment.bed_id, new_bed.pk)
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertFalse(new_bed.is_occupied)
        self.assertEqual(new_bed.status, "RESERVED")
        self.assertEqual(self.admission.status, "PLACED")
        self.assertEqual(self.admission.room_id, self.room.pk)
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            2,
        )

        allocation_audit = AuditLog.objects.get(
            action="bed_transfer_allocated",
            object_id=str(new_assignment.pk),
        )
        self.assertEqual(allocation_audit.facility_id, self.facility.pk)
        self.assertEqual(allocation_audit.user_id, self.transfer_user.pk)

        confirmed = confirm_bed_transfer(
            self.admission,
            new_assignment.pk,
            confirmed_by=self.transfer_user,
        )

        old_assignment.refresh_from_db()
        confirmed.refresh_from_db()
        self.bed.refresh_from_db()
        new_bed.refresh_from_db()
        self.admission.refresh_from_db()

        self.assertFalse(old_assignment.is_active)
        self.assertIsNotNone(old_assignment.released_at)
        self.assertTrue(confirmed.is_active)
        self.assertIsNotNone(confirmed.placed_at)
        self.assertEqual(confirmed.placed_by_id, self.transfer_user.pk)
        self.assertFalse(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "AVAILABLE")
        self.assertTrue(new_bed.is_occupied)
        self.assertEqual(new_bed.status, "OCCUPIED")
        self.assertEqual(self.admission.room_id, new_bed.room_id)
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            1,
        )

        confirmation_audit = AuditLog.objects.get(
            action="bed_transfer_confirmed",
            object_id=str(confirmed.pk),
        )
        self.assertEqual(confirmation_audit.facility_id, self.facility.pk)
        self.assertEqual(confirmation_audit.user_id, self.transfer_user.pk)

    def test_transfer_rejects_cleaning_destination_without_releasing_old_bed(self):
        old_assignment = self._place_current_bed()
        destination = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="CLEANING",
            is_occupied=False,
        )

        with self.assertRaisesMessage(
            ValidationError, "Selected destination bed is not available."
        ):
            transfer_patient_to_bed(self.admission, destination, assigned_by=self.transfer_user)

        old_assignment.refresh_from_db()
        self.bed.refresh_from_db()
        destination.refresh_from_db()

        self.assertTrue(old_assignment.is_active)
        self.assertIsNone(old_assignment.released_at)
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertFalse(destination.is_occupied)
        self.assertEqual(destination.status, "CLEANING")

    def test_transfer_rejects_occupied_destination_without_releasing_old_bed(self):
        old_assignment = self._place_current_bed()
        destination = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="OCCUPIED",
            is_occupied=True,
        )

        with self.assertRaisesMessage(
            ValidationError, "Selected destination bed is not available."
        ):
            transfer_patient_to_bed(self.admission, destination, assigned_by=self.transfer_user)

        old_assignment.refresh_from_db()
        self.bed.refresh_from_db()

        self.assertTrue(old_assignment.is_active)
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission, is_active=True
            ).count(),
            1,
        )

    def test_transfer_rejects_destination_in_another_facility(self):
        from apps.core.models import AuditLog, Facility

        old_assignment = self._place_current_bed()

        other_facility = Facility.objects.create(
            name="Other Inpatient Facility",
            facility_code="IP-OTHER-TEST",
            type="CLINIC",
        )
        other_ward = Ward.objects.create(
            name="Other Facility Ward",
            ward_type="MEDICAL",
            capacity=5,
            facility=other_facility,
        )
        other_room = Room.objects.create(
            ward=other_ward,
            room_number="OTHER-101",
            capacity=2,
        )
        destination = Bed.objects.create(
            room=other_room,
            bed_number="OTHER-BED-01",
            status="AVAILABLE",
            is_occupied=False,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "The bed must belong to the admission's facility.",
        ):
            transfer_patient_to_bed(
                self.admission,
                destination,
                assigned_by=self.transfer_user,
                reason="Cross-facility rejection test",
            )

        old_assignment.refresh_from_db()
        self.bed.refresh_from_db()
        destination.refresh_from_db()

        self.assertTrue(old_assignment.is_active)
        self.assertIsNone(old_assignment.released_at)
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertFalse(destination.is_occupied)
        self.assertEqual(destination.status, "AVAILABLE")
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            1,
        )
        self.assertFalse(
            AuditLog.objects.filter(
                action="bed_transfer_allocated",
            ).exists()
        )

    def test_transfer_rejects_inactive_admission(self):
        self._place_current_bed()
        self.admission.is_active = False
        self.admission.save(update_fields=["is_active"])
        destination = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="AVAILABLE",
            is_occupied=False,
        )

        with self.assertRaisesMessage(
            ValidationError, "Admission is not active."
        ):
            transfer_patient_to_bed(self.admission, destination, assigned_by=self.transfer_user)

        self.bed.refresh_from_db()
        destination.refresh_from_db()

        self.assertTrue(self.bed.is_occupied)
        self.assertFalse(destination.is_occupied)

    def test_transfer_rejects_admission_without_active_assignment(self):
        self.admission.status = "PLACED"
        self.admission.save(update_fields=["status"])

        destination = Bed.objects.create(
            room=self.room,
            bed_number="TEST-BED-02",
            status="AVAILABLE",
            is_occupied=False,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "Transfer requires exactly one active, confirmed bed assignment.",
        ):
            transfer_patient_to_bed(self.admission, destination, assigned_by=self.transfer_user)

        destination.refresh_from_db()
        self.assertFalse(destination.is_occupied)
        self.assertEqual(destination.status, "AVAILABLE")
        self.assertFalse(
            BedAssignment.objects.filter(
                admission=self.admission, is_active=True
            ).exists()
        )


    def _post_transfer_endpoint(self, payload, authenticated=True):
        request = APIRequestFactory().post(
            "/api/v1/clinical/transfer-bed/",
            payload,
            format="json",
        )

        if authenticated:
            class AuthenticatedTestUser:
                is_authenticated = True
                is_active = True
                is_anonymous = False

            force_authenticate(request, user=AuthenticatedTestUser())

        return transfer_bed(request)

    def test_transfer_endpoint_rejects_missing_admission(self):
        response = self._post_transfer_endpoint({"bed": self.bed.id})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "Admission ID is required.")

    def test_transfer_endpoint_rejects_missing_bed(self):
        response = self._post_transfer_endpoint(
            {"admission": self.admission.id}
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"], "Bed ID is required.")

    def test_transfer_endpoint_rejects_malformed_ids(self):
        response = self._post_transfer_endpoint(
            {"admission": "not-an-id", "bed": self.bed.id}
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("positive integers", response.data["error"])

    def test_transfer_endpoint_returns_404_for_missing_admission_record(self):
        missing_id = (
            Admission.objects.order_by("-pk").values_list("pk", flat=True).first()
            or 0
        ) + 10000

        response = self._post_transfer_endpoint(
            {"admission": missing_id, "bed": self.bed.id}
        )

        self.assertEqual(response.status_code, 404)

    def test_transfer_endpoint_requires_authentication(self):
        response = self._post_transfer_endpoint(
            {"admission": self.admission.id, "bed": self.bed.id},
            authenticated=False,
        )

        self.assertEqual(response.status_code, 401)

    def test_admit_endpoint_rejects_unauthorized_user_without_allocating_bed(self):
        second_patient = Patient.objects.create(
            first_name="Admission",
            last_name="Unauthorized",
            date_of_birth=date(1988, 5, 12),
            gender="F",
            national_id="TEST-ADMIT-UNAUTH-001",
        )
        second_encounter = Encounter.objects.create(
            patient=second_patient,
            visit_number="TEST-IP-UNAUTH-001",
            encounter_type="IPD",
        )

        self.bed.status = "OCCUPIED"
        self.bed.is_occupied = True
        self.bed.save(update_fields=["status", "is_occupied"])

        class AuthenticatedTestUser:
            is_authenticated = True
            is_active = True
            is_anonymous = False
            is_superuser = False
            role = "nurse"
            facility_id = None

        request = APIRequestFactory().post(
            "/api/v1/clinical/admit/",
            {"encounter": second_encounter.id, "bed": self.bed.id},
            format="json",
        )
        force_authenticate(request, user=AuthenticatedTestUser())

        response = admit_patient(request)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Admission.objects.filter(encounter=second_encounter).exists()
        )

        self.bed.refresh_from_db()
        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertTrue(self.bed.is_occupied)

# ============================================================
# ENCOUNTER FACILITY ISOLATION
# ============================================================

from django.contrib.auth import get_user_model
from apps.core.models import Facility
from apps.clinical.views import (
    EncounterCreateView,
    EncounterDetailView,
    DoctorPrescriptionListCreateView,
    close_encounter,
    set_encounter_payer,
)


class EncounterFacilityScopeTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.User = get_user_model()

        self.facility_a = Facility.objects.create(
            name="Encounter Test Facility A",
            facility_code="ENC-TEST-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Encounter Test Facility B",
            facility_code="ENC-TEST-B",
            type="CLINIC",
        )

        self.user_a = self.User.objects.create_user(
            email="staff-test-13@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_b = self.User.objects.create_user(
            email="staff-test-14@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_b,
        )
        self.user_without_facility = self.User.objects.create_user(
            email="staff-test-15@example.com",
            password="test-password",
            role="doctor",
            facility=None,
        )
        self.finance_user_a = self.User.objects.create_user(
            email="staff-test-16@example.com",
            password="test-password",
            role="finance",
            facility=self.facility_a,
        )
        self.finance_user_b = self.User.objects.create_user(
            email="staff-test-17@example.com",
            password="test-password",
            role="finance",
            facility=self.facility_b,
        )

        from apps.core.models import UserAccessGrant

        for user, facility in (
            (self.user_a, self.facility_a),
            (self.user_b, self.facility_b),
        ):
            for action in ("view", "create"):
                UserAccessGrant.objects.get_or_create(
                    facility=facility,
                    user=user,
                    module="clinical_vitals",
                    action=action,
                    defaults={"granted_by": user},
                )

        self.patient = Patient.objects.create(
            first_name="Encounter",
            last_name="Facility Test",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="ENC-FACILITY-TEST-001",
            created_by=self.user_a,
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="ENC-FAC-A-001",
            encounter_type="OPD",
            facility=self.facility_a,
            created_by=self.user_a,
            doctor=self.user_a,
        )

    def test_finance_user_can_assign_cash_payer(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/payer/",
            {"payer_category": "CASH_PRIVATE"},
            format="json",
        )
        force_authenticate(request, user=self.finance_user_a)

        response = set_encounter_payer(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 200, response.data)
        self.encounter_a.refresh_from_db()
        self.assertEqual(
            self.encounter_a.payer_category,
            "CASH_PRIVATE",
        )
        self.assertIsNone(self.encounter_a.insurance_provider_id)
        self.assertIsNone(self.encounter_a.insurance_plan_id)
        self.assertIsNone(self.encounter_a.insurance_policy_id)

    def test_finance_user_cannot_change_other_facility_payer(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/payer/",
            {"payer_category": "CASH_PRIVATE"},
            format="json",
        )
        force_authenticate(request, user=self.finance_user_b)

        response = set_encounter_payer(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 404)
        self.encounter_a.refresh_from_db()
        self.assertIsNone(self.encounter_a.payer_category)

    def test_sha_payer_rejects_commercial_insurance_references(self):
        from apps.insurance.models import InsuranceProvider

        provider = InsuranceProvider.objects.create(
            facility=self.facility_a,
            name="Test Commercial Insurer",
            code="TEST-COMM-001",
        )
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/payer/",
            {
                "payer_category": "SHA_PHC",
                "insurance_provider": provider.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.finance_user_a)

        response = set_encounter_payer(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 400)
        self.assertIn("SHA payer selection", response.data["error"])
        self.encounter_a.refresh_from_db()
        self.assertIsNone(self.encounter_a.payer_category)

    def test_policy_assigns_its_linked_plan_when_plan_is_omitted(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.insurance.models import (
            InsuranceProvider,
            InsurancePlan,
            InsurancePolicy,
        )

        provider = InsuranceProvider.objects.create(
            facility=self.facility_a,
            name="Test Private Insurer",
            code="TEST-PRIVATE-001",
        )
        plan = InsurancePlan.objects.create(
            facility=self.facility_a,
            provider=provider,
            name="Test Comprehensive Plan",
            code="TEST-PLAN-001",
        )
        today = timezone.localdate()
        policy = InsurancePolicy.objects.create(
            facility=self.facility_a,
            patient=self.patient,
            provider=provider,
            plan=plan,
            policy_number="TEST-POLICY-001",
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=30),
        )
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/payer/",
            {
                "payer_category": "PRIVATE_INSURANCE",
                "insurance_provider": provider.pk,
                "insurance_policy": policy.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.finance_user_a)

        response = set_encounter_payer(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 200, response.data)
        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.insurance_provider_id, provider.pk)
        self.assertEqual(self.encounter_a.insurance_policy_id, policy.pk)
        self.assertEqual(self.encounter_a.insurance_plan_id, plan.pk)

    def test_policy_with_inactive_linked_plan_is_rejected(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.insurance.models import (
            InsuranceProvider,
            InsurancePlan,
            InsurancePolicy,
        )

        provider = InsuranceProvider.objects.create(
            facility=self.facility_a,
            name="Test Inactive Plan Insurer",
            code="TEST-INACTIVE-001",
        )
        plan = InsurancePlan.objects.create(
            facility=self.facility_a,
            provider=provider,
            name="Inactive Test Plan",
            code="TEST-INACTIVE-PLAN-001",
            is_active=False,
        )
        today = timezone.localdate()
        policy = InsurancePolicy.objects.create(
            facility=self.facility_a,
            patient=self.patient,
            provider=provider,
            plan=plan,
            policy_number="TEST-POLICY-INACTIVE-001",
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=30),
        )
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/payer/",
            {
                "payer_category": "PRIVATE_INSURANCE",
                "insurance_provider": provider.pk,
                "insurance_policy": policy.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.finance_user_a)

        response = set_encounter_payer(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 400)
        self.assertIn("linked insurance plan is inactive", response.data["error"])
        self.encounter_a.refresh_from_db()
        self.assertIsNone(self.encounter_a.payer_category)

    def test_create_assigns_authenticated_users_facility_and_creator(self):
        request = self.factory.post(
            "/api/v1/clinical/encounters/",
            {
                "patient": self.patient.pk,
                "visit_number": "ENC-FAC-CREATE-001",
                "encounter_type": "OPD",
                "facility": self.facility_b.pk,
                "created_by": self.user_b.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = EncounterCreateView.as_view()(request)

        self.assertEqual(response.status_code, 201, response.data)

        encounter = Encounter.objects.get(
            visit_number="ENC-FAC-CREATE-001"
        )
        self.assertEqual(encounter.facility_id, self.facility_a.pk)
        self.assertEqual(encounter.created_by_id, self.user_a.pk)
        self.assertEqual(encounter.status, "WAITING")

    def test_create_rejects_user_without_facility(self):
        request = self.factory.post(
            "/api/v1/clinical/encounters/",
            {
                "patient": self.patient.pk,
                "visit_number": "ENC-NO-FACILITY-001",
                "encounter_type": "OPD",
            },
            format="json",
        )
        force_authenticate(request, user=self.user_without_facility)

        response = EncounterCreateView.as_view()(request)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Encounter.objects.filter(
                visit_number="ENC-NO-FACILITY-001"
            ).exists()
        )

    def test_detail_allows_same_facility_encounter(self):
        request = self.factory.get(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/"
        )
        force_authenticate(request, user=self.user_a)

        response = EncounterDetailView.as_view()(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.encounter_a.pk)

    def test_detail_hides_other_facility_encounter(self):
        request = self.factory.get(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/"
        )
        force_authenticate(request, user=self.user_b)

        response = EncounterDetailView.as_view()(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 404)

    def test_close_hides_other_facility_encounter(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/close/",
            {},
            format="json",
        )
        force_authenticate(request, user=self.user_b)

        response = close_encounter(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 404)

        self.encounter_a.refresh_from_db()
        self.assertNotEqual(self.encounter_a.status, "CLOSED")

    def test_close_allows_same_facility_encounter(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/close/",
            {},
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = close_encounter(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 200)

        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.status, "CLOSED")
        self.assertIsNotNone(self.encounter_a.end_time)

    def test_close_rejects_user_without_facility(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/close/",
            {},
            format="json",
        )
        force_authenticate(request, user=self.user_without_facility)

        response = close_encounter(request, pk=self.encounter_a.pk)

        self.assertEqual(response.status_code, 403)

        self.encounter_a.refresh_from_db()
        self.assertNotEqual(self.encounter_a.status, "CLOSED")


    def test_vital_create_accepts_same_facility_encounter(self):
        from apps.clinical.models import Vital
        from apps.clinical.views import VitalCreateView

        request = self.factory.post(
            "/api/v1/clinical/vitals/",
            {
                "encounter": self.encounter_a.pk,
                "temperature": "36.5",
            },
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = VitalCreateView.as_view()(request)

        self.assertEqual(response.status_code, 201, response.data)
        vital = Vital.objects.get(encounter=self.encounter_a)
        self.assertEqual(vital.recorded_by_id, self.user_a.pk)

    def test_vital_create_rejects_other_facility_encounter(self):
        from apps.clinical.models import Vital
        from apps.clinical.views import VitalCreateView

        request = self.factory.post(
            "/api/v1/clinical/vitals/",
            {
                "encounter": self.encounter_a.pk,
                "temperature": "36.5",
            },
            format="json",
        )
        force_authenticate(request, user=self.user_b)

        response = VitalCreateView.as_view()(request)

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Vital.objects.filter(encounter=self.encounter_a).exists())

    def test_get_vitals_hides_other_facility_records(self):
        from apps.clinical.models import Vital
        from apps.clinical.views import get_vitals

        Vital.objects.create(
            encounter=self.encounter_a,
            temperature="37.2",
            recorded_by=self.user_a,
        )

        request = self.factory.get(
            f"/api/v1/clinical/vitals/{self.encounter_a.pk}/"
        )
        force_authenticate(request, user=self.user_b)

        response = get_vitals(request, encounter_id=self.encounter_a.pk)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"message": "No vitals recorded"})

    def test_vitals_chart_returns_only_current_facility_records(self):
        from apps.clinical.models import Vital
        from apps.clinical.views import PatientVitalsChartView

        encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="ENC-FAC-B-001",
            encounter_type="OPD",
            facility=self.facility_b,
            created_by=self.user_b,
            doctor=self.user_b,
        )

        vital_a = Vital.objects.create(
            encounter=self.encounter_a,
            temperature="36.5",
            recorded_by=self.user_a,
        )
        vital_b = Vital.objects.create(
            encounter=encounter_b,
            temperature="38.0",
            recorded_by=self.user_b,
        )

        request_a = self.factory.get(
            f"/api/v1/clinical/patients/{self.patient.pk}/vitals-chart/"
        )
        force_authenticate(request_a, user=self.user_a)
        response_a = PatientVitalsChartView.as_view()(
            request_a,
            patient_id=self.patient.pk,
        )

        request_b = self.factory.get(
            f"/api/v1/clinical/patients/{self.patient.pk}/vitals-chart/"
        )
        force_authenticate(request_b, user=self.user_b)
        response_b = PatientVitalsChartView.as_view()(
            request_b,
            patient_id=self.patient.pk,
        )

        self.assertEqual(response_a.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response_a.data],
            [vital_a.pk],
        )
        self.assertEqual(response_b.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response_b.data],
            [vital_b.pk],
        )

    def test_routed_consult_start_hides_other_facility_encounter(self):
        from apps.clinical.api.views import (
            start_consultation as start_existing_consultation,
        )

        request = self.factory.post(
            "/api/v1/clinical/consult/start/",
            {"encounter": self.encounter_a.pk},
            format="json",
        )
        force_authenticate(request, user=self.user_b)

        response = start_existing_consultation(request)

        self.assertEqual(response.status_code, 404)
        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.status, "WAITING")

    def test_routed_consult_start_allows_same_facility_encounter(self):
        from apps.clinical.api.views import (
            start_consultation as start_existing_consultation,
        )

        request = self.factory.post(
            "/api/v1/clinical/consult/start/",
            {"encounter": self.encounter_a.pk},
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = start_existing_consultation(request)

        self.assertEqual(response.status_code, 200, response.data)
        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.status, "CONSULTATION")

    def test_create_consultation_assigns_users_facility_and_creator(self):
        from unittest.mock import patch
        from apps.clinical.views import start_consultation

        request = self.factory.post(
            "/api/v1/clinical/consult/start/",
            {"patient_id": self.patient.pk},
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        with patch("apps.clinical.views.send_dashboard_event"):
            response = start_consultation(request)

        self.assertEqual(response.status_code, 200, response.data)
        encounter = Encounter.objects.get(pk=response.data["encounter_id"])
        self.assertEqual(encounter.facility_id, self.facility_a.pk)
        self.assertEqual(encounter.created_by_id, self.user_a.pk)
        self.assertEqual(encounter.doctor_id, self.user_a.pk)
        self.assertEqual(encounter.status, "CONSULTATION")

    def test_end_consultation_hides_other_facility_encounter(self):
        from apps.clinical.views import end_consultation

        request = self.factory.post(
            f"/api/v1/clinical/consult/{self.encounter_a.pk}/end/",
            {},
            format="json",
        )
        force_authenticate(request, user=self.user_b)

        response = end_consultation(
            request,
            encounter_id=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 404)
        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.status, "WAITING")
        self.assertIsNone(self.encounter_a.end_time)

class PrescriptionFacilityScopeTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.User = get_user_model()

        self.facility_a = Facility.objects.create(
            name="Prescription Test Facility A",
            facility_code="RX-TEST-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Prescription Test Facility B",
            facility_code="RX-TEST-B",
            type="CLINIC",
        )

        self.user_a = self.User.objects.create_user(
            email="staff-test-18@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_b = self.User.objects.create_user(
            email="staff-test-19@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_b,
        )
        self.user_without_facility = self.User.objects.create_user(
            email="staff-test-20@example.com",
            password="test-password",
            role="doctor",
            facility=None,
        )

        self.patient = Patient.objects.create(
            first_name="Prescription",
            last_name="Facility Test",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="RX-FACILITY-TEST-001",
            created_by=self.user_a,
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="RX-FAC-A-001",
            encounter_type="OPD",
            facility=self.facility_a,
            created_by=self.user_a,
            doctor=self.user_a,
        )

    def prescription_payload(self, encounter_id=None):
        return {
            "encounter": encounter_id or self.encounter_a.pk,
            "drug": "Paracetamol",
            "strength": "500 mg",
            "dose": "1",
            "unit": "tablet",
            "route": "ORAL",
            "frequency": "Three times daily",
            "duration_days": 3,
            "quantity": 9,
            "indication": "Pain",
            "instructions": "Take after meals",
            "generic_substitution": True,
            "patient": 999999,
            "facility": self.facility_b.pk,
            "prescribed_by": self.user_b.pk,
            "status": "DISPENSED",
        }

    def test_create_derives_patient_facility_prescriber_and_status(self):
        request = self.factory.post(
            "/api/v1/clinical/prescriptions/",
            self.prescription_payload(),
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = DoctorPrescriptionListCreateView.as_view()(request)

        self.assertEqual(response.status_code, 201, response.data)

        prescription = Prescription.objects.get()
        self.assertEqual(prescription.encounter_id, self.encounter_a.pk)
        self.assertEqual(prescription.patient_id, self.patient.pk)
        self.assertEqual(prescription.facility_id, self.facility_a.pk)
        self.assertEqual(prescription.prescribed_by_id, self.user_a.pk)
        self.assertEqual(prescription.status, "PENDING_PHARMACY")
        self.assertEqual(prescription.quantity, 9)

    def test_create_rejects_other_facility_encounter(self):
        encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="RX-FAC-B-001",
            encounter_type="OPD",
            facility=self.facility_b,
            created_by=self.user_b,
            doctor=self.user_b,
        )

        request = self.factory.post(
            "/api/v1/clinical/prescriptions/",
            self.prescription_payload(encounter_b.pk),
            format="json",
        )
        force_authenticate(request, user=self.user_a)

        response = DoctorPrescriptionListCreateView.as_view()(request)

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Prescription.objects.exists())

    def test_list_only_returns_current_facility_prescriptions(self):
        Prescription.objects.create(
            encounter=self.encounter_a,
            patient=self.patient,
            facility=self.facility_a,
            drug="Paracetamol",
            strength="500 mg",
            dose="1",
            unit="tablet",
            route="ORAL",
            frequency="Three times daily",
            duration_days=3,
            quantity=9,
            prescribed_by=self.user_a,
        )

        request = self.factory.get("/api/v1/clinical/prescriptions/")
        force_authenticate(request, user=self.user_b)

        response = DoctorPrescriptionListCreateView.as_view()(request)

        self.assertEqual(response.status_code, 200, response.data)
        if isinstance(response.data, dict):
            self.assertEqual(response.data["count"], 0)
        else:
            self.assertEqual(len(response.data), 0)

    def test_create_rejects_user_without_facility(self):
        request = self.factory.post(
            "/api/v1/clinical/prescriptions/",
            self.prescription_payload(),
            format="json",
        )
        force_authenticate(request, user=self.user_without_facility)

        response = DoctorPrescriptionListCreateView.as_view()(request)

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Prescription.objects.exists())

class OPDCompletionGuardrailTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility
        from rest_framework.test import APIRequestFactory
        from apps.clinical.views import (
            NursingAssessmentCreateView,
            active_doctors,
            assign_encounter_doctor,
            doctor_dashboard,
        )

        self.User = get_user_model()
        self.Facility = Facility
        self.factory = APIRequestFactory()
        self.assessment_view = NursingAssessmentCreateView.as_view()
        self.dashboard_view = doctor_dashboard
        self.active_doctors_view = active_doctors
        self.assign_doctor_view = assign_encounter_doctor

        self.facility_a = Facility.objects.create(
            name="OPD Guardrail Facility A",
            facility_code="OPD-GUARD-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="OPD Guardrail Facility B",
            facility_code="OPD-GUARD-B",
            type="CLINIC",
        )

        self.nurse = self.User.objects.create_user(
            email="staff-test-21@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.doctor = self.User.objects.create_user(
            email="staff-test-22@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.other_doctor = self.User.objects.create_user(
            email="staff-test-23@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_b,
        )
        self.second_doctor = self.User.objects.create_user(
            email="staff-test-24@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.inactive_doctor = self.User.objects.create_user(
            email="staff-test-25@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
            is_active=False,
        )

        from apps.core.models import UserAccessGrant

        for action in ("create", "view", "update"):
            UserAccessGrant.objects.get_or_create(
                facility=self.facility_a,
                user=self.nurse,
                module="clinical_nursing",
                action=action,
                defaults={"granted_by": self.nurse},
            )

        self.patient = Patient.objects.create(
            first_name="OPD",
            last_name="Guardrail Patient",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="OPD-GUARDRAIL-001",
            created_by=self.doctor,
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="OPD-GUARD-A-001",
            encounter_type="OPD",
            facility=self.facility_a,
            doctor=self.doctor,
            created_by=self.doctor,
            status="WAITING",
        )
        self.encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="OPD-GUARD-B-001",
            encounter_type="OPD",
            facility=self.facility_b,
            doctor=self.doctor,
            created_by=self.other_doctor,
            status="CONSULTATION",
        )
        self.completed_encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="OPD-GUARD-A-002",
            encounter_type="OPD",
            facility=self.facility_a,
            doctor=self.doctor,
            created_by=self.doctor,
            status="COMPLETED",
        )

    def test_nurse_can_assess_same_facility_and_is_recorded_as_assessor(self):
        from rest_framework.test import force_authenticate
        from apps.clinical.models import NursingAssessment

        request = self.factory.post(
            "/api/v1/clinical/nursing-assessments/",
            {
                "encounter": self.encounter_a.pk,
                "general_appearance": "Stable",
                "assessed_by": self.doctor.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assessment_view(request)

        self.assertEqual(response.status_code, 201, response.data)
        assessment = NursingAssessment.objects.get(
            encounter=self.encounter_a,
        )
        self.assertEqual(assessment.assessed_by_id, self.nurse.pk)

    def test_nurse_cannot_assess_another_facility_encounter(self):
        from rest_framework.test import force_authenticate
        from apps.clinical.models import NursingAssessment

        request = self.factory.post(
            "/api/v1/clinical/nursing-assessments/",
            {
                "encounter": self.encounter_b.pk,
                "general_appearance": "Stable",
            },
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assessment_view(request)

        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            NursingAssessment.objects.filter(
                encounter=self.encounter_b,
            ).exists()
        )

    def test_doctor_cannot_create_nursing_assessment(self):
        from rest_framework.test import force_authenticate
        from apps.clinical.models import NursingAssessment

        request = self.factory.post(
            "/api/v1/clinical/nursing-assessments/",
            {
                "encounter": self.encounter_a.pk,
                "general_appearance": "Stable",
            },
            format="json",
        )
        force_authenticate(request, user=self.doctor)

        response = self.assessment_view(request)

        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            NursingAssessment.objects.filter(
                encounter=self.encounter_a,
            ).exists()
        )

    def test_doctor_dashboard_only_returns_active_own_facility_encounters(self):
        from rest_framework.test import force_authenticate

        request = self.factory.get("/api/v1/clinical/doctor-dashboard/")
        force_authenticate(request, user=self.doctor)

        response = self.dashboard_view(request)

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {
            item["encounter_id"] for item in response.data
        }
        self.assertEqual(returned_ids, {self.encounter_a.pk})


    def test_nurse_directory_lists_only_active_doctors_in_own_facility(self):
        request = self.factory.get("/api/v1/clinical/active-doctors/")
        force_authenticate(request, user=self.nurse)

        response = self.active_doctors_view(request)

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {doctor["id"] for doctor in response.data}
        self.assertEqual(
            returned_ids,
            {self.doctor.pk, self.second_doctor.pk},
        )
        self.assertNotIn(self.other_doctor.pk, returned_ids)
        self.assertNotIn(self.inactive_doctor.pk, returned_ids)

    def test_nurse_can_initially_assign_doctor_and_assignment_is_audited(self):
        from apps.core.models import AuditLog

        self.encounter_a.doctor = None
        self.encounter_a.save(update_fields=["doctor"])

        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
            {"doctor_id": self.doctor.pk},
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assign_doctor_view(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.doctor_id, self.doctor.pk)
        self.assertFalse(response.data["reassigned"])

        audit = AuditLog.objects.get(
            facility=self.facility_a,
            user=self.nurse,
            model="Encounter",
            object_id=str(self.encounter_a.pk),
        )
        self.assertEqual(audit.action, "Doctor assigned to encounter")
        self.assertIsNone(audit.metadata["previous_doctor_id"])
        self.assertEqual(audit.metadata["new_doctor_id"], self.doctor.pk)
        self.assertEqual(audit.metadata["assigned_by_user_id"], self.nurse.pk)

    def test_nurse_can_reassign_doctor_and_audit_preserves_old_and_new_ids(self):
        from apps.core.models import AuditLog

        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
            {"doctor_id": self.second_doctor.pk},
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assign_doctor_view(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["reassigned"])
        self.assertEqual(
            response.data["previous_doctor_id"],
            self.doctor.pk,
        )

        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.doctor_id, self.second_doctor.pk)

        audit = AuditLog.objects.get(
            facility=self.facility_a,
            user=self.nurse,
            model="Encounter",
            object_id=str(self.encounter_a.pk),
        )
        self.assertEqual(audit.action, "Doctor reassigned on encounter")
        self.assertEqual(audit.metadata["previous_doctor_id"], self.doctor.pk)
        self.assertEqual(audit.metadata["new_doctor_id"], self.second_doctor.pk)

    def test_assigning_same_doctor_is_noop_without_duplicate_audit(self):
        from apps.core.models import AuditLog

        before_count = AuditLog.objects.filter(
            facility=self.facility_a,
            model="Encounter",
            object_id=str(self.encounter_a.pk),
        ).count()

        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
            {"doctor_id": self.doctor.pk},
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assign_doctor_view(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data["reassigned"])

        after_count = AuditLog.objects.filter(
            facility=self.facility_a,
            model="Encounter",
            object_id=str(self.encounter_a.pk),
        ).count()
        self.assertEqual(after_count, before_count)

    def test_assignment_rejects_other_facility_and_inactive_doctors(self):
        for doctor in (self.other_doctor, self.inactive_doctor):
            with self.subTest(doctor=doctor.email):
                request = self.factory.post(
                    f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
                    {"doctor_id": doctor.pk},
                    format="json",
                )
                force_authenticate(request, user=self.nurse)

                response = self.assign_doctor_view(
                    request,
                    pk=self.encounter_a.pk,
                )

                self.assertEqual(response.status_code, 400, response.data)

        self.encounter_a.refresh_from_db()
        self.assertEqual(self.encounter_a.doctor_id, self.doctor.pk)

    def test_assignment_rejects_cross_facility_and_completed_encounters(self):
        cross_facility_request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_b.pk}/assign-doctor/",
            {"doctor_id": self.doctor.pk},
            format="json",
        )
        force_authenticate(cross_facility_request, user=self.nurse)

        cross_facility_response = self.assign_doctor_view(
            cross_facility_request,
            pk=self.encounter_b.pk,
        )
        self.assertEqual(cross_facility_response.status_code, 404)

        completed_request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.completed_encounter.pk}/assign-doctor/",
            {"doctor_id": self.doctor.pk},
            format="json",
        )
        force_authenticate(completed_request, user=self.nurse)

        completed_response = self.assign_doctor_view(
            completed_request,
            pk=self.completed_encounter.pk,
        )
        self.assertEqual(completed_response.status_code, 400)

    def test_doctor_cannot_list_or_assign_doctors(self):
        directory_request = self.factory.get(
            "/api/v1/clinical/active-doctors/"
        )
        force_authenticate(directory_request, user=self.doctor)

        directory_response = self.active_doctors_view(directory_request)
        self.assertEqual(directory_response.status_code, 403)

        assignment_request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
            {"doctor_id": self.second_doctor.pk},
            format="json",
        )
        force_authenticate(assignment_request, user=self.doctor)

        assignment_response = self.assign_doctor_view(
            assignment_request,
            pk=self.encounter_a.pk,
        )
        self.assertEqual(assignment_response.status_code, 403)

    def test_assignment_rejects_boolean_doctor_id(self):
        request = self.factory.post(
            f"/api/v1/clinical/encounters/{self.encounter_a.pk}/assign-doctor/",
            {"doctor_id": True},
            format="json",
        )
        force_authenticate(request, user=self.nurse)

        response = self.assign_doctor_view(
            request,
            pk=self.encounter_a.pk,
        )

        self.assertEqual(response.status_code, 400, response.data)



class OPDDiagnosisAndNoteFacilityTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility
        from apps.clinical.models import Diagnosis, ClinicalNote
        from rest_framework.test import APIRequestFactory

        self.Diagnosis = Diagnosis
        self.ClinicalNote = ClinicalNote
        self.factory = APIRequestFactory()
        User = get_user_model()

        self.facility_a = Facility.objects.create(
            name="OPD Records Facility A",
            facility_code="OPD-REC-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="OPD Records Facility B",
            facility_code="OPD-REC-B",
            type="CLINIC",
        )
        self.user_a = User.objects.create_user(
            email="staff-test-26@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_b = User.objects.create_user(
            email="staff-test-27@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_b,
        )

        self.patient = Patient.objects.create(
            first_name="OPD",
            last_name="Records Test",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="OPD-RECORDS-TEST-001",
            created_by=self.user_a,
        )
        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="OPD-REC-A-001",
            encounter_type="OPD",
            facility=self.facility_a,
            created_by=self.user_a,
            doctor=self.user_a,
        )
        self.encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="OPD-REC-B-001",
            encounter_type="OPD",
            facility=self.facility_b,
            created_by=self.user_b,
            doctor=self.user_b,
        )

        self.diagnosis_a = Diagnosis.objects.create(
            encounter=self.encounter_a, code="R50.9", name="Fever"
        )
        self.diagnosis_b = Diagnosis.objects.create(
            encounter=self.encounter_b, code="R51.9", name="Headache"
        )
        self.note_a = ClinicalNote.objects.create(
            encounter=self.encounter_a, author=self.user_a, note="Facility A note"
        )
        self.note_b = ClinicalNote.objects.create(
            encounter=self.encounter_b, author=self.user_b, note="Facility B note"
        )

    def _ids(self, response):
        data = response.data
        if isinstance(data, dict) and "results" in data:
            data = data["results"]
        return {item["id"] for item in data}

    def test_diagnosis_list_is_facility_scoped(self):
        from apps.clinical.views import DiagnosisCreateView
        request = self.factory.get("/api/v1/clinical/diagnosis/")
        force_authenticate(request, user=self.user_a)
        response = DiagnosisCreateView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._ids(response), {self.diagnosis_a.pk})

    def test_diagnosis_detail_hides_other_facility(self):
        from apps.clinical.views import DiagnosisDetailView
        request = self.factory.get("/")
        force_authenticate(request, user=self.user_a)
        response = DiagnosisDetailView.as_view()(request, pk=self.diagnosis_b.pk)
        self.assertEqual(response.status_code, 404)

    def test_diagnosis_create_rejects_other_facility(self):
        from apps.clinical.views import DiagnosisCreateView
        request = self.factory.post("/", {
            "encounter": self.encounter_b.pk, "code": "J00", "name": "Cold"
        }, format="json")
        force_authenticate(request, user=self.user_a)
        response = DiagnosisCreateView.as_view()(request)
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(self.Diagnosis.objects.filter(encounter=self.encounter_b, code="J00", name="Cold").exists())

    def test_icd11_diagnosis_create_and_list_preserves_icd10(self):
        from apps.clinical.views import DiagnosisCreateView
        from apps.clinical.models import Diagnosis
        from unittest.mock import patch

        code = "MB4D"
        title = "Headache, not elsewhere classified"
        uri = "http://id.who.int/icd/release/11/2026-01/mms/1405405864"
        release = "2026-01"

        entity = {"code": code, "title": title, "uri": uri}
        payload = {
            "encounter": self.encounter_a.pk,
            "code": code,
            "name": title,
            "coding_system": "ICD11_MMS",
            "coding_uri": uri,
            "coding_release": release,
        }

        with patch(
            "apps.clinical.services.who_icd11.get_who_icd11_entity",
            return_value=entity,
        ) as who_lookup:
            request = self.factory.post(
                "/api/v1/clinical/diagnosis/", payload, format="json"
            )
            force_authenticate(request, user=self.user_a)
            response = DiagnosisCreateView.as_view()(request)

        self.assertEqual(response.status_code, 201, response.data)
        who_lookup.assert_called_once_with(uri)

        created = Diagnosis.objects.get(
            encounter=self.encounter_a,
            code=code,
            coding_system="ICD11_MMS",
        )
        self.assertEqual(created.name, title)
        self.assertEqual(created.coding_uri, uri)
        self.assertEqual(created.coding_release, release)

        self.diagnosis_a.refresh_from_db()
        self.assertEqual(self.diagnosis_a.coding_system, "ICD10")
        self.assertEqual(self.diagnosis_a.code, "R50.9")

        list_request = self.factory.get(
            "/api/v1/clinical/diagnosis/",
            {"encounter": self.encounter_a.pk},
        )
        force_authenticate(list_request, user=self.user_a)
        list_response = DiagnosisCreateView.as_view()(list_request)

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(
            self._ids(list_response),
            {self.diagnosis_a.pk, created.pk},
        )

    def test_note_list_is_facility_scoped(self):
        from apps.clinical.views import ClinicalNoteListCreateView
        request = self.factory.get("/")
        force_authenticate(request, user=self.user_a)
        response = ClinicalNoteListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._ids(response), {self.note_a.pk})

    def test_note_detail_hides_other_facility(self):
        from apps.clinical.views import ClinicalNoteDetailView
        request = self.factory.get("/")
        force_authenticate(request, user=self.user_a)
        response = ClinicalNoteDetailView.as_view()(request, pk=self.note_b.pk)
        self.assertEqual(response.status_code, 404)

    def test_note_create_rejects_other_facility(self):
        from apps.clinical.views import ClinicalNoteListCreateView
        request = self.factory.post("/", {
            "encounter": self.encounter_b.pk,
            "note": "Cross-facility attempt",
            "author": self.user_b.pk,
        }, format="json")
        force_authenticate(request, user=self.user_a)
        response = ClinicalNoteListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(self.ClinicalNote.objects.filter(encounter=self.encounter_b, note="Cross-facility attempt").exists())

    def test_note_author_is_derived_from_authenticated_user(self):
        from apps.clinical.views import ClinicalNoteListCreateView
        request = self.factory.post("/", {
            "encounter": self.encounter_a.pk,
            "note": "Consultation note",
            "author": self.user_b.pk,
        }, format="json")
        force_authenticate(request, user=self.user_a)
        response = ClinicalNoteListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 201, response.data)
        note = self.ClinicalNote.objects.latest("id")
        self.assertEqual(note.author_id, self.user_a.pk)

    def test_diagnosis_cannot_be_moved_to_other_facility(self):
        from apps.clinical.views import DiagnosisDetailView
        request = self.factory.patch("/", {"encounter": self.encounter_b.pk}, format="json")
        force_authenticate(request, user=self.user_a)
        response = DiagnosisDetailView.as_view()(request, pk=self.diagnosis_a.pk)
        self.assertEqual(response.status_code, 403, response.data)
        self.diagnosis_a.refresh_from_db()
        self.assertEqual(self.diagnosis_a.encounter_id, self.encounter_a.pk)

    def test_note_cannot_be_moved_to_other_facility(self):
        from apps.clinical.views import ClinicalNoteDetailView
        request = self.factory.patch("/", {"encounter": self.encounter_b.pk}, format="json")
        force_authenticate(request, user=self.user_a)
        response = ClinicalNoteDetailView.as_view()(request, pk=self.note_a.pk)
        self.assertEqual(response.status_code, 403, response.data)
        self.note_a.refresh_from_db()
        self.assertEqual(self.note_a.encounter_id, self.encounter_a.pk)

class ICD11DiagnosisSerializerValidationTests(SimpleTestCase):
    """Database-free tests for ICD-10 compatibility and ICD-11 validation."""

    CODE = "MB4D"
    TITLE = "Headache, not elsewhere classified"
    URI = "http://id.who.int/icd/release/11/2026-01/mms/1405405864"
    RELEASE = "2026-01"

    def test_who_entity_uri_with_slug_is_accepted(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import get_who_icd11_entity

        uri = (
            "http://id.who.int/icd/release/11/2026-01/"
            "mms/1331849426/other"
        )
        response = Mock()
        response.json.return_value = {
            "code": "BA04.Y",
            "title": "Other specified secondary hypertension",
            "@id": uri,
        }

        with (
            patch("apps.clinical.services.who_icd11.cache.get", return_value=None),
            patch("apps.clinical.services.who_icd11.cache.set"),
            patch("apps.clinical.services.who_icd11._get_access_token", return_value="test-token"),
            patch("apps.clinical.services.who_icd11.requests.get", return_value=response) as request,
        ):
            result = get_who_icd11_entity(uri)

        self.assertEqual(result["code"], "BA04.Y")
        self.assertEqual(result["uri"], uri)
        self.assertEqual(
            request.call_args.args[0],
            "https://id.who.int/icd/release/11/2026-01/mms/1331849426/other",
        )

    def test_who_entity_uri_with_numeric_id_remains_accepted(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import get_who_icd11_entity

        uri = (
            "http://id.who.int/icd/release/11/2026-01/"
            "mms/1405405864"
        )
        response = Mock()
        response.json.return_value = {
            "code": self.CODE,
            "title": self.TITLE,
            "@id": uri,
        }

        with (
            patch("apps.clinical.services.who_icd11.cache.get", return_value=None),
            patch("apps.clinical.services.who_icd11.cache.set"),
            patch("apps.clinical.services.who_icd11._get_access_token", return_value="test-token"),
            patch("apps.clinical.services.who_icd11.requests.get", return_value=response),
        ):
            result = get_who_icd11_entity(uri)

        self.assertEqual(result["code"], self.CODE)
        self.assertEqual(result["uri"], uri)

    def payload(self, **overrides):
        data = {
            "code": self.CODE,
            "name": self.TITLE,
            "coding_system": "ICD11_MMS",
            "coding_uri": self.URI,
            "coding_release": self.RELEASE,
        }
        data.update(overrides)
        return data

    def test_legacy_icd10_does_not_call_who(self):
        from apps.clinical.serializers import DiagnosisSerializer

        with patch(
            "apps.clinical.services.who_icd11.get_who_icd11_entity"
        ) as lookup:
            result = DiagnosisSerializer().validate({
                "code": "R51.9",
                "name": "Headache",
            })

        self.assertEqual(result["code"], "R51.9")
        lookup.assert_not_called()

    def test_valid_icd11_entity_is_accepted(self):
        from apps.clinical.serializers import DiagnosisSerializer

        entity = {
            "code": self.CODE,
            "title": self.TITLE,
            "uri": self.URI,
        }

        with patch(
            "apps.clinical.services.who_icd11.get_who_icd11_entity",
            return_value=entity,
        ) as lookup:
            result = DiagnosisSerializer().validate(self.payload())

        self.assertEqual(result["coding_system"], "ICD11_MMS")
        lookup.assert_called_once_with(self.URI)

    def test_mismatched_code_title_or_uri_is_rejected(self):
        from apps.clinical.serializers import DiagnosisSerializer
        from rest_framework.exceptions import ValidationError

        valid_entity = {
            "code": self.CODE,
            "title": self.TITLE,
            "uri": self.URI,
        }

        mismatches = [
            {"code": "8A8Z", "title": self.TITLE, "uri": self.URI},
            {"code": self.CODE, "title": "Different title", "uri": self.URI},
            {"code": self.CODE, "title": self.TITLE,
             "uri": "http://id.who.int/icd/release/11/2026-01/mms/999"},
        ]

        for entity in mismatches:
            with self.subTest(entity=entity):
                with patch(
                    "apps.clinical.services.who_icd11.get_who_icd11_entity",
                    return_value=entity,
                ):
                    with self.assertRaises(ValidationError):
                        DiagnosisSerializer().validate(self.payload())

    def test_wrong_release_is_rejected_before_who_lookup(self):
        from apps.clinical.serializers import DiagnosisSerializer
        from rest_framework.exceptions import ValidationError

        with patch(
            "apps.clinical.services.who_icd11.get_who_icd11_entity"
        ) as lookup:
            with self.assertRaises(ValidationError):
                DiagnosisSerializer().validate(
                    self.payload(coding_release="2025-01")
                )

        lookup.assert_not_called()

    def test_who_unavailable_returns_service_unavailable(self):
        from apps.clinical.serializers import DiagnosisSerializer
        from rest_framework.exceptions import APIException
        from apps.clinical.services.who_icd11 import WHOICD11Error

        with patch(
            "apps.clinical.services.who_icd11.get_who_icd11_entity",
            side_effect=WHOICD11Error("WHO unavailable"),
        ):
            with self.assertRaises(APIException) as caught:
                DiagnosisSerializer().validate(self.payload())

        self.assertEqual(caught.exception.status_code, 503)


    def test_who_token_rejects_malformed_responses(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import (
            WHOICD11Error,
            _get_access_token,
        )

        invalid_payloads = [
            [],
            None,
            {},
            {"access_token": ""},
            {"access_token": 123},
            {"access_token": "test-token", "expires_in": True},
            {"access_token": "test-token", "expires_in": "3600"},
            {"access_token": "test-token", "expires_in": 0},
            {"access_token": "test-token", "expires_in": float("nan")},
            {"access_token": "test-token", "expires_in": float("inf")},
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = Mock()
                response.json.return_value = payload

                with (
                    patch(
                        "apps.clinical.services.who_icd11.settings.WHO_ICD_CLIENT_ID",
                        "test-client",
                    ),
                    patch(
                        "apps.clinical.services.who_icd11.settings.WHO_ICD_CLIENT_SECRET",
                        "test-secret",
                    ),
                    patch(
                        "apps.clinical.services.who_icd11.cache.get",
                        return_value=None,
                    ),
                    patch(
                        "apps.clinical.services.who_icd11.requests.post",
                        return_value=response,
                    ),
                ):
                    with self.assertRaises(WHOICD11Error):
                        _get_access_token()

    def test_who_entity_rejects_malformed_payloads(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import (
            WHOICD11Error,
            get_who_icd11_entity,
        )

        invalid_payloads = [
            [],
            None,
            {"code": 123, "title": self.TITLE, "@id": self.URI},
            {"code": self.CODE, "title": 123, "@id": self.URI},
            {"code": self.CODE, "title": {"@value": 123}, "@id": self.URI},
            {"code": self.CODE, "title": self.TITLE, "@id": 123},
            {"code": "", "title": self.TITLE, "@id": self.URI},
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = Mock()
                response.json.return_value = payload

                with (
                    patch(
                        "apps.clinical.services.who_icd11.cache.get",
                        return_value=None,
                    ),
                    patch(
                        "apps.clinical.services.who_icd11._get_access_token",
                        return_value="test-token",
                    ),
                    patch(
                        "apps.clinical.services.who_icd11.requests.get",
                        return_value=response,
                    ),
                ):
                    with self.assertRaises(WHOICD11Error):
                        get_who_icd11_entity(self.URI)

    def test_who_entity_rejects_invalid_port_before_request(self):
        from apps.clinical.services.who_icd11 import (
            WHOICD11Error,
            get_who_icd11_entity,
        )

        invalid_uri = (
            "https://id.who.int:9999/icd/release/11/"
            "2026-01/mms/1405405864"
        )

        with patch(
            "apps.clinical.services.who_icd11.requests.get"
        ) as request:
            with self.assertRaises(WHOICD11Error):
                get_who_icd11_entity(invalid_uri)

        request.assert_not_called()

    def test_who_search_rejects_malformed_response_shapes(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import (
            WHOICD11Error,
            search_who_icd11,
        )

        invalid_payloads = [
            [],
            None,
            {"destinationEntities": {}},
            {"destinationEntities": "not-a-list"},
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = Mock()
                response.json.return_value = payload

                with (
                    patch(
                        "apps.clinical.services.who_icd11.cache.get",
                        return_value=None,
                    ),
                    patch(
                        "apps.clinical.services.who_icd11._get_access_token",
                        return_value="test-token",
                    ),
                    patch(
                        "apps.clinical.services.who_icd11.requests.get",
                        return_value=response,
                    ),
                ):
                    with self.assertRaises(WHOICD11Error):
                        search_who_icd11("headache")

    def test_who_search_skips_malformed_individual_entities(self):
        from unittest.mock import Mock
        from apps.clinical.services.who_icd11 import search_who_icd11

        response = Mock()
        response.json.return_value = {
            "destinationEntities": [
                None,
                "invalid",
                {"theCode": "A1", "title": "Valid title", "id": 123},
                {"theCode": "A2", "title": "Valid title", "id": ""},
                {"theCode": 123, "title": "Numeric code", "id": self.URI},
                {"theCode": "A3", "title": 456, "id": self.URI},
                {"theCode": None, "title": "Missing code", "id": self.URI},
                {"theCode": "A4", "title": None, "id": self.URI},
                {
                    "theCode": "MB4D",
                    "title": "Headache",
                    "id": self.URI,
                    "isLeaf": True,
                },
            ]
        }

        with (
            patch(
                "apps.clinical.services.who_icd11.cache.get",
                return_value=None,
            ),
            patch(
                "apps.clinical.services.who_icd11._get_access_token",
                return_value="test-token",
            ),
            patch(
                "apps.clinical.services.who_icd11.requests.get",
                return_value=response,
            ),
            patch("apps.clinical.services.who_icd11.cache.set") as cache_set,
        ):
            results = search_who_icd11("  HEADACHE  ")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["code"], "MB4D")
        self.assertEqual(results[0]["title"], "Headache")
        self.assertEqual(results[0]["uri"], self.URI)
        self.assertTrue(results[0]["is_leaf"])
        self.assertEqual(response.json.call_count, 1)
        cache_set.assert_called_once()

class WardRoomBedFacilityScopeTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.models import Ward, Room, Bed
        from rest_framework.test import APIRequestFactory

        self.User = get_user_model()
        self.Facility = Facility
        self.UserAccessGrant = UserAccessGrant
        self.Ward = Ward
        self.Room = Room
        self.Bed = Bed
        self.factory = APIRequestFactory()

        self.facility_a = Facility.objects.create(
            name="WRB Test Facility A",
            facility_code="WRB-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="WRB Test Facility B",
            facility_code="WRB-B",
            type="CLINIC",
        )

        self.user_a = self.User.objects.create_user(
            email="staff-test-28@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_b = self.User.objects.create_user(
            email="staff-test-29@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_b,
        )
        self.user_without_facility = self.User.objects.create_user(
            email="staff-test-30@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=None,
        )
        self.user_no_grants = self.User.objects.create_user(
            email="staff-test-31@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_allocator = self.User.objects.create_user(
            email="staff-test-32@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_wards_only = self.User.objects.create_user(
            email="staff-test-33@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )

        # Explicit facility-matched grants for ordinary users.
        for user in (self.user_a, self.user_b):
            for module, action in (
                ("clinical_wards", "view"),
                ("clinical_beds", "view"),
            ):
                UserAccessGrant.objects.create(
                    facility=user.facility,
                    user=user,
                    module=module,
                    action=action,
                    granted_by=user,
                )

        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.user_allocator,
            module="clinical_admissions",
            action="allocate_bed",
            granted_by=self.user_allocator,
        )
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.user_wards_only,
            module="clinical_wards",
            action="view",
            granted_by=self.user_wards_only,
        )

        self.superuser = self.User.objects.create_superuser(
            email="staff-test-34@example.com",
            password="TestPassword123!",
            role="admin",
            facility=None,
        )

        # Same ward and room names/numbers are permitted at different facilities.
        self.ward_a = Ward.objects.create(
            facility=self.facility_a,
            name="Medical Ward",
            ward_type="MEDICAL",
        )
        self.ward_b = Ward.objects.create(
            facility=self.facility_b,
            name="Medical Ward",
            ward_type="MEDICAL",
        )

        self.room_a = Room.objects.create(
            ward=self.ward_a,
            room_number="101",
        )
        self.room_b = Room.objects.create(
            ward=self.ward_b,
            room_number="101",
        )

        self.bed_a = Bed.objects.create(
            room=self.room_a,
            bed_number="01",
            status="AVAILABLE",
            is_occupied=False,
        )
        self.bed_b = Bed.objects.create(
            room=self.room_b,
            bed_number="01",
            status="AVAILABLE",
            is_occupied=False,
        )

        self.occupied_bed_a = Bed.objects.create(
            room=self.room_a,
            bed_number="02",
            status="OCCUPIED",
            is_occupied=True,
        )

        # Historical/unresolved ownership must not make beds placeable.
        self.unresolved_ward = Ward.objects.create(
            facility=None,
            name="Unresolved Historical Ward",
            ward_type="MEDICAL",
        )
        self.unresolved_room = Room.objects.create(
            ward=self.unresolved_ward,
            room_number="H01",
        )
        self.unresolved_bed = Bed.objects.create(
            room=self.unresolved_room,
            bed_number="H01",
            status="AVAILABLE",
            is_occupied=False,
        )

    def _request(self, method, path, user, data=None):
        from rest_framework.test import force_authenticate

        request = getattr(self.factory, method)(
            path,
            data=data or {},
            format="json",
        )
        force_authenticate(request, user=user)

        # Serializers receive this raw request directly in these tests.
        request.user = user

        return request

    def test_ward_list_is_facility_scoped(self):
        from apps.clinical.api.ward_views import WardViewSet

        request = self._request("get", "/wards/", self.user_a)
        response = WardViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.ward_a.id},
        )

    def test_room_list_is_facility_scoped(self):
        from apps.clinical.api.ward_views import RoomViewSet

        request = self._request("get", "/rooms/", self.user_a)
        response = RoomViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(self.room_a.id, returned_ids)
        self.assertNotIn(self.room_b.id, returned_ids)

    def test_bed_list_is_facility_scoped(self):
        from apps.clinical.api.ward_views import BedViewSet

        request = self._request("get", "/beds/", self.user_a)
        response = BedViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.bed_a.id, self.occupied_bed_a.id},
        )

    def test_user_without_facility_sees_no_wards_rooms_or_beds(self):
        from apps.clinical.api.ward_views import (
            WardViewSet,
            RoomViewSet,
            BedViewSet,
        )

        cases = [
            (WardViewSet, "/wards/"),
            (RoomViewSet, "/rooms/"),
            (BedViewSet, "/beds/"),
        ]

        for viewset, path in cases:
            with self.subTest(path=path):
                request = self._request(
                    "get", path, self.user_without_facility
                )
                response = viewset.as_view({"get": "list"})(request)
                self.assertEqual(response.status_code, 403)

    def test_ward_list_requires_explicit_view_grant(self):
        from apps.clinical.api.ward_views import WardViewSet

        request = self._request("get", "/wards/", self.user_no_grants)
        response = WardViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 403)

    def test_superuser_can_list_all_facility_owned_records(self):
        from apps.clinical.api.ward_views import (
            WardViewSet,
            RoomViewSet,
            BedViewSet,
        )

        cases = [
            (WardViewSet, "/wards/", {self.ward_a.id, self.ward_b.id}),
            (RoomViewSet, "/rooms/", {self.room_a.id, self.room_b.id}),
            (
                BedViewSet,
                "/beds/",
                {self.bed_a.id, self.bed_b.id, self.occupied_bed_a.id,
                 self.unresolved_bed.id},
            ),
        ]

        for viewset, path, expected_ids in cases:
            with self.subTest(path=path):
                request = self._request("get", path, self.superuser)
                response = viewset.as_view({"get": "list"})(request)
                self.assertEqual(response.status_code, 200)
                returned_ids = {item["id"] for item in response.data}
                self.assertTrue(
                    expected_ids.issubset(returned_ids),
                    msg=f"{path} did not include all expected facility-owned records.",
                )

    def test_available_beds_only_returns_own_facility(self):
        from apps.clinical.api.ward_views import available_beds

        request = self._request("get", "/beds/available/", self.user_a)
        response = available_beds(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.bed_a.id},
        )

    def test_available_beds_allows_admission_allocator_without_bed_view(self):
        from apps.clinical.api.ward_views import available_beds

        request = self._request(
            "get", "/beds/available/", self.user_allocator
        )
        response = available_beds(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.bed_a.id},
        )

    def test_available_beds_rejects_cross_facility_room_filter(self):
        from apps.clinical.api.ward_views import available_beds

        request = self._request(
            "get",
            f"/beds/available/?room={self.room_b.id}",
            self.user_a,
        )
        response = available_beds(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_available_beds_rejects_cross_facility_ward_filter(self):
        from apps.clinical.api.ward_views import available_beds

        request = self._request(
            "get",
            f"/beds/available/?ward={self.ward_b.id}",
            self.user_a,
        )
        response = available_beds(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 0)

    def test_available_beds_excludes_unresolved_ownership_for_superuser(self):
        from apps.clinical.api.ward_views import available_beds

        request = self._request(
            "get", "/beds/available/", self.superuser
        )
        response = available_beds(request)

        returned_ids = {item["id"] for item in response.data}
        self.assertNotIn(self.unresolved_bed.id, returned_ids)
        self.assertIn(self.bed_a.id, returned_ids)
        self.assertIn(self.bed_b.id, returned_ids)

    def test_occupancy_dashboard_is_facility_scoped(self):
        from apps.clinical.api.ward_views import ward_occupancy_dashboard

        request = self._request(
            "get", "/dashboard/ward-occupancy/", self.user_a
        )
        response = ward_occupancy_dashboard(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data["wards"]},
            {self.ward_a.id},
        )
        self.assertEqual(response.data["summary"]["total_beds"], 2)
        self.assertEqual(response.data["summary"]["occupied"], 1)
        self.assertEqual(response.data["summary"]["available"], 1)

    def test_occupancy_dashboard_requires_both_view_grants(self):
        from apps.clinical.api.ward_views import ward_occupancy_dashboard

        request = self._request(
            "get", "/dashboard/ward-occupancy/",
            self.user_wards_only,
        )
        response = ward_occupancy_dashboard(request)

        self.assertEqual(response.status_code, 403)

    def test_occupancy_dashboard_empty_for_user_without_facility(self):
        from apps.clinical.api.ward_views import ward_occupancy_dashboard

        request = self._request(
            "get", "/dashboard/ward-occupancy/",
            self.user_without_facility,
        )
        response = ward_occupancy_dashboard(request)

        self.assertEqual(response.status_code, 403)

    def test_ward_serializer_rejects_clearing_facility(self):
        from apps.clinical.serializers import WardSerializer

        request = self._request(
            "patch", "/wards/", self.user_a,
            {"facility": None},
        )
        serializer = WardSerializer(
            instance=self.ward_a,
            data={"facility": None},
            partial=True,
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("facility", serializer.errors)

    def test_ward_serializer_rejects_changing_facility(self):
        from apps.clinical.serializers import WardSerializer

        request = self._request(
            "patch", "/wards/", self.user_a,
            {
                "facility": self.facility_b.id,
                "name": "Medical Ward A Ownership Change Test",
            },
        )
        serializer = WardSerializer(
            instance=self.ward_a,
            data={
                "facility": self.facility_b.id,
                "name": "Medical Ward A Ownership Change Test",
            },
            partial=True,
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("facility", serializer.errors)

    def test_room_serializer_rejects_other_facility_ward(self):
        from apps.clinical.serializers import RoomSerializer

        request = self._request(
            "post", "/rooms/", self.user_a,
            {"ward": self.ward_b.id, "room_number": "202"},
        )
        serializer = RoomSerializer(
            data={"ward": self.ward_b.id, "room_number": "202"},
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("ward", serializer.errors)

    def test_bed_serializer_rejects_other_facility_room(self):
        from apps.clinical.serializers import BedSerializer

        request = self._request(
            "post", "/beds/", self.user_a,
            {"room": self.room_b.id, "bed_number": "99"},
        )
        serializer = BedSerializer(
            data={"room": self.room_b.id, "bed_number": "99"},
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("room", serializer.errors)

    def test_room_serializer_rejects_unresolved_ward(self):
        from apps.clinical.serializers import RoomSerializer

        request = self._request(
            "post", "/rooms/", self.superuser,
            {"ward": self.unresolved_ward.id, "room_number": "H02"},
        )
        serializer = RoomSerializer(
            data={
                "ward": self.unresolved_ward.id,
                "room_number": "H02",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("ward", serializer.errors)

    def test_bed_serializer_rejects_unresolved_ward(self):
        from apps.clinical.serializers import BedSerializer

        request = self._request(
            "post", "/beds/", self.superuser,
            {"room": self.unresolved_room.id, "bed_number": "H02"},
        )
        serializer = BedSerializer(
            data={
                "room": self.unresolved_room.id,
                "bed_number": "H02",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("room", serializer.errors)



class AdmissionRequestApiTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.models import Diagnosis

        self.User = get_user_model()
        self.Diagnosis = Diagnosis
        self.UserAccessGrant = UserAccessGrant
        self.factory = APIRequestFactory()

        self.facility_a = Facility.objects.create(
            name="Admission Request Facility A",
            facility_code="ADM-REQ-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Admission Request Facility B",
            facility_code="ADM-REQ-B",
            type="CLINIC",
        )

        self.doctor = self.User.objects.create_user(
            email="staff-test-35@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.other_doctor = self.User.objects.create_user(
            email="staff-test-36@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_b,
        )

        self.patient = Patient.objects.create(
            first_name="Admission",
            last_name="Request Patient",
            date_of_birth=date(1985, 4, 12),
            gender="M",
            national_id="ADM-REQ-PATIENT-001",
            created_by=self.doctor,
        )
        self.encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="ADM-REQ-ENC-001",
            encounter_type="IPD",
            facility=self.facility_a,
            created_by=self.doctor,
            doctor=self.doctor,
            status="CONSULTATION",
        )
        self.diagnosis = self.Diagnosis.objects.create(
            encounter=self.encounter,
            code="ADM001",
            name="Admission request test diagnosis",
            is_primary=True,
        )

        self.grant = self.UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.doctor,
            module="clinical_admissions",
            action="create",
            granted_by=self.doctor,
        )

    def _post(self, user=None, payload=None):
        data = {
            "encounter": self.encounter.pk,
            "admission_type": "EMERGENCY",
            "clinical_indication": "Requires inpatient assessment and treatment.",
            "admission_diagnosis": self.diagnosis.pk,
        }
        if payload:
            data.update(payload)

        request = self.factory.post(
            "/api/v1/clinical/admit/",
            data,
            format="json",
        )
        force_authenticate(request, user=user or self.doctor)
        return admit_patient(request)

    def test_doctor_can_submit_request_without_bed_allocation(self):
        from apps.core.models import AuditLog

        response = self._post()

        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["bed_allocation_pending"])

        admission = Admission.objects.get(encounter=self.encounter)
        self.assertEqual(admission.status, "REQUESTED")
        self.assertEqual(admission.requested_by_id, self.doctor.pk)
        self.assertEqual(admission.admission_diagnosis_id, self.diagnosis.pk)
        self.assertFalse(
            BedAssignment.objects.filter(admission=admission).exists()
        )

        self.encounter.refresh_from_db()
        self.assertEqual(self.encounter.status, "CONSULTATION")

        audit = AuditLog.objects.get(
            model="Admission",
            object_id=str(admission.pk),
            action="admission_requested",
        )
        self.assertEqual(audit.facility_id, self.facility_a.pk)
        self.assertEqual(audit.user_id, self.doctor.pk)

    def test_request_requires_explicit_create_grant(self):
        self.grant.delete()

        response = self._post()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Admission.objects.filter(encounter=self.encounter).exists()
        )

    def test_request_rejects_other_facility_doctor(self):
        response = self._post(user=self.other_doctor)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Admission.objects.filter(encounter=self.encounter).exists()
        )

    def test_request_requires_admission_diagnosis(self):
        response = self._post(payload={"admission_diagnosis": ""})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            Admission.objects.filter(encounter=self.encounter).exists()
        )

    def test_request_rejects_diagnosis_from_another_encounter(self):
        other_encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="ADM-REQ-ENC-OTHER",
            encounter_type="OPD",
            facility=self.facility_a,
            created_by=self.doctor,
            doctor=self.doctor,
        )
        other_diagnosis = self.Diagnosis.objects.create(
            encounter=other_encounter,
            code="ADM002",
            name="Unrelated encounter diagnosis",
        )

        response = self._post(
            payload={"admission_diagnosis": other_diagnosis.pk}
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Admission.objects.filter(encounter=self.encounter).exists()
        )

    def test_request_rejects_duplicate_admission(self):
        first = self._post()
        self.assertEqual(first.status_code, 201, first.data)

        second = self._post()

        self.assertEqual(second.status_code, 400)
        self.assertEqual(
            Admission.objects.filter(encounter=self.encounter).count(),
            1,
        )

    def test_request_rejects_doctor_supplied_placement_fields(self):
        placement_fields = (
            "bed", "bed_id", "room", "room_id", "ward", "ward_id",
        )

        for field in placement_fields:
            with self.subTest(field=field):
                response = self._post(payload={field: 123})

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
                self.assertFalse(
                    Admission.objects.filter(encounter=self.encounter).exists()
                )



class BedTransferEndpointAuthorizationTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.views import confirm_bed_transfer as confirm_transfer_endpoint

        self.User = get_user_model()
        self.UserAccessGrant = UserAccessGrant
        self.factory = APIRequestFactory()
        self.confirm_transfer_endpoint = confirm_transfer_endpoint
        self.timezone = timezone

        self.facility_a = Facility.objects.create(
            name="Transfer Endpoint Facility A",
            facility_code="TE-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Transfer Endpoint Facility B",
            facility_code="TE-B",
            type="CLINIC",
        )

        self.allocator = self.User.objects.create_user(
            email="staff-test-37@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.receiver = self.User.objects.create_user(
            email="staff-test-38@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.other_facility_user = self.User.objects.create_user(
            email="staff-test-39@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_b,
        )

        self.patient = Patient.objects.create(
            first_name="Transfer",
            last_name="Endpoint Patient",
            date_of_birth=date(1980, 5, 10),
            gender="M",
        )
        self.encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="TE-ENC-001",
            encounter_type="IPD",
            facility=self.facility_a,
        )
        self.admission = Admission.objects.create(
            encounter=self.encounter,
            status="PLACED",
            is_active=True,
        )

        self.ward = Ward.objects.create(
            name="Transfer Endpoint Ward",
            ward_type="MEDICAL",
            capacity=10,
            facility=self.facility_a,
        )
        self.room = Room.objects.create(
            ward=self.ward,
            room_number="TE-ROOM-01",
            capacity=2,
        )

        self.source_bed = Bed.objects.create(
            room=self.room,
            bed_number="TE-SOURCE-01",
            status="OCCUPIED",
            is_occupied=True,
        )
        self.destination_bed = Bed.objects.create(
            room=self.room,
            bed_number="TE-DEST-01",
            status="AVAILABLE",
            is_occupied=False,
        )

        self.source_assignment = BedAssignment.objects.create(
            admission=self.admission,
            bed=self.source_bed,
            assigned_by=self.allocator,
            placed_by=self.receiver,
            placed_at=self.timezone.now(),
            is_active=True,
        )

    def _grant(self, user, module, action):
        return self.UserAccessGrant.objects.create(
            facility=user.facility,
            user=user,
            module=module,
            action=action,
            granted_by=user,
        )

    def _post_transfer(self, user, payload=None):
        request = self.factory.post(
            "/api/v1/clinical/transfer-bed/",
            payload or {
                "admission": self.admission.pk,
                "bed": self.destination_bed.pk,
                "reason": "Clinical transfer",
            },
            format="json",
        )
        force_authenticate(request, user=user)
        return transfer_bed(request)

    def _post_confirmation(self, user, assignment_id):
        request = self.factory.post(
            f"/api/v1/clinical/admissions/{self.admission.pk}/confirm-transfer/",
            {"assignment": assignment_id},
            format="json",
        )
        force_authenticate(request, user=user)
        return self.confirm_transfer_endpoint(
            request,
            admission_id=self.admission.pk,
        )

    def _reserve_destination(self):
        self._grant(self.allocator, "clinical_beds", "transfer")
        response = self._post_transfer(self.allocator)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["assignment"]

    def test_transfer_denied_without_transfer_grant(self):
        response = self._post_transfer(self.allocator)

        self.assertEqual(response.status_code, 403)
        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()

        self.assertEqual(self.source_bed.status, "OCCUPIED")
        self.assertEqual(self.destination_bed.status, "AVAILABLE")
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            1,
        )

    def test_transfer_denied_to_user_from_another_facility(self):
        self._grant(
            self.other_facility_user,
            "clinical_beds",
            "transfer",
        )

        response = self._post_transfer(self.other_facility_user)

        self.assertEqual(response.status_code, 403)
        self.destination_bed.refresh_from_db()
        self.assertEqual(self.destination_bed.status, "AVAILABLE")

    def test_transfer_grant_reserves_destination_without_releasing_source(self):
        self._grant(self.allocator, "clinical_beds", "transfer")

        response = self._post_transfer(self.allocator)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "RESERVED")

        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()

        self.assertEqual(self.source_bed.status, "OCCUPIED")
        self.assertTrue(self.source_bed.is_occupied)
        self.assertEqual(self.destination_bed.status, "RESERVED")
        self.assertFalse(self.destination_bed.is_occupied)

        pending = BedAssignment.objects.get(
            pk=response.data["assignment"]
        )
        self.assertTrue(pending.is_active)
        self.assertIsNone(pending.placed_at)

    def test_confirmation_denied_without_confirmation_grant(self):
        assignment_id = self._reserve_destination()

        response = self._post_confirmation(
            self.receiver,
            assignment_id,
        )

        self.assertEqual(response.status_code, 403)
        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()

        self.assertEqual(self.source_bed.status, "OCCUPIED")
        self.assertEqual(self.destination_bed.status, "RESERVED")

    def test_transfer_grant_alone_cannot_confirm_placement(self):
        assignment_id = self._reserve_destination()
        self._grant(self.receiver, "clinical_beds", "transfer")

        response = self._post_confirmation(
            self.receiver,
            assignment_id,
        )

        self.assertEqual(response.status_code, 403)
        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()

        self.assertEqual(self.source_bed.status, "OCCUPIED")
        self.assertEqual(self.destination_bed.status, "RESERVED")

    def test_confirmation_grant_confirms_and_releases_source_bed(self):
        assignment_id = self._reserve_destination()
        self._grant(
            self.receiver,
            "clinical_admissions",
            "confirm_placement",
        )

        response = self._post_confirmation(
            self.receiver,
            assignment_id,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "PLACED")

        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()
        self.source_assignment.refresh_from_db()

        self.assertEqual(self.source_bed.status, "AVAILABLE")
        self.assertFalse(self.source_bed.is_occupied)
        self.assertFalse(self.source_assignment.is_active)
        self.assertIsNotNone(self.source_assignment.released_at)

        self.assertEqual(self.destination_bed.status, "OCCUPIED")
        self.assertTrue(self.destination_bed.is_occupied)

        destination_assignment = BedAssignment.objects.get(
            pk=assignment_id
        )
        self.assertTrue(destination_assignment.is_active)
        self.assertIsNotNone(destination_assignment.placed_at)
        self.assertEqual(
            destination_assignment.placed_by_id,
            self.receiver.pk,
        )

    def test_confirmation_denied_to_user_from_another_facility(self):
        assignment_id = self._reserve_destination()
        self._grant(
            self.other_facility_user,
            "clinical_admissions",
            "confirm_placement",
        )

        response = self._post_confirmation(
            self.other_facility_user,
            assignment_id,
        )

        self.assertEqual(response.status_code, 403)
        self.source_bed.refresh_from_db()
        self.destination_bed.refresh_from_db()

        self.assertEqual(self.source_bed.status, "OCCUPIED")
        self.assertEqual(self.destination_bed.status, "RESERVED")

# Paste the complete AdmissionLifecycleEndpointTests class here.

class AdmissionLifecycleEndpointTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.models import Diagnosis
        from apps.clinical.api.admission_views import AdmissionViewSet

        self.User = get_user_model()
        self.UserAccessGrant = UserAccessGrant
        self.viewset = AdmissionViewSet

        self.factory = APIRequestFactory()

        self.facility_a = Facility.objects.create(
            name="Admission Lifecycle Facility A",
            facility_code="ADM-LIFE-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Admission Lifecycle Facility B",
            facility_code="ADM-LIFE-B",
            type="CLINIC",
        )

        self.reviewer = self.User.objects.create_user(
            email="staff-test-40@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.allocator = self.User.objects.create_user(
            email="staff-test-41@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.receiver = self.User.objects.create_user(
            email="staff-test-42@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.other_user = self.User.objects.create_user(
            email="staff-test-43@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_b,
        )

        self.patient = Patient.objects.create(
            first_name="Lifecycle",
            last_name="Patient",
            date_of_birth=date(1988, 6, 15),
            gender="M",
        )
        self.encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="ADM-LIFE-ENC-001",
            encounter_type="IPD",
            facility=self.facility_a,
            status="CONSULTATION",
        )
        self.diagnosis = Diagnosis.objects.create(
            encounter=self.encounter,
            code="ADM-LIFE-001",
            name="Admission lifecycle test diagnosis",
            is_primary=True,
        )
        self.admission = Admission.objects.create(
            encounter=self.encounter,
            status="REQUESTED",
            is_active=True,
            admission_type="EMERGENCY",
            clinical_indication="Requires inpatient care.",
            admission_diagnosis=self.diagnosis,
        )

        self.ward = Ward.objects.create(
            name="Admission Lifecycle Ward",
            ward_type="MEDICAL",
            capacity=10,
            facility=self.facility_a,
        )
        self.room = Room.objects.create(
            ward=self.ward,
            room_number="ADM-LIFE-ROOM-01",
            capacity=2,
        )
        self.bed = Bed.objects.create(
            room=self.room,
            bed_number="ADM-LIFE-BED-01",
            status="AVAILABLE",
            is_occupied=False,
        )

    def _grant(self, user, action):
        grant, created = self.UserAccessGrant.objects.get_or_create(
            facility=user.facility,
            user=user,
            module="clinical_admissions",
            action=action,
            defaults={"granted_by": user},
        )
        return grant

    def _post_action(self, action_name, user, payload=None):
        request = self.factory.post(
            f"/api/v1/clinical/admissions/{self.admission.pk}/{action_name}/",
            payload or {},
            format="json",
        )
        force_authenticate(request, user=user)
        view = self.viewset.as_view({"post": action_name.replace("-", "_")})
        return view(request, pk=str(self.admission.pk))

    def test_review_requires_explicit_review_grant(self):
        response = self._post_action(
            "review",
            self.reviewer,
            {"decision": "APPROVE"},
        )

        self.assertEqual(response.status_code, 403)
        self.admission.refresh_from_db()
        self.assertEqual(self.admission.status, "REQUESTED")

    def test_reviewer_can_approve_and_audit_request(self):
        from apps.core.models import AuditLog

        self._grant(self.reviewer, "review")

        response = self._post_action(
            "review",
            self.reviewer,
            {"decision": "APPROVE", "review_notes": "Approved."},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.admission.refresh_from_db()
        self.assertEqual(self.admission.status, "APPROVED")
        self.assertEqual(self.admission.reviewed_by_id, self.reviewer.pk)

        self.assertTrue(
            AuditLog.objects.filter(
                facility=self.facility_a,
                user=self.reviewer,
                action="admission_approved",
                model="Admission",
                object_id=str(self.admission.pk),
            ).exists()
        )

    def test_rejection_requires_reason(self):
        self._grant(self.reviewer, "review")

        response = self._post_action(
            "review",
            self.reviewer,
            {"decision": "REJECT"},
        )

        self.assertEqual(response.status_code, 400)
        self.admission.refresh_from_db()
        self.assertEqual(self.admission.status, "REQUESTED")

    def test_reviewer_cannot_access_other_facility_admission(self):
        self._grant(self.other_user, "review")

        response = self._post_action(
            "review",
            self.other_user,
            {"decision": "APPROVE"},
        )

        self.assertEqual(response.status_code, 404)
        self.admission.refresh_from_db()
        self.assertEqual(self.admission.status, "REQUESTED")

    def test_allocation_requires_explicit_grant(self):
        self.admission.status = "APPROVED"
        self.admission.save(update_fields=["status"])

        response = self._post_action(
            "allocate-bed",
            self.allocator,
            {"bed": self.bed.pk},
        )

        self.assertEqual(response.status_code, 403)
        self.bed.refresh_from_db()
        self.assertEqual(self.bed.status, "AVAILABLE")
        self.assertFalse(
            BedAssignment.objects.filter(admission=self.admission).exists()
        )

    def test_allocator_can_reserve_bed_without_placing_patient(self):
        self.admission.status = "APPROVED"
        self.admission.save(update_fields=["status"])
        self._grant(self.allocator, "allocate_bed")

        response = self._post_action(
            "allocate-bed",
            self.allocator,
            {"bed": self.bed.pk},
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "ALLOCATED")
        self.assertTrue(response.data["placement_confirmation_pending"])

        self.bed.refresh_from_db()
        self.admission.refresh_from_db()

        self.assertEqual(self.bed.status, "RESERVED")
        self.assertFalse(self.bed.is_occupied)
        self.assertEqual(self.admission.status, "ALLOCATED")
        self.assertEqual(
            BedAssignment.objects.filter(
                admission=self.admission,
                is_active=True,
            ).count(),
            1,
        )

    def test_placement_requires_separate_confirmation_grant(self):
        self.admission.status = "APPROVED"
        self.admission.save(update_fields=["status"])

        self._grant(self.allocator, "allocate_bed")
        allocation = self._post_action(
            "allocate-bed",
            self.allocator,
            {"bed": self.bed.pk},
        )
        self.assertEqual(allocation.status_code, 200, allocation.data)

        self._grant(self.allocator, "allocate_bed")

        response = self._post_action(
            "confirm-placement",
            self.allocator,
        )

        self.assertEqual(response.status_code, 403)
        self.bed.refresh_from_db()
        self.admission.refresh_from_db()
        self.assertEqual(self.bed.status, "RESERVED")
        self.assertEqual(self.admission.status, "ALLOCATED")

    def test_receiving_nurse_can_confirm_physical_placement(self):
        from apps.core.models import AuditLog

        self.admission.status = "APPROVED"
        self.admission.save(update_fields=["status"])

        self._grant(self.allocator, "allocate_bed")
        allocation = self._post_action(
            "allocate-bed",
            self.allocator,
            {"bed": self.bed.pk},
        )
        self.assertEqual(allocation.status_code, 200, allocation.data)

        self._grant(self.receiver, "confirm_placement")

        response = self._post_action(
            "confirm-placement",
            self.receiver,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "PLACED")

        self.bed.refresh_from_db()
        self.admission.refresh_from_db()
        self.encounter.refresh_from_db()

        self.assertEqual(self.bed.status, "OCCUPIED")
        self.assertTrue(self.bed.is_occupied)
        self.assertEqual(self.admission.status, "PLACED")
        self.assertEqual(self.encounter.status, "ADMITTED")

        assignment = BedAssignment.objects.get(
            admission=self.admission,
            is_active=True,
        )
        self.assertEqual(assignment.placed_by_id, self.receiver.pk)
        self.assertIsNotNone(assignment.placed_at)

        self.assertTrue(
            AuditLog.objects.filter(
                facility=self.facility_a,
                user=self.receiver,
                action="admission_placement_confirmed",
                object_id=str(self.admission.pk),
            ).exists()
        )

    
    def _get_bed_history(self, user):
        from apps.clinical.views import admission_bed_history

        request = self.factory.get(
            f"/api/v1/clinical/admissions/{self.admission.pk}/bed-history/"
        )
        force_authenticate(request, user=user)

        return admission_bed_history(request, admission_id=self.admission.pk)

    def test_bed_history_requires_explicit_view_grant(self):
        response = self._get_bed_history(self.reviewer)
        self.assertEqual(response.status_code, 403)

    def test_bed_history_allows_authorized_same_facility_user(self):
        from django.utils import timezone

        assignment = BedAssignment.objects.create(
            admission=self.admission,
            bed=self.bed,
            assigned_by=self.allocator,
            placed_by=self.receiver,
            placed_at=timezone.now(),
            is_active=True,
        )
        self._grant(self.reviewer, "view")

        response = self._get_bed_history(self.reviewer)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], assignment.pk)
        self.assertIsNotNone(response.data[0]["placed_at"])
        self.assertEqual(
            response.data[0]["placed_by_name"],
            self.receiver.get_full_name() or self.receiver.username,
        )

    def test_bed_history_hides_other_facility_admission(self):
        self._grant(self.other_user, "view")
        response = self._get_bed_history(self.other_user)
        self.assertEqual(response.status_code, 404)

    def test_bed_history_allows_superuser_without_grant(self):
        superuser = self.User.objects.create_user(
            email="staff-test-44@example.com",
            password="test-password",
            role="admin",
            is_superuser=True,
            is_staff=True,
        )

        response = self._get_bed_history(superuser)
        self.assertEqual(response.status_code, 200, response.data)


    def test_general_admission_create_is_disabled(self):
        request = self.factory.post(
            "/api/v1/clinical/admissions/",
            {"encounter": self.encounter.pk},
            format="json",
        )
        force_authenticate(request, user=self.reviewer)

        response = self.viewset.as_view({"post": "create"})(request)

        self.assertEqual(response.status_code, 405)
        self.assertEqual(
            Admission.objects.filter(encounter=self.encounter).count(),
            1,
        )

class MedicationDischargeFacilityScopeTests(TestCase):
    """Facility isolation for discharge medication endpoints."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.models import (
            MedicationReconciliation,
            MedicationChange,
        )

        User = get_user_model()

        self.facility_a = Facility.objects.create(
            name="Medication Scope Facility A",
            facility_code="MED-SCOPE-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Medication Scope Facility B",
            facility_code="MED-SCOPE-B",
            type="CLINIC",
        )

        self.user_a = User.objects.create_user(
            email="staff-test-45@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.user_b = User.objects.create_user(
            email="staff-test-46@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_b,
        )

        for action in ("view", "create", "update"):
            UserAccessGrant.objects.create(
                facility=self.facility_b,
                user=self.user_b,
                module="clinical_discharge",
                action=action,
                granted_by=self.user_b,
            )

        self.patient = Patient.objects.create(
            first_name="Medication",
            last_name="Scope Test",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="MED-SCOPE-PATIENT-001",
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="MED-SCOPE-ENC-A",
            encounter_type="IPD",
            facility=self.facility_a,
        )
        self.encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="MED-SCOPE-ENC-B",
            encounter_type="IPD",
            facility=self.facility_b,
        )

        self.admission_a = Admission.objects.create(
            encounter=self.encounter_a,
            status="APPROVED",
            is_active=True,
        )
        self.admission_b = Admission.objects.create(
            encounter=self.encounter_b,
            status="APPROVED",
            is_active=True,
        )

        self.reconciliation_a = MedicationReconciliation.objects.create(
            admission=self.admission_a,
            status="PENDING",
        )
        self.reconciliation_b = MedicationReconciliation.objects.create(
            admission=self.admission_b,
            status="PENDING",
        )

        self.change_a = MedicationChange.objects.create(
            reconciliation=self.reconciliation_a,
            medication_name="Facility A medicine",
            action="CONTINUE",
        )
        self.change_b = MedicationChange.objects.create(
            reconciliation=self.reconciliation_b,
            medication_name="Facility B medicine",
            action="CONTINUE",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user_b)

    def test_reconciliation_list_only_returns_current_facility(self):
        response = self.client.get(
            "/api/v1/clinical/medication-reconciliation/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {item["id"] for item in response.data}

        self.assertIn(self.reconciliation_b.id, returned_ids)
        self.assertNotIn(self.reconciliation_a.id, returned_ids)

    def test_other_facility_reconciliation_is_not_retrievable(self):
        response = self.client.get(
            f"/api/v1/clinical/medication-reconciliation/"
            f"{self.reconciliation_a.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_reconciliation_create_rejects_other_facility_admission(self):
        from apps.clinical.models import MedicationReconciliation

        count_before = MedicationReconciliation.objects.filter(
            admission=self.admission_a
        ).count()

        response = self.client.post(
            "/api/v1/clinical/medication-reconciliation/",
            {"admission": self.admission_a.id},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        count_after = MedicationReconciliation.objects.filter(
            admission=self.admission_a
        ).count()
        self.assertEqual(count_after, count_before)

    def test_medication_change_list_only_returns_current_facility(self):
        response = self.client.get(
            "/api/v1/clinical/medication-changes/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {item["id"] for item in response.data}

        self.assertIn(self.change_b.id, returned_ids)
        self.assertNotIn(self.change_a.id, returned_ids)

    def test_other_facility_medication_change_is_not_retrievable(self):
        response = self.client.get(
            f"/api/v1/clinical/medication-changes/{self.change_a.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_medication_change_create_rejects_other_facility_reconciliation(self):
        from apps.clinical.models import MedicationChange

        response = self.client.post(
            "/api/v1/clinical/medication-changes/",
            {
                "reconciliation": self.reconciliation_a.id,
                "medication_name": "Unauthorized medicine",
                "action": "CONTINUE",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            MedicationChange.objects.filter(
                reconciliation=self.reconciliation_a,
                medication_name="Unauthorized medicine",
            ).exists()
        )

    def test_other_facility_medication_change_cannot_be_updated(self):
        response = self.client.patch(
            f"/api/v1/clinical/medication-changes/{self.change_a.id}/",
            {"medication_name": "Unauthorized modification"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.change_a.refresh_from_db()
        self.assertEqual(
            self.change_a.medication_name,
            "Facility A medicine",
        )

class DischargeWorkflowFacilityScopeTests(TestCase):
    """Facility isolation and parent integrity for discharge workflows."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient
        from apps.core.models import Facility, UserAccessGrant
        from apps.clinical.models import (
            DischargePlan,
            DischargeBarrier,
            DischargeChecklist,
        )

        User = get_user_model()
        self.DischargePlan = DischargePlan
        self.DischargeBarrier = DischargeBarrier
        self.DischargeChecklist = DischargeChecklist

        self.facility_a = Facility.objects.create(
            name="Discharge Workflow Facility A",
            facility_code="DIS-WF-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Discharge Workflow Facility B",
            facility_code="DIS-WF-B",
            type="CLINIC",
        )

        self.user_a = User.objects.create_user(
            email="staff-test-47@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.user_b = User.objects.create_user(
            email="staff-test-48@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_b,
        )

        for action in ("view", "create", "update"):
            UserAccessGrant.objects.create(
                facility=self.facility_b,
                user=self.user_b,
                module="clinical_discharge",
                action=action,
                granted_by=self.user_b,
            )

        self.patient = Patient.objects.create(
            first_name="Discharge",
            last_name="Workflow Scope",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="DIS-WF-PATIENT-001",
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="DIS-WF-ENC-A",
            encounter_type="IPD",
            facility=self.facility_a,
            status="ADMITTED",
        )
        self.encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="DIS-WF-ENC-B",
            encounter_type="IPD",
            facility=self.facility_b,
            status="ADMITTED",
        )

        self.admission_a = Admission.objects.create(
            encounter=self.encounter_a,
            status="PLACED",
            is_active=True,
        )
        self.admission_b = Admission.objects.create(
            encounter=self.encounter_b,
            status="PLACED",
            is_active=True,
        )

        self.plan_a = DischargePlan.objects.create(
            admission=self.admission_a,
            expected_discharge_date=date.today(),
            destination="HOME",
            status="PLANNED",
        )
        self.plan_b = DischargePlan.objects.create(
            admission=self.admission_b,
            expected_discharge_date=date.today(),
            destination="HOME",
            status="PLANNED",
        )

        self.barrier_a = DischargeBarrier.objects.create(
            plan=self.plan_a,
            description="Facility A barrier",
        )
        self.barrier_b = DischargeBarrier.objects.create(
            plan=self.plan_b,
            description="Facility B barrier",
        )
        self.checklist_a = DischargeChecklist.objects.create(
            plan=self.plan_a,
            item="Facility A checklist item",
        )
        self.checklist_b = DischargeChecklist.objects.create(
            plan=self.plan_b,
            item="Facility B checklist item",
        )

        # A second plan in Facility B is used to test parent reassignment.
        self.encounter_b2 = Encounter.objects.create(
            patient=self.patient,
            visit_number="DIS-WF-ENC-B2",
            encounter_type="IPD",
            facility=self.facility_b,
            status="ADMITTED",
        )
        self.admission_b2 = Admission.objects.create(
            encounter=self.encounter_b2,
            status="PLACED",
            is_active=True,
        )
        self.ready_plan_b = DischargePlan.objects.create(
            admission=self.admission_b2,
            expected_discharge_date=date.today(),
            destination="HOME",
            status="READY",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user_b)

    def test_discharge_plan_list_only_returns_current_facility(self):
        response = self.client.get("/api/v1/clinical/discharge-plans/")

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(self.plan_b.id, returned_ids)
        self.assertNotIn(self.plan_a.id, returned_ids)

    def test_other_facility_discharge_plan_is_not_retrievable(self):
        response = self.client.get(
            f"/api/v1/clinical/discharge-plans/{self.plan_a.id}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_discharge_plan_create_rejects_other_facility_admission(self):
        response = self.client.post(
            "/api/v1/clinical/discharge-plans/",
            {
                "admission": self.admission_a.id,
                "expected_discharge_date": date.today().isoformat(),
                "destination": "HOME",
                "transport_required": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            self.DischargePlan.objects.filter(
                admission=self.admission_a
            ).exclude(pk=self.plan_a.pk).exists()
        )

    def test_mark_ready_rejects_other_facility_plan(self):
        response = self.client.post(
            f"/api/v1/clinical/discharge-plans/{self.plan_a.id}/mark-ready/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.plan_a.refresh_from_db()
        self.assertEqual(self.plan_a.status, "PLANNED")

    def test_barrier_list_only_returns_current_facility(self):
        response = self.client.get(
            "/api/v1/clinical/discharge-barriers/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(self.barrier_b.id, returned_ids)
        self.assertNotIn(self.barrier_a.id, returned_ids)

    def test_other_facility_barrier_is_not_retrievable(self):
        response = self.client.get(
            f"/api/v1/clinical/discharge-barriers/{self.barrier_a.id}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_barrier_create_rejects_other_facility_plan(self):
        response = self.client.post(
            "/api/v1/clinical/discharge-barriers/",
            {
                "plan": self.plan_a.id,
                "description": "Unauthorized barrier",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            self.DischargeBarrier.objects.filter(
                plan=self.plan_a,
                description="Unauthorized barrier",
            ).exists()
        )

    def test_other_facility_barrier_cannot_be_updated(self):
        response = self.client.patch(
            f"/api/v1/clinical/discharge-barriers/{self.barrier_a.id}/",
            {"description": "Unauthorized modification"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.barrier_a.refresh_from_db()
        self.assertEqual(
            self.barrier_a.description,
            "Facility A barrier",
        )

    def test_checklist_list_only_returns_current_facility(self):
        response = self.client.get(
            "/api/v1/clinical/discharge-checklists/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(self.checklist_b.id, returned_ids)
        self.assertNotIn(self.checklist_a.id, returned_ids)

    def test_other_facility_checklist_is_not_retrievable(self):
        response = self.client.get(
            f"/api/v1/clinical/discharge-checklists/{self.checklist_a.id}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_checklist_create_rejects_other_facility_plan(self):
        response = self.client.post(
            "/api/v1/clinical/discharge-checklists/",
            {
                "plan": self.plan_a.id,
                "item": "Unauthorized checklist item",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            self.DischargeChecklist.objects.filter(
                plan=self.plan_a,
                item="Unauthorized checklist item",
            ).exists()
        )

    def test_other_facility_checklist_cannot_be_updated(self):
        response = self.client.patch(
            f"/api/v1/clinical/discharge-checklists/{self.checklist_a.id}/",
            {"remarks": "Unauthorized modification"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.checklist_a.refresh_from_db()
        self.assertNotEqual(
            self.checklist_a.remarks,
            "Unauthorized modification",
        )

    def test_barrier_cannot_be_reassigned_to_another_plan(self):
        response = self.client.patch(
            f"/api/v1/clinical/discharge-barriers/{self.barrier_b.id}/",
            {"plan": self.ready_plan_b.id},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.barrier_b.refresh_from_db()
        self.assertEqual(self.barrier_b.plan_id, self.plan_b.id)

    def test_checklist_cannot_be_reassigned_to_another_plan(self):
        response = self.client.patch(
            f"/api/v1/clinical/discharge-checklists/{self.checklist_b.id}/",
            {"plan": self.ready_plan_b.id},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.checklist_b.refresh_from_db()
        self.assertEqual(self.checklist_b.plan_id, self.plan_b.id)

class NursingWorkflowFacilityScopeTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from apps.core.models import Facility, UserAccessGrant
        from apps.hr.models import Staff
        from apps.clinical.models import (
            Admission, Encounter, NursingTask, ShiftHandover,
        )
        from rest_framework.test import APIRequestFactory

        self.User = get_user_model()
        self.factory = APIRequestFactory()
        self.NursingTask = NursingTask
        self.ShiftHandover = ShiftHandover

        self.facility_a = Facility.objects.create(
            name="Nursing Test Facility A",
            facility_code="NURS-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Nursing Test Facility B",
            facility_code="NURS-B",
            type="CLINIC",
        )

        self.user_a = self.User.objects.create_user(
            email="nursing-user-a@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.user_b = self.User.objects.create_user(
            email="nursing-user-b@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_b,
        )
        self.nurse_a = self.User.objects.create_user(
            email="nursing-staff-a@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.nurse_b = self.User.objects.create_user(
            email="nursing-staff-b@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_b,
        )

        Staff.objects.create(
            user=self.nurse_a,
            facility=self.facility_a,
            staff_id="NURS-STAFF-A",
            role="NURSE",
            is_active=True,
        )
        Staff.objects.create(
            user=self.nurse_b,
            facility=self.facility_b,
            staff_id="NURS-STAFF-B",
            role="NURSE",
            is_active=True,
        )

        self.user_view_only = self.User.objects.create_user(
            email="nursing-view-only@example.com",
            password="TestPassword123!",
            role="doctor",
            facility=self.facility_a,
        )

        for action in ("view", "create", "update"):
            UserAccessGrant.objects.create(
                facility=self.facility_a,
                user=self.user_a,
                module="clinical_nursing",
                action=action,
                granted_by=self.user_a,
            )

        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.nurse_a,
            module="clinical_nursing",
            action="update",
            granted_by=self.user_a,
        )

        UserAccessGrant.objects.create(
            facility=self.facility_b,
            user=self.user_b,
            module="clinical_nursing",
            action="view",
            granted_by=self.user_b,
        )

        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.user_view_only,
            module="clinical_nursing",
            action="view",
            granted_by=self.user_a,
        )

        self.patient = Patient.objects.create(
            first_name="Nursing",
            last_name="Workflow Patient",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="NURS-WORKFLOW-PATIENT-001",
        )

        self.encounter_a = Encounter.objects.create(
            patient=self.patient,
            visit_number="NURS-ENC-A-001",
            encounter_type="IPD",
            facility=self.facility_a,
        )
        self.encounter_b = Encounter.objects.create(
            patient=self.patient,
            visit_number="NURS-ENC-B-001",
            encounter_type="IPD",
            facility=self.facility_b,
        )

        self.admission_a = Admission.objects.create(
            encounter=self.encounter_a,
            status="APPROVED",
            is_active=True,
        )
        self.admission_b = Admission.objects.create(
            encounter=self.encounter_b,
            status="APPROVED",
            is_active=True,
        )

        self.task_a = NursingTask.objects.create(
            admission=self.admission_a,
            title="Monitor patient observations",
            priority="HIGH",
        )
        self.task_b = NursingTask.objects.create(
            admission=self.admission_b,
            title="Review patient comfort",
            priority="NORMAL",
        )

        self.handover_a = ShiftHandover.objects.create(
            admission=self.admission_a,
            shift="DAY",
            outgoing_nurse=self.nurse_a,
            incoming_nurse=self.nurse_a,
            summary="Facility A handover.",
        )
        self.handover_b = ShiftHandover.objects.create(
            admission=self.admission_b,
            shift="NIGHT",
            outgoing_nurse=self.nurse_b,
            incoming_nurse=self.nurse_b,
            summary="Facility B handover.",
        )

    def test_nursing_eligibility_requires_active_hr_nurse(self):
        from apps.clinical.services.nursing import is_eligible_nurse

        self.assertTrue(
            is_eligible_nurse(self.nurse_a, self.facility_a.id)
        )
        self.assertFalse(
            is_eligible_nurse(self.user_a, self.facility_a.id)
        )
        self.assertFalse(
            is_eligible_nurse(self.nurse_a, self.facility_b.id)
        )

    def test_nursing_eligibility_rejects_inactive_staff(self):
        from apps.hr.models import Staff
        from apps.clinical.services.nursing import is_eligible_nurse

        Staff.objects.filter(user=self.nurse_a).update(is_active=False)

        self.assertFalse(
            is_eligible_nurse(self.nurse_a, self.facility_a.id)
        )

    def test_nursing_eligibility_rejects_non_nursing_staff_role(self):
        from apps.hr.models import Staff
        from apps.clinical.services.nursing import is_eligible_nurse

        Staff.objects.filter(user=self.nurse_a).update(role="DOCTOR")

        self.assertFalse(
            is_eligible_nurse(self.nurse_a, self.facility_a.id)
        )

    def test_nursing_eligibility_rejects_inactive_user(self):
        from apps.clinical.services.nursing import is_eligible_nurse

        self.nurse_a.is_active = False
        self.nurse_a.save(update_fields=["is_active"])

        self.assertFalse(
            is_eligible_nurse(self.nurse_a, self.facility_a.id)
        )

    def test_nursing_eligibility_rejects_mismatched_user_staff_facility(self):
        from apps.hr.models import Staff
        from apps.clinical.services.nursing import is_eligible_nurse

        Staff.objects.create(
            user=self.user_b,
            facility=self.facility_a,
            staff_id="NURS-MISMATCH",
            role="NURSE",
            is_active=True,
        )

        self.assertFalse(
            is_eligible_nurse(self.user_b, self.facility_a.id)
        )

    def test_nursing_eligibility_rejects_missing_facility(self):
        from apps.clinical.services.nursing import is_eligible_nurse

        self.assertFalse(is_eligible_nurse(self.nurse_a, None))

    def test_require_eligible_nurse_raises_for_unregistered_user(self):
        from apps.clinical.services.nursing import require_eligible_nurse

        with self.assertRaises(ValueError):
            require_eligible_nurse(self.user_a, self.facility_a.id)

    def _request(self, method, path, user, data=None):
        from rest_framework.test import force_authenticate

        request = getattr(self.factory, method)(
            path,
            data=data or {},
            format="json",
        )
        force_authenticate(request, user=user)
        request.user = user
        return request

    def test_nursing_task_list_is_facility_scoped(self):
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request("get", "/nursing-tasks/", self.user_a)
        response = NursingTaskViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.task_a.id},
        )

    def test_pending_tasks_are_facility_scoped(self):
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request(
            "get", "/nursing-tasks/pending/", self.user_a
        )
        response = NursingTaskViewSet.as_view({"get": "pending"})(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.task_a.id},
        )

    def test_nursing_task_list_requires_view_grant(self):
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request(
            "get", "/nursing-tasks/", self.nurse_a
        )
        response = NursingTaskViewSet.as_view({"get": "list"})(request)

        self.assertEqual(response.status_code, 403)

    def test_task_start_and_complete_follow_valid_transitions(self):
        from unittest.mock import patch
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        start_request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/start/",
            self.nurse_a,
        )

        with patch("apps.clinical.api.nursing_views.emit_event"):
            start_response = NursingTaskViewSet.as_view(
                {"post": "start"}
            )(start_request, pk=self.task_a.id)

        self.assertEqual(start_response.status_code, 200)
        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "IN_PROGRESS")
        self.assertEqual(self.task_a.assigned_to_id, self.nurse_a.id)

        complete_request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/complete/",
            self.nurse_a,
        )

        with patch("apps.clinical.api.nursing_views.emit_event"):
            complete_response = NursingTaskViewSet.as_view(
                {"post": "complete"}
            )(complete_request, pk=self.task_a.id)

        self.assertEqual(complete_response.status_code, 200)
        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "DONE")
        self.assertEqual(self.task_a.completed_by_id, self.nurse_a.id)
        self.assertIsNotNone(self.task_a.completed_at)

    def test_task_cannot_be_started_twice(self):
        from unittest.mock import patch
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        self.task_a.status = "IN_PROGRESS"
        self.task_a.assigned_to = self.nurse_a
        self.task_a.save()

        request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/start/",
            self.nurse_a,
        )

        with patch("apps.clinical.api.nursing_views.emit_event"):
            response = NursingTaskViewSet.as_view(
                {"post": "start"}
            )(request, pk=self.task_a.id)

        self.assertEqual(response.status_code, 400)
        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "IN_PROGRESS")

    def test_task_actions_require_update_grant(self):
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/start/",
            self.user_view_only,
        )
        response = NursingTaskViewSet.as_view(
            {"post": "start"}
        )(request, pk=self.task_a.id)

        self.assertEqual(response.status_code, 403)
        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "PENDING")

    def test_other_facility_task_is_not_retrievable(self):
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request(
            "get",
            f"/nursing-tasks/{self.task_b.id}/",
            self.user_a,
        )
        response = NursingTaskViewSet.as_view(
            {"get": "retrieve"}
        )(request, pk=self.task_b.id)

        self.assertEqual(response.status_code, 404)

    def test_handovers_are_facility_scoped(self):
        from apps.clinical.api.handover_views import ShiftHandoverViewSet

        request = self._request("get", "/handovers/", self.user_a)
        response = ShiftHandoverViewSet.as_view(
            {"get": "list"}
        )(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.handover_a.id},
        )

    def test_handover_pending_tasks_are_facility_scoped(self):
        from apps.clinical.api.handover_views import ShiftHandoverViewSet

        request = self._request(
            "get",
            f"/handovers/{self.handover_a.id}/pending_tasks/",
            self.user_a,
        )
        response = ShiftHandoverViewSet.as_view(
            {"get": "pending_tasks"}
        )(request, pk=self.handover_a.id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data},
            {self.task_a.id},
        )

    def test_other_facility_handover_is_not_retrievable(self):
        from apps.clinical.api.handover_views import ShiftHandoverViewSet

        request = self._request(
            "get",
            f"/handovers/{self.handover_b.id}/",
            self.user_a,
        )
        response = ShiftHandoverViewSet.as_view(
            {"get": "retrieve"}
        )(request, pk=self.handover_b.id)

        self.assertEqual(response.status_code, 404)

    def test_nursing_task_serializer_rejects_other_facility_admission(self):
        from apps.clinical.serializers import NursingTaskSerializer

        request = self._request(
            "post", "/nursing-tasks/", self.user_a
        )
        serializer = NursingTaskSerializer(
            data={
                "admission": self.admission_b.id,
                "title": "Cross-facility task",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("admission", serializer.errors)

    def test_nursing_task_serializer_rejects_other_facility_assignee(self):
        from apps.clinical.serializers import NursingTaskSerializer

        request = self._request(
            "post", "/nursing-tasks/", self.user_a
        )
        serializer = NursingTaskSerializer(
            data={
                "admission": self.admission_a.id,
                "title": "Invalid nurse assignment",
                "assigned_to": self.nurse_b.id,
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("assigned_to", serializer.errors)

    def test_handover_serializer_rejects_other_facility_admission(self):
        from apps.clinical.serializers import ShiftHandoverSerializer

        request = self._request(
            "post", "/handovers/", self.user_a
        )
        serializer = ShiftHandoverSerializer(
            data={
                "admission": self.admission_b.id,
                "shift": "DAY",
                "incoming_nurse": self.nurse_a.id,
                "summary": "Invalid cross-facility handover.",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("admission", serializer.errors)

    def test_handover_serializer_rejects_other_facility_incoming_nurse(self):
        from apps.clinical.serializers import ShiftHandoverSerializer

        request = self._request(
            "post", "/handovers/", self.user_a
        )
        serializer = ShiftHandoverSerializer(
            data={
                "admission": self.admission_a.id,
                "shift": "DAY",
                "incoming_nurse": self.nurse_b.id,
                "summary": "Invalid incoming nurse.",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("incoming_nurse", serializer.errors)

    def test_task_serializer_rejects_same_facility_unregistered_nurse(self):
        from apps.clinical.serializers import NursingTaskSerializer

        request = self._request(
            "post", "/nursing-tasks/", self.user_a
        )
        serializer = NursingTaskSerializer(
            data={
                "admission": self.admission_a.id,
                "title": "Invalid unregistered nurse assignment",
                "assigned_to": self.user_a.id,
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("assigned_to", serializer.errors)

    def test_handover_serializer_rejects_same_facility_unregistered_nurse(self):
        from apps.clinical.serializers import ShiftHandoverSerializer

        request = self._request(
            "post", "/handovers/", self.user_a
        )
        serializer = ShiftHandoverSerializer(
            data={
                "admission": self.admission_a.id,
                "shift": "DAY",
                "incoming_nurse": self.user_a.id,
                "summary": "Invalid unregistered incoming nurse.",
            },
            context={"request": request},
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("incoming_nurse", serializer.errors)

    def test_unregistered_user_cannot_start_nursing_task(self):
        from unittest.mock import patch
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/start/",
            self.user_a,
        )

        with patch("apps.clinical.api.nursing_views.emit_event"):
            response = NursingTaskViewSet.as_view(
                {"post": "start"}
            )(request, pk=self.task_a.id)

        self.assertEqual(response.status_code, 400)

        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "PENDING")
        self.assertIsNone(self.task_a.assigned_to_id)

    def test_unregistered_user_cannot_complete_nursing_task(self):
        from unittest.mock import patch
        from apps.clinical.api.nursing_views import NursingTaskViewSet

        self.task_a.status = "IN_PROGRESS"
        self.task_a.assigned_to = self.nurse_a
        self.task_a.save(update_fields=["status", "assigned_to"])

        request = self._request(
            "post",
            f"/nursing-tasks/{self.task_a.id}/complete/",
            self.user_a,
        )

        with patch("apps.clinical.api.nursing_views.emit_event"):
            response = NursingTaskViewSet.as_view(
                {"post": "complete"}
            )(request, pk=self.task_a.id)

        self.assertEqual(response.status_code, 400)

        self.task_a.refresh_from_db()
        self.assertEqual(self.task_a.status, "IN_PROGRESS")
        self.assertIsNone(self.task_a.completed_by_id)
        self.assertIsNone(self.task_a.completed_at)

    def test_unregistered_user_cannot_create_shift_handover(self):
        from apps.clinical.api.handover_views import ShiftHandoverViewSet
        from apps.clinical.models import ShiftHandover

        before_count = ShiftHandover.objects.count()

        request = self._request(
            "post", "/handovers/", self.user_a
        )
        request.data = {
            "admission": self.admission_a.id,
            "shift": "DAY",
            "incoming_nurse": self.nurse_a.id,
            "summary": "Test handover from an unregistered outgoing user.",
        }

        response = ShiftHandoverViewSet.as_view(
            {"post": "create"}
        )(request)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(ShiftHandover.objects.count(), before_count)
