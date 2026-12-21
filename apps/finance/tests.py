from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.contrib.contenttypes.models import ContentType

from apps.pharmacy.models import Drug
from apps.laboratory.models import LabTest
from apps.radiology.models import RadiologyStudyType
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Facility, User
from apps.patients.models import Patient
from apps.clinical.models import (
    Encounter,
    HealthcareServiceCategory,
    HealthcareService,
    FacilityHealthcareService,
)
from apps.finance.models import (
    Bill,
    BillItem,
    Payment,
    BillableService,
    ServiceTariff,
    TariffChangeAudit,
)
from apps.insurance.models import InsuranceProvider, InsurancePlan
from apps.finance.dashboard import get_dashboard_data
from django.utils import timezone
from apps.finance.services import (
    create_bill,
    finalize_bill_and_claim,
    get_total_revenue,
    revenue_by_department,
    top_services,
)


class FinanceServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(
            name="Finance Test Facility",
            facility_code="FIN-TEST-01",
            type="hospital",
        )
        cls.doctor = User.objects.create_user(
            email="staff-test-65@example.com",
            password="test-only-password",
            role="doctor",
            facility=cls.facility,
        )
        cls.patient = Patient.objects.create(
            first_name="Test",
            last_name="Patient",
            date_of_birth=date(1990, 1, 1),
            gender="F",
            national_id="FIN-TEST-ID-001",
            created_by=cls.doctor,
        )
        cls.encounter = Encounter.objects.create(
            patient=cls.patient,
            visit_number="FIN-TEST-VISIT-001",
            doctor=cls.doctor,
        )

    def test_create_bill_persists_items_and_calculates_total(self):
        bill = create_bill(
            self.patient.pk,
            self.encounter.pk,
            [
                {"description": "Lab: CBC", "qty": 2, "price": "125.50"},
                {"description": "Drug: Example", "qty": 1, "price": "40.00"},
            ],
        )

        self.assertEqual(bill.facility_id, self.facility.pk)
        self.assertEqual(bill.items.count(), 2)
        self.assertEqual(bill.total_amount, Decimal("291.00"))
        self.assertEqual(
            bill.items.get(description="Lab: CBC").department, "lab"
        )
        self.assertEqual(
            bill.items.get(description="Drug: Example").department, "pharmacy"
        )

    def test_invalid_item_does_not_leave_a_partial_bill(self):
        before = Bill.objects.count()

        with self.assertRaises(ValidationError):
            create_bill(
                self.patient.pk,
                self.encounter.pk,
                [{"description": "Lab: CBC", "qty": 0, "price": "100.00"}],
            )

        self.assertEqual(Bill.objects.count(), before)

    def test_encounter_must_belong_to_patient(self):
        other_patient = Patient.objects.create(
            first_name="Other",
            last_name="Patient",
            date_of_birth=date(1985, 1, 1),
            gender="M",
            national_id="FIN-TEST-ID-002",
            created_by=self.doctor,
        )

        with self.assertRaises(ValidationError):
            create_bill(
                other_patient.pk,
                self.encounter.pk,
                [{"description": "Consultation", "qty": 1, "price": "100.00"}],
            )

    def test_create_bill_rejects_direct_billing_without_encounter(self):
        before = Bill.objects.count()

        with self.assertRaisesMessage(ValidationError, "Direct billing"):
            create_bill(
                self.patient.pk,
                None,
                [{"description": "Consultation", "qty": 1, "price": "100.00"}],
            )

        self.assertEqual(Bill.objects.count(), before)

    def test_create_bill_rejects_encounter_without_assigned_doctor(self):
        encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="FIN-NO-DOCTOR-001",
            doctor=None,
        )
        before = Bill.objects.count()

        with self.assertRaisesMessage(ValidationError, "assigned doctor"):
            create_bill(
                self.patient.pk,
                encounter.pk,
                [{"description": "Consultation", "qty": 1, "price": "100.00"}],
            )

        self.assertEqual(Bill.objects.count(), before)

    def test_create_bill_rejects_doctor_without_facility(self):
        unassigned_doctor = User.objects.create_user(
            email="staff-test-66@example.com",
            password="test-only-password",
            role="doctor",
            facility=None,
        )
        encounter = Encounter.objects.create(
            patient=self.patient,
            visit_number="FIN-NO-FACILITY-001",
            doctor=unassigned_doctor,
        )
        before = Bill.objects.count()

        with self.assertRaisesMessage(ValidationError, "belong to a facility"):
            create_bill(
                self.patient.pk,
                encounter.pk,
                [{"description": "Consultation", "qty": 1, "price": "100.00"}],
            )

        self.assertEqual(Bill.objects.count(), before)

    def test_finalize_bill_rolls_back_when_claim_generation_fails(self):
        bill = Bill.objects.create(
            facility=self.facility,
            patient=self.patient,
            encounter=self.encounter,
            bill_no="FIN-FINALIZE-ROLLBACK-001",
            status=Bill.Status.DRAFT,
        )

        with patch(
            "apps.finance.services.generate_claim_from_bill",
            side_effect=ValidationError("Simulated claim validation failure"),
        ):
            with self.assertRaisesMessage(
                ValidationError, "Simulated claim validation failure"
            ):
                finalize_bill_and_claim(bill, policy=None)

        bill.refresh_from_db()
        self.assertEqual(bill.status, Bill.Status.DRAFT)

    def test_revenue_reports_use_paid_bill_items_only(self):
        paid_bill = Bill.objects.create(
            facility=self.facility,
            patient=self.patient,
            encounter=self.encounter,
            bill_no="FIN-PAID-TEST",
            status=Bill.Status.PAID,
        )
        BillItem.objects.create(
            bill=paid_bill,
            description="Lab: CBC",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=2,
            unit_price=Decimal("100.00"),
        )

        draft_bill = Bill.objects.create(
            facility=self.facility,
            patient=self.patient,
            encounter=self.encounter,
            bill_no="FIN-DRAFT-TEST",
            status=Bill.Status.DRAFT,
        )
        BillItem.objects.create(
            bill=draft_bill,
            description="Lab: Draft Test",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=1,
            unit_price=Decimal("999.00"),
        )

        self.assertEqual(get_total_revenue(), Decimal("200.00"))
        self.assertEqual(
            revenue_by_department(),
            [{"department": "lab", "total": Decimal("200.00")}],
        )
        self.assertEqual(
            top_services(),
            [{"description": "Lab: CBC", "total": Decimal("200.00")}],
        )



class FinanceReadOnlyEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Finance Endpoint Facility A",
            facility_code="FIN-ENDPOINT-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Finance Endpoint Facility B",
            facility_code="FIN-ENDPOINT-B",
            type="hospital",
        )

        cls.finance_a = User.objects.create_user(
            email="staff-test-67@example.com",
            password="test-only-password",
            role="finance",
            facility=cls.facility_a,
        )
        cls.finance_b = User.objects.create_user(
            email="staff-test-68@example.com",
            password="test-only-password",
            role="finance",
            facility=cls.facility_b,
        )
        cls.doctor_a = User.objects.create_user(
            email="staff-test-69@example.com",
            password="test-only-password",
            role="doctor",
            facility=cls.facility_a,
        )
        cls.finance_no_facility = User.objects.create_user(
            email="staff-test-70@example.com",
            password="test-only-password",
            role="finance",
            facility=None,
        )

        cls.patient_a = Patient.objects.create(
            first_name="Facility",
            last_name="Alpha",
            date_of_birth=date(1990, 1, 1),
            gender="F",
            national_id="FIN-ENDPOINT-PAT-A",
            created_by=cls.doctor_a,
        )
        cls.patient_b = Patient.objects.create(
            first_name="Facility",
            last_name="Beta",
            date_of_birth=date(1991, 1, 1),
            gender="M",
            national_id="FIN-ENDPOINT-PAT-B",
            created_by=cls.doctor_a,
        )

        cls.bill_a = Bill.objects.create(
            facility=cls.facility_a,
            patient=cls.patient_a,
            bill_no="FIN-ENDPOINT-BILL-A",
            status=Bill.Status.PAID,
        )
        BillItem.objects.create(
            bill=cls.bill_a,
            description="Alpha CBC",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=1,
            unit_price=Decimal("100.00"),
        )
        cls.payment_a = Payment.objects.create(
            bill=cls.bill_a,
            amount=Decimal("100.00"),
            method=Payment.Method.CASH,
            reference="FIN-ENDPOINT-PAY-A",
        )

        cls.bill_b = Bill.objects.create(
            facility=cls.facility_b,
            patient=cls.patient_b,
            bill_no="FIN-ENDPOINT-BILL-B",
            status=Bill.Status.PAID,
        )
        BillItem.objects.create(
            bill=cls.bill_b,
            description="Beta CBC",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=1,
            unit_price=Decimal("900.00"),
        )
        cls.payment_b = Payment.objects.create(
            bill=cls.bill_b,
            amount=Decimal("900.00"),
            method=Payment.Method.CASH,
            reference="FIN-ENDPOINT-PAY-B",
        )

    def setUp(self):
        self.client = APIClient()

    @staticmethod
    def response_rows(response):
        payload = response.data
        if isinstance(payload, dict) and "results" in payload:
            return payload["results"]
        return payload

    def test_finance_user_sees_only_own_facility_bills_and_payments(self):
        self.client.force_authenticate(user=self.finance_a)

        bills_response = self.client.get("/api/v1/finance/bills/")
        payments_response = self.client.get("/api/v1/finance/payments/")

        self.assertEqual(bills_response.status_code, 200)
        self.assertEqual(payments_response.status_code, 200)

        bill_rows = self.response_rows(bills_response)
        payment_rows = self.response_rows(payments_response)

        self.assertEqual(
            {row["id"] for row in bill_rows},
            {self.bill_a.pk},
        )
        self.assertEqual(
            {row["id"] for row in payment_rows},
            {self.payment_a.pk},
        )

        self.assertNotIn(
            self.bill_b.pk,
            {row["id"] for row in bill_rows},
        )
        self.assertNotIn(
            self.payment_b.pk,
            {row["id"] for row in payment_rows},
        )

    def test_dashboard_revenue_is_scoped_to_users_facility(self):
        self.client.force_authenticate(user=self.finance_a)

        response = self.client.get("/api/v1/finance/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Decimal(str(response.data["total_revenue"])),
            Decimal("100.00"),
        )
        self.assertEqual(response.data["total_bills"], 1)

        service_descriptions = {
            row["description"] for row in response.data["top_services"]
        }
        self.assertIn("Alpha CBC", service_descriptions)
        self.assertNotIn("Beta CBC", service_descriptions)

    def test_doctor_cannot_access_finance_endpoints(self):
        self.client.force_authenticate(user=self.doctor_a)

        for url in (
            "/api/v1/finance/bills/",
            "/api/v1/finance/payments/",
            "/api/v1/finance/dashboard/",
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_finance_user_without_facility_sees_no_records(self):
        self.client.force_authenticate(user=self.finance_no_facility)

        bills_response = self.client.get("/api/v1/finance/bills/")
        payments_response = self.client.get("/api/v1/finance/payments/")
        dashboard_response = self.client.get("/api/v1/finance/dashboard/")

        self.assertEqual(bills_response.status_code, 200)
        self.assertEqual(payments_response.status_code, 200)
        self.assertEqual(dashboard_response.status_code, 200)

        self.assertEqual(self.response_rows(bills_response), [])
        self.assertEqual(self.response_rows(payments_response), [])
        self.assertEqual(
            Decimal(str(dashboard_response.data["total_revenue"])),
            Decimal("0"),
        )
        self.assertEqual(dashboard_response.data["total_bills"], 0)
        for key in (
            "total_collections",
            "card_paid",
            "mobile_paid",
            "profit_is_estimate",
        ):
            self.assertIn(key, dashboard_response.data)

    def test_dashboard_sums_recorded_payments_by_method(self):
        Payment.objects.create(
            bill=self.bill_a,
            amount=Decimal("10.00"),
            method=Payment.Method.CARD,
            reference="FIN-DASH-CARD",
        )
        Payment.objects.create(
            bill=self.bill_a,
            amount=Decimal("20.00"),
            method=Payment.Method.MOBILE,
            reference="FIN-DASH-MOBILE",
        )
        Payment.objects.create(
            bill=self.bill_a,
            amount=Decimal("30.00"),
            method=Payment.Method.INSURANCE,
            reference="FIN-DASH-INSURANCE",
        )

        data = get_dashboard_data(self.facility_a.pk)

        self.assertEqual(Decimal(str(data["total_revenue"])), Decimal("160.00"))
        self.assertEqual(Decimal(str(data["cash_paid"])), Decimal("100.00"))
        self.assertEqual(Decimal(str(data["card_paid"])), Decimal("10.00"))
        self.assertEqual(Decimal(str(data["mobile_paid"])), Decimal("20.00"))
        self.assertEqual(Decimal(str(data["insurance_paid"])), Decimal("30.00"))

    def test_dashboard_collections_can_differ_from_paid_bill_item_totals(self):
        partially_paid_bill = Bill.objects.create(
            facility=self.facility_a,
            patient=self.patient_a,
            bill_no="FIN-DASH-PARTIAL",
            status=Bill.Status.FINALIZED,
        )
        BillItem.objects.create(
            bill=partially_paid_bill,
            description="Partially paid service",
            source=BillItem.Source.LAB,
            department="lab",
            quantity=1,
            unit_price=Decimal("200.00"),
        )
        Payment.objects.create(
            bill=partially_paid_bill,
            amount=Decimal("40.00"),
            method=Payment.Method.CASH,
            reference="FIN-DASH-PARTIAL-PAY",
        )

        data = get_dashboard_data(self.facility_a.pk)

        self.assertEqual(Decimal(str(data["total_revenue"])), Decimal("140.00"))
        self.assertEqual(data["total_bills"], 1)
        self.assertEqual(
            Decimal(str(data["departments"]["lab"]["amount"])),
            Decimal("100.00"),
        )
        self.assertEqual(
            {row["description"] for row in data["top_services"]},
            {"Alpha CBC"},
        )

    def test_dashboard_daily_collections_use_payment_date(self):
        self.payment_a.paid_at = timezone.now() - timedelta(days=2)
        self.payment_a.save(update_fields=["paid_at"])

        Payment.objects.create(
            bill=self.bill_a,
            amount=Decimal("25.00"),
            method=Payment.Method.CARD,
            reference="FIN-DASH-TODAY",
            paid_at=timezone.now(),
        )

        data = get_dashboard_data(self.facility_a.pk)

        self.assertEqual(Decimal(str(data["total_revenue"])), Decimal("125.00"))
        self.assertEqual(Decimal(str(data["today_revenue"])), Decimal("25.00"))
        self.assertEqual(
            sum((row["total"] for row in data["daily_revenue"]), Decimal("0.00")),
            Decimal("125.00"),
        )
        self.assertGreaterEqual(len(data["daily_revenue"]), 2)

    def test_dashboard_helper_without_facility_returns_no_cross_facility_data(self):
        data = get_dashboard_data(None)

        self.assertEqual(Decimal(str(data["total_revenue"])), Decimal("0.00"))
        self.assertEqual(Decimal(str(data["total_collections"])), Decimal("0.00"))
        self.assertEqual(data["total_bills"], 0)
        self.assertEqual(data["daily_revenue"], [])
        self.assertEqual(data["top_services"], [])
        self.assertEqual(data["revenue_by_department"], [])

    def test_bill_and_payment_endpoints_are_read_only(self):
        self.client.force_authenticate(user=self.finance_a)

        bill_response = self.client.post(
            "/api/v1/finance/bills/",
            {},
            format="json",
        )
        payment_response = self.client.post(
            "/api/v1/finance/payments/",
            {},
            format="json",
        )

        self.assertEqual(bill_response.status_code, 405)
        self.assertEqual(payment_response.status_code, 405)


class ServiceTariffModelTests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Tariff Test Facility",
            facility_code="TARIFF-TEST-A",
            type="hospital",
        )
        self.other_facility = Facility.objects.create(
            name="Tariff Other Facility",
            facility_code="TARIFF-TEST-B",
            type="hospital",
        )
        self.service = BillableService.objects.create(
            facility=self.facility,
            department="laboratory",
            service_code="TARIFF-CBC",
            name="Complete Blood Count",
            service_type=BillableService.ServiceType.LAB_TEST,
        )
        self.provider = InsuranceProvider.objects.create(
            name="Tariff Test Provider",
            code="TARIFF-PROVIDER-A",
            facility=self.facility,
        )
        self.other_provider = InsuranceProvider.objects.create(
            name="Tariff Other Provider",
            code="TARIFF-PROVIDER-B",
            facility=self.other_facility,
        )
        self.plan = InsurancePlan.objects.create(
            provider=self.provider,
            name="Tariff Test Plan",
            code="TARIFF-PLAN-A",
            facility=self.facility,
        )
        self.other_plan = InsurancePlan.objects.create(
            provider=self.other_provider,
            name="Tariff Other Plan",
            code="TARIFF-PLAN-B",
            facility=self.other_facility,
        )

    def test_departmental_catalogue_links_match_service_type_and_department(self):
        drug = Drug.objects.create(
            name="Finance Test Drug",
            generic_name="Finance Test Generic",
            strength="500 mg",
            form="Tablet",
        )
        lab_test = LabTest.objects.create(
            name="Finance Test Laboratory Test",
            code="FIN-LAB-001",
            category="Haematology",
            specimen_type="Blood",
            price=Decimal("0.00"),
        )
        radiology_type = RadiologyStudyType.objects.create(
            name="Finance Test X-Ray",
            modality="X-Ray",
        )

        cases = [
            (
                drug,
                "pharmacy",
                BillableService.ServiceType.MEDICINE,
                "FIN-DRUG-001",
            ),
            (
                lab_test,
                "laboratory",
                BillableService.ServiceType.LAB_TEST,
                "FIN-LAB-001-SERVICE",
            ),
            (
                radiology_type,
                "radiology",
                BillableService.ServiceType.RADIOLOGY,
                "FIN-RAD-001",
            ),
        ]

        for source, department, service_type, code in cases:
            with self.subTest(source=source.__class__.__name__):
                service = BillableService(
                    facility=self.facility,
                    department=department,
                    service_code=code,
                    name=str(source),
                    service_type=service_type,
                    catalogue_source=BillableService.CatalogueSource.DEPARTMENTAL,
                    source_content_type=ContentType.objects.get_for_model(source),
                    source_object_id=source.pk,
                )
                service.save()
                self.assertTrue(
                    BillableService.objects.filter(pk=service.pk).exists()
                )

    def test_departmental_catalogue_rejects_wrong_service_type_or_department(self):
        lab_test = LabTest.objects.create(
            name="Finance Mismatch Test",
            code="FIN-MISMATCH-001",
            category="Haematology",
            specimen_type="Blood",
            price=Decimal("0.00"),
        )
        content_type = ContentType.objects.get_for_model(lab_test)

        invalid_cases = [
            {
                "department": "laboratory",
                "service_type": BillableService.ServiceType.MEDICINE,
                "service_code": "FIN-BAD-TYPE",
            },
            {
                "department": "radiology",
                "service_type": BillableService.ServiceType.LAB_TEST,
                "service_code": "FIN-BAD-DEPARTMENT",
            },
        ]

        for values in invalid_cases:
            with self.subTest(values=values):
                service = BillableService(
                    facility=self.facility,
                    name="Invalid departmental service",
                    catalogue_source=BillableService.CatalogueSource.DEPARTMENTAL,
                    source_content_type=content_type,
                    source_object_id=lab_test.pk,
                    **values,
                )
                with self.assertRaises(ValidationError):
                    service.save()

    def make_clinical_source(self, *, facility=None):
        category = HealthcareServiceCategory.objects.create(
            code="finance-clinical-category",
            name="Finance Clinical Category",
        )
        clinical_service = HealthcareService.objects.create(
            category=category,
            code="finance-clinical-service",
            name="Finance Clinical Service",
            care_settings=["OUTPATIENT"],
            applicable_facility_levels=["L1", "L2"],
        )
        configuration = FacilityHealthcareService.objects.create(
            facility=facility or self.facility,
            service=clinical_service,
            is_available=True,
            accepts_referrals=True,
        )
        return configuration, clinical_service, category

    def make_clinical_billable_service(self, configuration, **overrides):
        values = {
            "facility": self.facility,
            "department": "outpatient",
            "service_code": "FIN-CLINICAL-001",
            "name": "Explicit Finance Service Name",
            "service_type": BillableService.ServiceType.PROCEDURE,
            "catalogue_source": BillableService.CatalogueSource.DEPARTMENTAL,
            "source_content_type": ContentType.objects.get_for_model(
                configuration
            ),
            "source_object_id": configuration.pk,
        }
        values.update(overrides)
        return BillableService(**values)

    def test_clinical_facility_service_can_link_with_explicit_finance_classification(self):
        configuration, _, _ = self.make_clinical_source()

        service = self.make_clinical_billable_service(configuration)
        service.save()

        self.assertTrue(
            BillableService.objects.filter(pk=service.pk).exists()
        )
        self.assertEqual(service.department, "outpatient")
        self.assertEqual(
            service.service_type,
            BillableService.ServiceType.PROCEDURE,
        )
        self.assertEqual(service.source_object_id, configuration.pk)

    def test_clinical_finance_link_rejects_unavailable_configuration(self):
        configuration, _, _ = self.make_clinical_source()
        configuration.is_available = False
        configuration.save(update_fields=["is_available"])

        service = self.make_clinical_billable_service(
            configuration,
            service_code="FIN-CLINICAL-UNAVAILABLE",
        )

        with self.assertRaises(ValidationError):
            service.save()

    def test_clinical_finance_link_rejects_inactive_service_or_category(self):
        configuration, clinical_service, category = self.make_clinical_source()

        clinical_service.is_active = False
        clinical_service.save(update_fields=["is_active"])

        service = self.make_clinical_billable_service(
            configuration,
            service_code="FIN-CLINICAL-INACTIVE-SERVICE",
        )
        with self.assertRaises(ValidationError):
            service.save()

        clinical_service.is_active = True
        clinical_service.save(update_fields=["is_active"])
        category.is_active = False
        category.save(update_fields=["is_active"])

        service = self.make_clinical_billable_service(
            configuration,
            service_code="FIN-CLINICAL-INACTIVE-CATEGORY",
        )
        with self.assertRaises(ValidationError):
            service.save()

    def test_clinical_finance_link_rejects_configuration_from_another_facility(self):
        configuration, _, _ = self.make_clinical_source(
            facility=self.other_facility
        )

        service = self.make_clinical_billable_service(
            configuration,
            service_code="FIN-CLINICAL-CROSS-FACILITY",
        )

        with self.assertRaises(ValidationError):
            service.save()

    def make_tariff(self, **overrides):
        values = {
            "facility": self.facility,
            "service": self.service,
            "payer_category": Encounter.PayerCategory.SHA_PHC,
            "price": Decimal("500.00"),
            "effective_from": date(2026, 1, 1),
        }
        values.update(overrides)
        return ServiceTariff(**values)

    def test_category_tariff_saves_and_uses_kes(self):
        tariff = self.make_tariff()
        tariff.save()

        self.assertEqual(tariff.currency, "KES")
        self.assertEqual(tariff.facility_id, self.facility.pk)
        self.assertEqual(tariff.payer_category, "SHA_PHC")

    def test_provider_and_plan_tariff_saves(self):
        tariff = self.make_tariff(
            payer_category=None,
            provider=self.provider,
            plan=self.plan,
        )
        tariff.save()

        self.assertEqual(tariff.provider_id, self.provider.pk)
        self.assertEqual(tariff.plan_id, self.plan.pk)

    def test_rejects_service_from_another_facility(self):
        other_service = BillableService.objects.create(
            facility=self.other_facility,
            department="laboratory",
            service_code="TARIFF-OTHER-CBC",
            name="Other Facility CBC",
            service_type=BillableService.ServiceType.LAB_TEST,
        )

        with self.assertRaises(ValidationError):
            self.make_tariff(service=other_service).save()

    def test_rejects_provider_from_another_facility(self):
        with self.assertRaises(ValidationError):
            self.make_tariff(
                payer_category=None,
                provider=self.other_provider,
            ).save()

    def test_rejects_plan_not_belonging_to_selected_provider(self):
        with self.assertRaises(ValidationError):
            self.make_tariff(
                payer_category=None,
                provider=self.provider,
                plan=self.other_plan,
            ).save()

    def test_tariff_audit_cannot_be_updated_or_deleted(self):
        tariff = self.make_tariff()
        tariff.save()

        audit = TariffChangeAudit.objects.create(
            tariff=tariff,
            action=TariffChangeAudit.Action.CREATED,
            new_price=tariff.price,
            reason="Initial test tariff creation",
        )

        with self.assertRaises(ValidationError):
            audit.save()

        with self.assertRaises(ValidationError):
            audit.delete()

        self.assertTrue(
            TariffChangeAudit.objects.filter(pk=audit.pk).exists()
        )
    def test_database_rejects_overlapping_active_category_tariffs(self):
        first = self.make_tariff()
        first.save()

        overlapping = self.make_tariff(
            price=Decimal("600.00"),
            effective_from=date(2026, 6, 1),
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                overlapping.save()
    def test_database_rejects_bulk_audit_update(self):
        tariff = self.make_tariff()
        tariff.save()
        audit = TariffChangeAudit.objects.create(
            tariff=tariff,
            action=TariffChangeAudit.Action.CREATED,
            new_price=tariff.price,
            reason="Original audit reason",
        )

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                TariffChangeAudit.objects.filter(pk=audit.pk).update(reason="Tampered")

        audit.refresh_from_db()
        self.assertEqual(audit.reason, "Original audit reason")

    def test_database_rejects_bulk_audit_delete(self):
        tariff = self.make_tariff()
        tariff.save()
        audit = TariffChangeAudit.objects.create(
            tariff=tariff,
            action=TariffChangeAudit.Action.CREATED,
            new_price=tariff.price,
            reason="Audit delete protection test",
        )

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                TariffChangeAudit.objects.filter(pk=audit.pk).delete()

        self.assertTrue(TariffChangeAudit.objects.filter(pk=audit.pk).exists())

    def test_database_rejects_audit_truncate(self):
        tariff = self.make_tariff()
        tariff.save()
        audit = TariffChangeAudit.objects.create(
            tariff=tariff,
            action=TariffChangeAudit.Action.CREATED,
            new_price=tariff.price,
            reason="Audit truncate protection test",
        )

        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("TRUNCATE TABLE finance_tariffchangeaudit")

        self.assertTrue(TariffChangeAudit.objects.filter(pk=audit.pk).exists())
