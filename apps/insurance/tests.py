from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient
from apps.core.models import User
from django.utils import timezone

from apps.core.models import Facility
from apps.patients.models import Patient
from apps.finance.models import Bill, BillItem
from apps.insurance.models import Claim, ClaimItem, InsurancePolicy, InsuranceProvider, InsurancePlan
from apps.insurance.analytics import get_insurance_analytics
from apps.insurance.services import (
    expected_payout,
    generate_claim_from_bill,
    get_avg_settlement_time,
    get_overdue_claims,
    insurer_performance,
)


class InsuranceAnalyticsFacilityScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Insurance Test Facility A",
            facility_code="INS-TEST-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Insurance Test Facility B",
            facility_code="INS-TEST-B",
            type="hospital",
        )

        cls.patient_a = Patient.objects.create(
            first_name="Test",
            last_name="Patient A",
            date_of_birth=date(1990, 1, 1),
            gender="F",
            national_id="INS-TEST-PATIENT-A",
        )
        cls.patient_b = Patient.objects.create(
            first_name="Test",
            last_name="Patient B",
            date_of_birth=date(1991, 1, 1),
            gender="M",
            national_id="INS-TEST-PATIENT-B",
        )

        cls.provider_a = InsuranceProvider.objects.create(
            name="Test Insurer A",
            code="INS-TEST-PROVIDER-A",
            facility=cls.facility_a,
        )
        cls.provider_b = InsuranceProvider.objects.create(
            name="Test Insurer B",
            code="INS-TEST-PROVIDER-B",
            facility=cls.facility_b,
        )

        cls.policy_a = InsurancePolicy.objects.create(
            patient=cls.patient_a,
            provider=cls.provider_a,
            policy_number="INS-TEST-POLICY-A",
            coverage_percent=Decimal("80.00"),
            deductible=Decimal("0.00"),
            start_date=date(2026, 1, 1),
            end_date=date(2027, 12, 31),
            facility=cls.facility_a,
        )
        cls.policy_b = InsurancePolicy.objects.create(
            patient=cls.patient_b,
            provider=cls.provider_b,
            policy_number="INS-TEST-POLICY-B",
            coverage_percent=Decimal("80.00"),
            deductible=Decimal("0.00"),
            start_date=date(2026, 1, 1),
            end_date=date(2027, 12, 31),
            facility=cls.facility_b,
        )

        cls.bill_a = Bill.objects.create(
            facility=cls.facility_a,
            patient=cls.patient_a,
            bill_no="INS-TEST-BILL-A",
        )
        cls.bill_b = Bill.objects.create(
            facility=cls.facility_b,
            patient=cls.patient_b,
            bill_no="INS-TEST-BILL-B",
        )

        cls.claim_a = Claim.objects.create(
            facility=cls.facility_a,
            bill=cls.bill_a,
            policy=cls.policy_a,
            claim_no="INS-TEST-CLAIM-A",
            total_claimed=Decimal("100.00"),
            total_approved=Decimal("80.00"),
            status="approved",
        )
        cls.claim_b = Claim.objects.create(
            facility=cls.facility_b,
            bill=cls.bill_b,
            policy=cls.policy_b,
            claim_no="INS-TEST-CLAIM-B",
            total_claimed=Decimal("900.00"),
            total_approved=Decimal("700.00"),
            status="approved",
        )

    def test_summary_analytics_are_facility_scoped(self):
        data = get_insurance_analytics(facility_id=self.facility_a.pk)

        self.assertEqual(data["total_claims"], 1)
        self.assertEqual(data["total_claimed"], Decimal("100.00"))
        self.assertEqual(data["total_approved"], Decimal("80.00"))
        self.assertEqual(data["approved_claims"], 1)

    def test_expected_payout_is_facility_scoped(self):
        payout = expected_payout(facility_id=self.facility_a.pk)

        self.assertEqual(payout, Decimal("80.00"))

    def test_insurer_performance_uses_real_provider_relationship_and_scope(self):
        now = timezone.now()

        Claim.objects.filter(pk=self.claim_a.pk).update(
            status="paid",
            paid_at=now,
            submitted_at=now - timedelta(days=2),
        )
        Claim.objects.filter(pk=self.claim_b.pk).update(
            status="paid",
            paid_at=now,
            submitted_at=now - timedelta(days=5),
        )

        rows = list(insurer_performance(facility_id=self.facility_a.pk))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["policy__provider__name"], "Test Insurer A")
        self.assertEqual(rows[0]["avg_time"], timedelta(days=2))

    def test_average_settlement_time_is_facility_scoped(self):
        now = timezone.now()

        Claim.objects.filter(pk=self.claim_a.pk).update(
            status="paid",
            paid_at=now,
            submitted_at=now - timedelta(days=2),
        )
        Claim.objects.filter(pk=self.claim_b.pk).update(
            status="paid",
            paid_at=now,
            submitted_at=now - timedelta(days=5),
        )

        average = get_avg_settlement_time(facility_id=self.facility_a.pk)

        self.assertEqual(average, timedelta(days=2))

    def test_overdue_claims_are_facility_scoped(self):
        old_date = timezone.now() - timedelta(days=45)

        Claim.objects.filter(pk=self.claim_a.pk).update(
            status="under_review",
            submitted_at=old_date,
        )
        Claim.objects.filter(pk=self.claim_b.pk).update(
            status="under_review",
            submitted_at=old_date,
        )

        overdue = get_overdue_claims(
            days=30,
            facility_id=self.facility_a.pk,
        )

        self.assertEqual(list(overdue.values_list("pk", flat=True)), [
            self.claim_a.pk
        ])

    def _dashboard_client(self, role, facility):
        user = User.objects.create_user(
            email=f"insurance-api-{role}-{facility.pk if facility else 'none'}@example.test",
            password="Test-only-password-123!",
            role=role,
            facility=facility,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def test_allowed_roles_can_access_both_dashboards(self):
        for role in ("admin", "finance", "claims"):
            with self.subTest(role=role):
                client = self._dashboard_client(role, self.facility_a)

                summary = client.get("/api/v1/insurance/dashboard/")
                self.assertEqual(summary.status_code, 200)
                self.assertEqual(summary.data["total_claims"], 1)
                self.assertEqual(summary.data["total_claimed"], 100.0)

                advanced = client.get("/api/v1/insurance/analytics/")
                self.assertEqual(advanced.status_code, 200)
                self.assertIn("overdue_claims", advanced.data)
                self.assertIn("expected_payout", advanced.data)
                self.assertIn("insurer_performance", advanced.data)
                self.assertIn("avg_settlement_time", advanced.data)

    def test_unrelated_role_is_denied_from_both_dashboards(self):
        client = self._dashboard_client("doctor", self.facility_a)

        for url in (
            "/api/v1/insurance/dashboard/",
            "/api/v1/insurance/analytics/",
        ):
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_user_without_facility_gets_no_global_claim_totals(self):
        client = self._dashboard_client("finance", None)

        response = client.get("/api/v1/insurance/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_claims"], 0)
        self.assertEqual(response.data["total_claimed"], 0)
        self.assertEqual(response.data["total_approved"], 0)

        advanced = client.get("/api/v1/insurance/analytics/")
        self.assertEqual(advanced.status_code, 200)
        self.assertEqual(advanced.data["overdue_claims"], 0)
        self.assertEqual(advanced.data["expected_payout"], 0)

    def test_dashboard_never_includes_another_facility_claims(self):
        client = self._dashboard_client("claims", self.facility_a)

        response = client.get("/api/v1/insurance/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total_claims"], 1)
        self.assertEqual(response.data["total_claimed"], 100.0)
        self.assertNotEqual(response.data["total_claimed"], 1000.0)


class InsuranceClaimSafetyTests(InsuranceAnalyticsFacilityScopeTests):
    def _new_bill(self, *, facility, patient, bill_no):
        bill = Bill.objects.create(
            facility=facility,
            patient=patient,
            bill_no=bill_no,
        )
        BillItem.objects.create(
            bill=bill,
            description="Lab: CBC",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=1,
            unit_price=Decimal("100.00"),
        )
        return bill

    def test_claim_generation_copies_amount_items_and_facility(self):
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-SUCCESS",
        )

        claim = generate_claim_from_bill(bill, self.policy_a)

        self.assertEqual(claim.facility_id, self.facility_a.pk)
        self.assertEqual(claim.patient_id if hasattr(claim, "patient_id") else
                         claim.policy.patient_id, self.patient_a.pk)
        self.assertEqual(claim.total_claimed, Decimal("100.00"))
        self.assertEqual(claim.items.count(), 1)
        self.assertEqual(
            claim.items.get().original_amount,
            Decimal("100.00"),
        )

    def test_claim_generation_rejects_policy_for_another_patient(self):
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_b,
            bill_no="INS-SAFE-PATIENT-MISMATCH",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_cross_facility_policy(self):
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-FACILITY-MISMATCH",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_b)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_bill_without_facility(self):
        bill = self._new_bill(
            facility=None,
            patient=self.patient_a,
            bill_no="INS-SAFE-NO-FACILITY",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_provider_from_another_facility(self):
        policy = InsurancePolicy.objects.create(
            patient=self.patient_a,
            provider=self.provider_b,
            policy_number="INS-SAFE-PROVIDER-MISMATCH",
            coverage_percent=Decimal("80.00"),
            deductible=Decimal("0.00"),
            start_date=date(2026, 1, 1),
            end_date=date(2027, 12, 31),
            facility=self.facility_a,
        )
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-PROVIDER-BILL",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, policy)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_suspended_policy(self):
        self.policy_a.status = "suspended"
        self.policy_a.save(update_fields=["status"])
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-INACTIVE-POLICY",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_expired_status(self):
        self.policy_a.status = "expired"
        self.policy_a.save(update_fields=["status"])
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-EXPIRED-STATUS",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_service_before_policy_start(self):
        self.policy_a.start_date = date(2099, 1, 1)
        self.policy_a.save(update_fields=["start_date"])
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-BEFORE-COVERAGE",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rejects_service_after_policy_end(self):
        self.policy_a.end_date = date(2000, 1, 1)
        self.policy_a.save(update_fields=["end_date"])
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-AFTER-COVERAGE",
        )

        with self.assertRaises(ValidationError):
            generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())

    def test_claim_generation_rolls_back_if_claim_item_creation_fails(self):
        bill = self._new_bill(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="INS-SAFE-ROLLBACK",
        )

        with patch(
            "apps.insurance.services.ClaimItem.objects.create",
            side_effect=RuntimeError("Simulated claim-item failure"),
        ):
            with self.assertRaises(RuntimeError):
                generate_claim_from_bill(bill, self.policy_a)

        self.assertFalse(Claim.objects.filter(bill=bill).exists())
        self.assertFalse(ClaimItem.objects.filter(claim__bill=bill).exists())


class InsurancePlanScopeModelTests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Plan Scope Model Facility",
            facility_code="PLAN-SCOPE-MODEL",
            type="hospital",
        )
        self.global_provider = InsuranceProvider.objects.create(
            name="Global Scope Provider",
            code="PLAN-SCOPE-GLOBAL",
            facility=None,
        )
        self.local_provider = InsuranceProvider.objects.create(
            name="Local Scope Provider",
            code="PLAN-SCOPE-LOCAL",
            facility=self.facility,
        )

    def test_global_provider_accepts_global_plan(self):
        plan = InsurancePlan.objects.create(
            provider=self.global_provider,
            name="Global Plan",
            code="GLOBAL-PLAN",
            facility=None,
        )
        self.assertIsNone(plan.facility_id)

    def test_facility_provider_accepts_same_facility_plan(self):
        plan = InsurancePlan.objects.create(
            provider=self.local_provider,
            name="Local Plan",
            code="LOCAL-PLAN",
            facility=self.facility,
        )
        self.assertEqual(plan.facility_id, self.facility.id)

    def test_global_provider_rejects_facility_plan(self):
        with self.assertRaises(ValidationError):
            InsurancePlan.objects.create(
                provider=self.global_provider,
                name="Invalid Local Plan",
                code="INVALID-LOCAL",
                facility=self.facility,
            )

    def test_facility_provider_rejects_global_plan(self):
        with self.assertRaises(ValidationError):
            InsurancePlan.objects.create(
                provider=self.local_provider,
                name="Invalid Global Plan",
                code="INVALID-GLOBAL",
                facility=None,
            )


class InsuranceProviderPlanAPITests(TestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Provider API Facility A",
            facility_code="PROV-API-A",
            type="hospital",
        )
        self.facility_b = Facility.objects.create(
            name="Provider API Facility B",
            facility_code="PROV-API-B",
            type="hospital",
        )

        self.provider_a = InsuranceProvider.objects.create(
            name="Provider A",
            code="PROV-API-A",
            facility=self.facility_a,
        )
        self.provider_b = InsuranceProvider.objects.create(
            name="Provider B",
            code="PROV-API-B",
            facility=self.facility_b,
        )
        self.plan_a = InsurancePlan.objects.create(
            provider=self.provider_a,
            name="Standard Cover",
            code="STANDARD",
            facility=self.facility_a,
        )
        self.plan_b = InsurancePlan.objects.create(
            provider=self.provider_b,
            name="Comprehensive Cover",
            code="COMPREHENSIVE",
            facility=self.facility_b,
        )

    def client_for(self, role, facility):
        user = User.objects.create_user(
            email=f"provider-plan-{role}-{facility.pk if facility else 'none'}@example.test",
            password="Test-only-password-123!",
            role=role,
            facility=facility,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def test_facility_users_only_list_their_providers_and_plans(self):
        client = self.client_for("doctor", self.facility_a)

        providers = client.get("/api/v1/insurance/providers/")
        plans = client.get("/api/v1/insurance/plans/")

        self.assertEqual(providers.status_code, 200)
        self.assertEqual(plans.status_code, 200)
        provider_rows = (
            providers.data["results"]
            if isinstance(providers.data, dict)
            else providers.data
        )
        plan_rows = (
            plans.data["results"]
            if isinstance(plans.data, dict)
            else plans.data
        )

        self.assertEqual(
            [row["id"] for row in provider_rows],
            [self.provider_a.pk],
        )
        self.assertEqual(
            [row["id"] for row in plan_rows],
            [self.plan_a.pk],
        )

    def test_facility_users_can_list_active_shared_providers_and_plans(self):
        shared_provider = InsuranceProvider.objects.create(
            name="Shared Insurance Provider",
            code="SHARED-PROVIDER",
            facility=None,
        )
        shared_plan = InsurancePlan.objects.create(
            provider=shared_provider,
            name="Shared Comprehensive Scheme",
            code="SHARED-PLAN",
            facility=None,
        )

        client = self.client_for("doctor", self.facility_a)

        providers = client.get("/api/v1/insurance/providers/")
        plans = client.get("/api/v1/insurance/plans/")

        self.assertEqual(providers.status_code, 200)
        self.assertEqual(plans.status_code, 200)

        provider_rows = (
            providers.data["results"]
            if isinstance(providers.data, dict)
            else providers.data
        )
        plan_rows = (
            plans.data["results"]
            if isinstance(plans.data, dict)
            else plans.data
        )

        provider_ids = {row["id"] for row in provider_rows}
        plan_ids = {row["id"] for row in plan_rows}

        self.assertEqual(provider_ids, {self.provider_a.pk, shared_provider.pk})
        self.assertEqual(plan_ids, {self.plan_a.pk, shared_plan.pk})

    def test_facility_admin_cannot_modify_shared_records(self):
        shared_provider = InsuranceProvider.objects.create(
            name="Protected Shared Provider",
            code="PROTECTED-SHARED",
            facility=None,
        )
        shared_plan = InsurancePlan.objects.create(
            provider=shared_provider,
            name="Protected Shared Plan",
            code="PROTECTED-PLAN",
            facility=None,
        )

        client = self.client_for("admin", self.facility_a)

        provider_update = client.patch(
            f"/api/v1/insurance/providers/{shared_provider.pk}/",
            {"name": "Modified Provider"},
            format="json",
        )
        plan_update = client.patch(
            f"/api/v1/insurance/plans/{shared_plan.pk}/",
            {"name": "Modified Plan"},
            format="json",
        )
        provider_delete = client.delete(
            f"/api/v1/insurance/providers/{shared_provider.pk}/"
        )
        plan_delete = client.delete(
            f"/api/v1/insurance/plans/{shared_plan.pk}/"
        )

        self.assertEqual(provider_update.status_code, 404)
        self.assertEqual(plan_update.status_code, 404)
        self.assertEqual(provider_delete.status_code, 404)
        self.assertEqual(plan_delete.status_code, 404)

        shared_provider.refresh_from_db()
        shared_plan.refresh_from_db()
        self.assertEqual(shared_provider.name, "Protected Shared Provider")
        self.assertEqual(shared_plan.name, "Protected Shared Plan")
        self.assertTrue(shared_provider.is_active)
        self.assertTrue(shared_plan.is_active)

    def test_superuser_without_facility_can_manage_shared_records(self):
        user = User.objects.create_superuser(
            email="staff-test-80@example.com",
            password="Test-only-password-123!",
        )
        client = APIClient()
        client.force_authenticate(user=user)

        provider_response = client.post(
            "/api/v1/insurance/providers/",
            {
                "name": "Central Shared Provider",
                "code": "CENTRAL-SHARED",
            },
            format="json",
        )

        self.assertEqual(provider_response.status_code, 201)

        provider = InsuranceProvider.objects.get(code="CENTRAL-SHARED")
        self.assertIsNone(provider.facility_id)

        plan_response = client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": provider.pk,
                "name": "Central Shared Plan",
                "code": "CENTRAL-PLAN",
            },
            format="json",
        )

        self.assertEqual(plan_response.status_code, 201)

        plan = InsurancePlan.objects.get(code="CENTRAL-PLAN")
        self.assertIsNone(plan.facility_id)
        self.assertEqual(plan.provider_id, provider.pk)

    def test_plan_provider_scope_must_match(self):
        shared_provider = InsuranceProvider.objects.create(
            name="Shared Scope Provider",
            code="SHARED-SCOPE",
            facility=None,
        )

        client = self.client_for("finance", self.facility_a)

        local_plan_with_shared_provider = client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": shared_provider.pk,
                "name": "Invalid Local Plan",
                "code": "INVALID-LOCAL-PLAN",
            },
            format="json",
        )

        self.assertEqual(local_plan_with_shared_provider.status_code, 400)
        self.assertFalse(
            InsurancePlan.objects.filter(code="INVALID-LOCAL-PLAN").exists()
        )

        central_user = User.objects.create_superuser(
            email="staff-test-81@example.com",
            password="Test-only-password-123!",
        )
        central_client = APIClient()
        central_client.force_authenticate(user=central_user)

        shared_plan_with_local_provider = central_client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": self.provider_a.pk,
                "name": "Invalid Shared Plan",
                "code": "INVALID-SHARED-PLAN",
            },
            format="json",
        )

        self.assertEqual(shared_plan_with_local_provider.status_code, 400)
        self.assertFalse(
            InsurancePlan.objects.filter(code="INVALID-SHARED-PLAN").exists()
        )
    def test_doctor_can_read_but_cannot_configure(self):
        client = self.client_for("doctor", self.facility_a)

        provider_response = client.post(
            "/api/v1/insurance/providers/",
            {"name": "Blocked Provider", "code": "BLOCKED"},
            format="json",
        )
        plan_response = client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": self.provider_a.pk,
                "name": "Blocked Plan",
                "code": "BLOCKED-PLAN",
            },
            format="json",
        )

        self.assertEqual(provider_response.status_code, 403)
        self.assertEqual(plan_response.status_code, 403)

    def test_finance_can_create_provider_and_plan_in_own_facility(self):
        client = self.client_for("finance", self.facility_a)

        provider_response = client.post(
            "/api/v1/insurance/providers/",
            {"name": "New Provider", "code": "NEW-PROVIDER"},
            format="json",
        )
        self.assertEqual(provider_response.status_code, 201)

        provider = InsuranceProvider.objects.get(code="NEW-PROVIDER")
        self.assertEqual(provider.facility_id, self.facility_a.pk)

        plan_response = client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": provider.pk,
                "name": "New Scheme",
                "code": "NEW-SCHEME",
            },
            format="json",
        )
        self.assertEqual(plan_response.status_code, 201)

        plan = InsurancePlan.objects.get(code="NEW-SCHEME")
        self.assertEqual(plan.facility_id, self.facility_a.pk)
        self.assertEqual(plan.provider_id, provider.pk)

    def test_plan_cannot_reference_another_facility_provider(self):
        client = self.client_for("finance", self.facility_a)

        response = client.post(
            "/api/v1/insurance/plans/",
            {
                "provider": self.provider_b.pk,
                "name": "Cross Facility Plan",
                "code": "CROSS-FACILITY",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            InsurancePlan.objects.filter(code="CROSS-FACILITY").exists()
        )

    def test_provider_and_plan_delete_are_soft_deactivation(self):
        client = self.client_for("admin", self.facility_a)

        provider_response = client.delete(
            f"/api/v1/insurance/providers/{self.provider_a.pk}/"
        )
        plan_response = client.delete(
            f"/api/v1/insurance/plans/{self.plan_a.pk}/"
        )

        self.assertEqual(provider_response.status_code, 204)
        self.assertEqual(plan_response.status_code, 204)

        self.provider_a.refresh_from_db()
        self.plan_a.refresh_from_db()
        self.assertFalse(self.provider_a.is_active)
        self.assertFalse(self.plan_a.is_active)

    def test_user_without_facility_cannot_list_configuration(self):
        client = self.client_for("admin", None)

        self.assertEqual(
            client.get("/api/v1/insurance/providers/").status_code,
            403,
        )
        self.assertEqual(
            client.get("/api/v1/insurance/plans/").status_code,
            403,
        )

