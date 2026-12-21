from unittest.mock import patch

from django.test import TestCase
from django.db.models import Sum
from rest_framework.test import APIClient

from apps.core.models import Facility, User
from apps.patients.models import Patient
from apps.clinical.models import Encounter, Prescription, Treatment
from apps.supply_chain.models import (
    InventoryItem,
    InventoryPrice,
    StockBatch,
    StockIssue,
    StockIssueItem,
    StockIssueBatchAllocation,
    StoreLocation,
)
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.pharmacy.models import (
    Dispensing,
    PrescriptionReview,
    Drug,
    DrugInventoryMapping,
)


class DispensingFacilitySecurityTests(TestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Test Facility A",
            facility_code="TEST-PHARM-A",
            type="clinic",
        )
        self.facility_b = Facility.objects.create(
            name="Test Facility B",
            facility_code="TEST-PHARM-B",
            type="clinic",
        )

        self.pharmacist = User.objects.create_user(
            email="staff-test-118@example.com",
            password="test-password",
            role="pharmacy",
            facility=self.facility_a,
        )

        self.patient = Patient.objects.create(
            first_name="Test",
            last_name="Patient",
            date_of_birth="1990-01-01",
            gender="M",
            national_id="PHARM-SECURITY-TEST-001",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.pharmacist)
        self.url = "/api/v1/pharmacy/dispense/"

    def create_treatment(self, facility, visit_number):
        encounter = Encounter.objects.create(
            patient=self.patient,
            facility=facility,
            visit_number=visit_number,
        )
        return Treatment.objects.create(
            encounter=encounter,
            drug="Test medicine",
        )

    @patch("apps.pharmacy.views.issue_stock")
    def test_cannot_dispense_treatment_from_another_facility(
        self, mock_issue_stock
    ):
        treatment = self.create_treatment(
            self.facility_b,
            "PHARM-SEC-CROSS-001",
        )

        response = self.client.post(
            self.url,
            {
                "treatment_id": treatment.id,
                "inventory_item": 999999,
                "location": 999999,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        mock_issue_stock.assert_not_called()
        self.assertEqual(Dispensing.objects.count(), 0)

    @patch("apps.pharmacy.views.issue_stock")
    def test_cannot_dispense_non_drug_inventory_item(
        self, mock_issue_stock
    ):
        treatment = self.create_treatment(
            self.facility_a,
            "PHARM-SEC-NONDRUG-001",
        )

        consumable = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Test consumable",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )

        response = self.client.post(
            self.url,
            {
                "treatment_id": treatment.id,
                "inventory_item": consumable.id,
                "location": 999999,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        mock_issue_stock.assert_not_called()
        self.assertEqual(Dispensing.objects.count(), 0)


    @patch("apps.pharmacy.views.issue_stock")
    def test_valid_dispensing_creates_record_and_calls_stock_service_once(
        self, mock_issue_stock
    ):
        treatment = self.create_treatment(
            self.facility_a,
            "PHARM-SUCCESS-001",
        )

        drug_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Test dispensing medicine",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )

        pharmacy_location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Test Pharmacy",
            code="TEST-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )

        InventoryPrice.objects.create(
            facility=self.facility_a,
            item=drug_item,
            location=pharmacy_location,
            selling_price="12.50",
            is_active=True,
        )

        stock_issue = StockIssue.objects.create(
            facility=self.facility_a,
            issued_to=f"Treatment {treatment.id}",
            issued_by=self.pharmacist,
            location=pharmacy_location,
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "treatment_id": treatment.id,
                "inventory_item": drug_item.id,
                "location": pharmacy_location.id,
                "quantity": 2,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        mock_issue_stock.assert_called_once()
        self.assertTrue(
            mock_issue_stock.call_args.kwargs["exclude_unknown_expiry"]
        )

        dispensing = Dispensing.objects.get()
        self.assertEqual(dispensing.treatment_id, treatment.id)
        self.assertEqual(dispensing.inventory_item, drug_item)
        self.assertEqual(dispensing.stock_issue, stock_issue)
        self.assertEqual(dispensing.location, pharmacy_location)
        self.assertEqual(dispensing.quantity_dispensed, 2)
        self.assertEqual(str(dispensing.selling_price), "12.50")
        self.assertEqual(dispensing.dispensed_by, self.pharmacist)

    @patch("apps.pharmacy.views.issue_stock")
    def test_dispensing_rejected_without_active_selling_price(
        self, mock_issue_stock
    ):
        treatment = self.create_treatment(
            self.facility_a,
            "PHARM-NO-PRICE-001",
        )

        drug_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Medicine without price",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )

        pharmacy_location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Unpriced Test Pharmacy",
            code="TEST-UNPRICED",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )

        response = self.client.post(
            self.url,
            {
                "treatment_id": treatment.id,
                "inventory_item": drug_item.id,
                "location": pharmacy_location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "No active selling price is configured for "
            "this item in the selected Pharmacy Store.",
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(Dispensing.objects.count(), 0)


    def create_prescription(self, facility, visit_number, quantity=10):
        encounter = Encounter.objects.create(
            patient=self.patient,
            facility=facility,
            visit_number=visit_number,
        )

        return Prescription.objects.create(
            encounter=encounter,
            patient=self.patient,
            facility=facility,
            drug="Test prescription medicine",
            strength="500 mg",
            dose="1 tablet",
            unit="tablet",
            route="ORAL",
            frequency="Twice daily",
            duration_days=5,
            quantity=quantity,
            prescribed_by=self.pharmacist,
        )

    def create_approved_review(self, prescription, inventory_item=None):
        if inventory_item is None:
            inventory_item = InventoryItem.objects.create(
                facility=prescription.facility,
                name=prescription.drug,
                category=InventoryItem.Category.DRUG,
                unit=prescription.unit,
            )

        snapshot = {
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

        return PrescriptionReview.objects.create(
            prescription=prescription,
            facility=prescription.facility,
            pharmacist=self.pharmacist,
            decision=PrescriptionReview.Decision.APPROVED,
            notes="Test approval",
            prescription_snapshot=snapshot,
            approved_inventory_item=inventory_item,
            approved_item_name=inventory_item.name,
            approved_item_unit=inventory_item.unit,
            is_substitution=False,
            substitution_reason="",
        )

    def test_pharmacist_can_approve_prescription_without_changing_it(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-REVIEW-API-001",
            quantity=5,
        )
        original_status = prescription.status
        original_dose = prescription.dose

        approved_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name=prescription.drug,
            category=InventoryItem.Category.DRUG,
            unit=prescription.unit,
        )

        response = self.client.post(
            f"/api/v1/pharmacy/prescriptions/{prescription.id}/review/",
            {
                "decision": "APPROVED",
                "notes": "Prescription reviewed and approved.",
                "inventory_item": approved_item.id,
                "is_substitution": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["decision"], "APPROVED")

        review = PrescriptionReview.objects.get(
            prescription=prescription
        )
        self.assertEqual(review.pharmacist, self.pharmacist)
        self.assertEqual(review.facility, self.facility_a)
        self.assertEqual(review.approved_inventory_item, approved_item)
        self.assertEqual(review.approved_item_name, approved_item.name)
        self.assertEqual(review.approved_item_unit, approved_item.unit)
        self.assertFalse(review.is_substitution)
        self.assertEqual(review.substitution_reason, "")
        self.assertEqual(
            review.prescription_snapshot["dose"],
            original_dose,
        )

        prescription.refresh_from_db()
        self.assertEqual(prescription.status, original_status)
        self.assertEqual(prescription.dose, original_dose)

    def test_cannot_approve_prescription_with_non_drug_inventory_item(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-REVIEW-CONSUMABLE-001",
            quantity=5,
        )

        consumable = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Test Gloves",
            category=InventoryItem.Category.CONSUMABLE,
            unit="box",
        )

        response = self.client.post(
            f"/api/v1/pharmacy/prescriptions/{prescription.id}/review/",
            {
                "decision": "APPROVED",
                "notes": "Attempted approval with consumable stock.",
                "inventory_item": consumable.id,
                "is_substitution": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("must be a DRUG item", response.data["error"])
        self.assertEqual(
            PrescriptionReview.objects.filter(
                prescription=prescription
            ).count(),
            0,
        )
    def test_query_and_rejection_reviews_require_notes(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-REVIEW-NOTES-001",
            quantity=5,
        )

        for decision in ("QUERY", "REJECTED"):
            with self.subTest(decision=decision):
                response = self.client.post(
                    f"/api/v1/pharmacy/prescriptions/{prescription.id}/review/",
                    {
                        "decision": decision,
                        "notes": "   ",
                    },
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn("Notes are required", response.data["error"])

        self.assertEqual(
            PrescriptionReview.objects.filter(
                prescription=prescription
            ).count(),
            0,
        )

    def test_pharmacist_can_list_active_drug_catalogue_without_legacy_stock_or_price(self):
        drug = Drug.objects.create(
            name="Catalogue Paracetamol",
            generic_name="Paracetamol",
            strength="500 mg",
            form="Tablet",
            manufacturer="Test Manufacturer",
            atc_code="N02BE01",
            unit_price="99.99",
        )
        Drug.objects.create(
            name="Inactive Catalogue Drug",
            generic_name="Inactive Generic",
            strength="10 mg",
            form="Capsule",
            is_active=False,
        )

        response = self.client.get("/api/v1/pharmacy/drugs/")

        self.assertEqual(response.status_code, 200)
        matching_items = [
            item for item in response.data if item["drug_id"] == drug.id
        ]
        self.assertEqual(len(matching_items), 1)
        item = matching_items[0]
        self.assertEqual(item["drug_id"], drug.id)
        self.assertEqual(item["name"], "Catalogue Paracetamol")
        self.assertEqual(item["generic_name"], "Paracetamol")
        self.assertEqual(item["strength"], "500 mg")
        self.assertEqual(item["form"], "Tablet")
        self.assertEqual(item["manufacturer"], "Test Manufacturer")
        self.assertEqual(item["atc_code"], "N02BE01")
        self.assertTrue(item["is_formulary"])
        self.assertFalse(item["requires_approval"])
        self.assertNotIn("unit_price", item)
        self.assertNotIn("quantity", item)
        self.assertNotIn("stock", item)

    def test_drug_catalogue_search_matches_name_generic_strength_and_form(self):
        Drug.objects.create(
            name="Brand Alpha",
            generic_name="Amoxicillin",
            strength="250 mg",
            form="Capsule",
        )
        Drug.objects.create(
            name="Brand Beta",
            generic_name="Ibuprofen",
            strength="400 mg",
            form="Tablet",
        )

        for term in ("Alpha", "Amoxicillin", "250 mg", "Capsule"):
            with self.subTest(search=term):
                response = self.client.get(
                    "/api/v1/pharmacy/drugs/",
                    {"search": term},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.data), 1)
                self.assertEqual(response.data[0]["name"], "Brand Alpha")

        response = self.client.get(
            "/api/v1/pharmacy/drugs/",
            {"search": "no-such-medicine"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_doctor_can_access_drug_catalogue(self):
        drug = Drug.objects.create(
            name="Doctor Catalogue Drug",
            generic_name="Generic Medicine",
            strength="5 mg",
            form="Tablet",
        )
        doctor = User.objects.create_user(
            email="staff-test-119@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=doctor)

        response = self.client.get("/api/v1/pharmacy/drugs/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]["drug_id"], drug.id)

    def test_nurse_cannot_access_drug_catalogue(self):
        nurse = User.objects.create_user(
            email="staff-test-120@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=nurse)

        response = self.client.get("/api/v1/pharmacy/drugs/")

        self.assertEqual(response.status_code, 403)
    def create_generic_substitution_stock(
        self, drug, suffix, price="12.50"
    ):
        item = InventoryItem.objects.create(
            facility=self.facility_a,
            name=f"Substitution item {suffix}",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        location = StoreLocation.objects.create(
            facility=self.facility_a,
            name=f"Substitution pharmacy {suffix}",
            code=f"SUBSTITUTION-PHARMACY-{suffix}",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )
        InventoryPrice.objects.create(
            facility=self.facility_a,
            item=item,
            location=location,
            selling_price=price,
            is_active=True,
        )
        StockBatch.objects.create(
            facility=self.facility_a,
            item=item,
            location=location,
            batch_number=f"SUBSTITUTION-BATCH-{suffix}",
            expiry_date=timezone.localdate(),
            quantity_received=10,
            quantity_available=10,
        )
        DrugInventoryMapping.objects.create(
            facility=self.facility_a,
            drug=drug,
            inventory_item=item,
            is_active=True,
            approved_by=self.pharmacist,
            approved_at=timezone.now(),
        )
        return item, location

    def test_pharmacy_user_can_access_generic_substitution_endpoint(self):
        drug = Drug.objects.create(
            name="Test Medicine",
            generic_name="Test generic",
            strength="500 mg",
            form="tablet",
        )
        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": drug.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["drug_id"], drug.id)
        self.assertEqual(response.data["stock"], 0)
        self.assertEqual(response.data["alternatives"], [])
        self.assertIn("approved facility mappings", response.data["message"])

    def test_doctor_can_access_generic_substitution_endpoint(self):
        drug = Drug.objects.create(
            name="Doctor Test Medicine",
            generic_name="Test generic",
            strength="500 mg",
            form="tablet",
        )
        doctor = User.objects.create_user(
            email="staff-test-121@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=doctor)

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": drug.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["drug_id"], drug.id)
        self.assertEqual(response.data["alternatives"], [])

    def test_nurse_cannot_access_generic_substitution_endpoint(self):
        drug = Drug.objects.create(
            name="Nurse Test Medicine",
            generic_name="Test generic",
            strength="500 mg",
            form="tablet",
        )
        nurse = User.objects.create_user(
            email="staff-test-122@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=nurse)

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": drug.id},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_generic_substitution_requires_explicit_drug_id(self):
        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug": "Test Medicine"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("drug_id", response.data["error"])

    def test_generic_substitution_returns_only_approved_stocked_alternatives(self):
        selected = Drug.objects.create(
            name="Selected Test Medicine",
            generic_name="Shared generic",
            strength="500 mg",
            form="tablet",
        )
        alternative = Drug.objects.create(
            name="Alternative Test Medicine",
            generic_name="Shared generic",
            strength="500 mg",
            form="tablet",
        )
        self.create_generic_substitution_stock(
            alternative, "VALID-001", price="14.25"
        )

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": selected.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["drug_id"], selected.id)
        self.assertEqual(response.data["stock"], 0)
        self.assertEqual(len(response.data["alternatives"]), 1)
        result = response.data["alternatives"][0]
        self.assertEqual(result["drug_id"], alternative.id)
        self.assertEqual(result["stock"], 10)
        self.assertEqual(str(result["estimated_cost"]), "14.25")
        self.assertEqual(result["location_id"] > 0, True)
        self.assertIn("No clinical safety assessment", response.data["message"])

    def test_generic_substitution_rejects_inactive_catalogue_drug(self):
        drug = Drug.objects.create(
            name="Inactive Test Medicine",
            generic_name="Test generic",
            strength="500 mg",
            form="tablet",
            is_active=False,
        )

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": drug.id},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
    def test_generic_substitution_excludes_inactive_mapping(self):
        selected = Drug.objects.create(
            name="Selected Inactive Mapping Medicine",
            generic_name="Inactive mapping generic",
            strength="500 mg",
            form="tablet",
        )
        alternative = Drug.objects.create(
            name="Inactive Mapping Alternative",
            generic_name="Inactive mapping generic",
            strength="500 mg",
            form="tablet",
        )
        self.create_generic_substitution_stock(alternative, "INACTIVE-MAP-001")
        DrugInventoryMapping.objects.filter(drug=alternative).update(is_active=False)

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": selected.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["alternatives"], [])

    def test_generic_substitution_excludes_expired_and_unknown_expiry_stock(self):
        selected = Drug.objects.create(
            name="Selected Expiry Medicine",
            generic_name="Expiry generic",
            strength="250 mg",
            form="tablet",
        )
        alternative = Drug.objects.create(
            name="Expiry Alternative",
            generic_name="Expiry generic",
            strength="250 mg",
            form="tablet",
        )
        item, location = self.create_generic_substitution_stock(
            alternative, "EXPIRY-001"
        )
        StockBatch.objects.filter(item=item, location=location).update(
            expiry_date=timezone.localdate().replace(year=2000)
        )
        StockBatch.objects.create(
            facility=self.facility_a,
            item=item,
            location=location,
            batch_number="SUBSTITUTION-BATCH-EXPIRY-UNKNOWN-001",
            expiry_date=None,
            quantity_received=5,
            quantity_available=5,
        )

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": selected.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["alternatives"], [])

    def test_generic_substitution_excludes_stock_without_active_price(self):
        selected = Drug.objects.create(
            name="Selected Unpriced Medicine",
            generic_name="Unpriced generic",
            strength="100 mg",
            form="tablet",
        )
        alternative = Drug.objects.create(
            name="Unpriced Alternative",
            generic_name="Unpriced generic",
            strength="100 mg",
            form="tablet",
        )
        item, _location = self.create_generic_substitution_stock(
            alternative, "UNPRICED-001"
        )
        InventoryPrice.objects.filter(item=item).update(is_active=False)

        response = self.client.post(
            "/api/v1/pharmacy/generic-substitution/",
            {"drug_id": selected.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["alternatives"], [])

    def test_non_pharmacy_user_cannot_review_prescription(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-REVIEW-ROLE-001",
            quantity=5,
        )

        doctor = User.objects.create_user(
            email="staff-test-123@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=doctor)

        response = self.client.post(
            f"/api/v1/pharmacy/prescriptions/{prescription.id}/review/",
            {
                "decision": "APPROVED",
                "notes": "Attempted review by non-pharmacy user.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            PrescriptionReview.objects.filter(
                prescription=prescription
            ).count(),
            0,
        )

    def test_cannot_review_prescription_from_another_facility(self):
        prescription = self.create_prescription(
            self.facility_b,
            "PHARM-REVIEW-CROSS-001",
            quantity=5,
        )

        response = self.client.post(
            f"/api/v1/pharmacy/prescriptions/{prescription.id}/review/",
            {
                "decision": "APPROVED",
                "notes": "Attempted cross-facility review.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            PrescriptionReview.objects.filter(
                prescription=prescription
            ).count(),
            0,
        )

    def test_pharmacy_queue_excludes_other_facility_prescriptions(self):
        self.create_prescription(
            self.facility_b,
            "PHARM-QUEUE-CROSS-001",
        )

        response = self.client.get("/api/v1/pharmacy/queue/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            any(
                item.get("record_type") == "PRESCRIPTION"
                for item in response.data
            )
        )

    def test_pharmacy_queue_reports_remaining_prescription_quantity(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-QUEUE-PARTIAL-001",
            quantity=10,
        )

        Dispensing.objects.create(
            prescription=prescription,
            quantity_dispensed=3,
            dispensed_by=self.pharmacist,
        )

        prescription.status = "PARTIALLY_DISPENSED"
        prescription.save(update_fields=["status", "updated_at"])

        response = self.client.get("/api/v1/pharmacy/queue/")

        self.assertEqual(response.status_code, 200)

        queued = next(
            (
                item
                for item in response.data
                if item.get("record_type") == "PRESCRIPTION"
                and item.get("prescription_id") == prescription.id
            ),
            None,
        )

        self.assertIsNotNone(queued)
        self.assertEqual(queued["quantity"], 10)
        self.assertEqual(queued["remaining_quantity"], 7)

    def test_pharmacy_queue_exposes_latest_approval_and_approved_item(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-QUEUE-APPROVAL-001",
            quantity=5,
        )
        review = self.create_approved_review(prescription)

        response = self.client.get("/api/v1/pharmacy/queue/")

        self.assertEqual(response.status_code, 200)
        queued = next(
            (
                item for item in response.data
                if item.get("record_type") == "PRESCRIPTION"
                and item.get("prescription_id") == prescription.id
            ),
            None,
        )

        self.assertIsNotNone(queued)
        self.assertEqual(queued["review_decision"], "APPROVED")
        self.assertEqual(queued["review_notes"], review.notes)
        self.assertEqual(queued["reviewed_by"], self.pharmacist.id)
        self.assertIsNotNone(queued["reviewed_at"])
        self.assertEqual(
            queued["approved_inventory_item"],
            review.approved_inventory_item_id,
        )
        self.assertEqual(queued["approved_item_name"], review.approved_item_name)
        self.assertEqual(queued["approved_item_unit"], review.approved_item_unit)
        self.assertFalse(queued["is_substitution"])
        self.assertEqual(queued["substitution_reason"], "")

    def test_pharmacy_stock_api_includes_item_category_for_all_stock_types(self):
        location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Stock Category Test Pharmacy",
            code="TEST-STOCK-CATEGORY-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )

        drug_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Stock category test medicine",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        consumable_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Stock category test gloves",
            category=InventoryItem.Category.CONSUMABLE,
            unit="box",
        )

        StockBatch.objects.create(
            facility=self.facility_a,
            item=drug_item,
            location=location,
            batch_number="CATEGORY-DRUG-001",
            quantity_received=10,
            quantity_available=10,
        )
        StockBatch.objects.create(
            facility=self.facility_a,
            item=consumable_item,
            location=location,
            batch_number="CATEGORY-CONSUMABLE-001",
            quantity_received=7,
            quantity_available=7,
        )

        response = self.client.get("/api/v1/pharmacy/stock/")

        self.assertEqual(response.status_code, 200)
        stock_by_item = {
            row["item"]: row
            for row in response.data
        }
        self.assertIn(drug_item.id, stock_by_item)
        self.assertIn(consumable_item.id, stock_by_item)
        self.assertEqual(
            stock_by_item[drug_item.id]["item_category"],
            InventoryItem.Category.DRUG,
        )
        self.assertEqual(
            stock_by_item[consumable_item.id]["item_category"],
            InventoryItem.Category.CONSUMABLE,
        )


    def create_priced_pharmacy_stock(self):
        drug_item = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Test prescription dispensing medicine",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )

        location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Prescription Test Pharmacy",
            code="TEST-PRESCRIPTION-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )

        InventoryPrice.objects.create(
            facility=self.facility_a,
            item=drug_item,
            location=location,
            selling_price="12.50",
            is_active=True,
        )

        stock_issue = StockIssue.objects.create(
            facility=self.facility_a,
            issued_to="Prescription test",
            issued_by=self.pharmacist,
            location=location,
        )

        return drug_item, location, stock_issue


    @patch("apps.pharmacy.views.issue_stock")
    def test_prescription_without_approval_cannot_be_dispensed(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-NO-APPROVAL-001",
            quantity=5,
        )
        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "A current pharmacist APPROVED review is required before dispensing.",
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(
            prescription.dispensing_records.count(),
            0,
        )


    @patch("apps.pharmacy.views.issue_stock")
    def test_latest_query_review_overrides_earlier_approval(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-QUERY-OVERRIDE-001",
            quantity=5,
        )
        self.create_approved_review(prescription)

        PrescriptionReview.objects.create(
            prescription=prescription,
            facility=self.facility_a,
            pharmacist=self.pharmacist,
            decision=PrescriptionReview.Decision.QUERY,
            notes="Please clarify the prescribed dose.",
            prescription_snapshot={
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
            },
        )

        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "A current pharmacist APPROVED review is required before dispensing.",
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(prescription.dispensing_records.count(), 0)


    @patch("apps.pharmacy.views.issue_stock")
    def test_changed_prescription_requires_new_review(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-STALE-REVIEW-001",
            quantity=5,
        )
        self.create_approved_review(prescription)

        prescription.dose = "2 tablets"
        prescription.save(update_fields=["dose", "updated_at"])

        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "The prescription has changed since pharmacist review. A new review is required.",
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(prescription.dispensing_records.count(), 0)


    @patch("apps.pharmacy.views.issue_stock")
    def test_changed_prescription_requires_new_review(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-STALE-REVIEW-001",
            quantity=5,
        )
        self.create_approved_review(prescription)

        prescription.dose = "2 tablets"
        prescription.save(update_fields=["dose", "updated_at"])

        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "The prescription has changed since pharmacist review. A new review is required.",
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(prescription.dispensing_records.count(), 0)


    @patch("apps.pharmacy.views.issue_stock")
    def test_dispensing_rejects_stock_item_not_approved_by_pharmacist(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-WRONG-APPROVED-ITEM-001",
            quantity=5,
        )

        # The helper creates and approves a different facility-owned DRUG item.
        review = self.create_approved_review(prescription)

        # This item has a valid pharmacy price but is not the approved item.
        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        self.assertNotEqual(
            review.approved_inventory_item_id,
            drug_item.id,
        )

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            (
                "The selected stock item does not match the "
                "medicine approved by the pharmacist. A new "
                "review is required before dispensing."
            ),
        )
        mock_issue_stock.assert_not_called()
        self.assertEqual(
            prescription.dispensing_records.count(),
            0,
        )


    @patch("apps.pharmacy.views.issue_stock")
    def test_prescription_partial_dispensing_updates_status_and_links_record(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-PRESCRIPTION-PARTIAL-001",
            quantity=10,
        )
        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        self.create_approved_review(prescription, drug_item)
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 3,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        mock_issue_stock.assert_called_once()
        self.assertTrue(
            mock_issue_stock.call_args.kwargs["exclude_unknown_expiry"]
        )

        prescription.refresh_from_db()
        self.assertEqual(
            prescription.status,
            "PARTIALLY_DISPENSED",
        )

        dispensing = Dispensing.objects.get(
            prescription=prescription
        )
        self.assertIsNone(dispensing.treatment_id)
        self.assertEqual(dispensing.quantity_dispensed, 3)
        self.assertEqual(dispensing.inventory_item, drug_item)
        self.assertEqual(dispensing.stock_issue, stock_issue)
        self.assertEqual(dispensing.location, location)
        self.assertEqual(
            response.data["prescription_id"],
            prescription.id,
        )


    @patch("apps.pharmacy.views.issue_stock")
    def test_final_partial_fill_marks_prescription_dispensed(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-PRESCRIPTION-FINAL-001",
            quantity=10,
        )

        Dispensing.objects.create(
            prescription=prescription,
            quantity_dispensed=7,
            dispensed_by=self.pharmacist,
        )
        prescription.status = "PARTIALLY_DISPENSED"
        prescription.save(update_fields=["status", "updated_at"])
        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        self.create_approved_review(prescription, drug_item)
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 3,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        mock_issue_stock.assert_called_once()
        self.assertTrue(
            mock_issue_stock.call_args.kwargs["exclude_unknown_expiry"]
        )

        prescription.refresh_from_db()
        self.assertEqual(prescription.status, "DISPENSED")

        total_dispensed = prescription.dispensing_records.aggregate(
            total=Sum("quantity_dispensed")
        )["total"]
        self.assertEqual(total_dispensed, 10)

        queue_response = self.client.get("/api/v1/pharmacy/queue/")
        self.assertFalse(
            any(
                item.get("record_type") == "PRESCRIPTION"
                and item.get("prescription_id") == prescription.id
                for item in queue_response.data
            )
        )


    @patch("apps.pharmacy.views.issue_stock")
    def test_prescription_overdispensing_is_rejected(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-PRESCRIPTION-OVER-001",
            quantity=5,
        )

        Dispensing.objects.create(
            prescription=prescription,
            quantity_dispensed=3,
            dispensed_by=self.pharmacist,
        )
        prescription.status = "PARTIALLY_DISPENSED"
        prescription.save(update_fields=["status", "updated_at"])
        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        self.create_approved_review(prescription, drug_item)
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 3,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["remaining_quantity"], 2)
        mock_issue_stock.assert_not_called()

        self.assertEqual(
            prescription.dispensing_records.count(),
            1,
        )
        prescription.refresh_from_db()
        self.assertEqual(
            prescription.status,
            "PARTIALLY_DISPENSED",
        )


    @patch("apps.pharmacy.views.issue_stock")
    def test_cancelled_prescription_cannot_be_dispensed(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-CANCEL-001",
            quantity=5,
        )
        prescription.status = "CANCELLED"
        prescription.save(update_fields=["status", "updated_at"])

        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        mock_issue_stock.assert_not_called()
        self.assertEqual(
            prescription.dispensing_records.count(),
            0,
        )

        prescription.refresh_from_db()
        self.assertEqual(prescription.status, "CANCELLED")

    @patch("apps.pharmacy.views.issue_stock")
    def test_cannot_dispense_prescription_from_another_facility(
        self, mock_issue_stock
    ):
        prescription = self.create_prescription(
            self.facility_b,
            "PHARM-FOREIGN-001",
            quantity=5,
        )

        drug_item, location, stock_issue = (
            self.create_priced_pharmacy_stock()
        )
        mock_issue_stock.return_value = stock_issue

        response = self.client.post(
            self.url,
            {
                "prescription_id": prescription.id,
                "inventory_item": drug_item.id,
                "location": location.id,
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        mock_issue_stock.assert_not_called()
        self.assertEqual(
            prescription.dispensing_records.count(),
            0,
        )

    @patch("apps.pharmacy.views.issue_stock")
    def test_dispense_requires_exactly_one_record_identifier(
        self, mock_issue_stock
    ):
        invalid_payloads = [
            {
                "inventory_item": 999999,
                "location": 999999,
                "quantity": 1,
            },
            {
                "treatment_id": 1,
                "prescription_id": 1,
                "inventory_item": 999999,
                "location": 999999,
                "quantity": 1,
            },
        ]

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.url,
                    payload,
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn(
                    "Provide exactly one",
                    response.data["error"],
                )

        mock_issue_stock.assert_not_called()
        self.assertEqual(Dispensing.objects.count(), 0)

    def test_new_prescription_review_can_be_created(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-IMMUTABLE-CREATE",
            quantity=5,
        )

        review = self.create_approved_review(prescription)

        self.assertIsNotNone(review.pk)
        self.assertEqual(
            PrescriptionReview.objects.filter(
                prescription=prescription
            ).count(),
            1,
        )

    def test_existing_prescription_review_cannot_be_modified(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-IMMUTABLE-SAVE",
            quantity=5,
        )
        review = self.create_approved_review(prescription)

        review.notes = "Attempted alteration"

        with self.assertRaises(TypeError):
            review.save()

        review.refresh_from_db()
        self.assertEqual(review.notes, "Test approval")

    def test_existing_prescription_review_cannot_be_deleted(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-IMMUTABLE-DELETE",
            quantity=5,
        )
        review = self.create_approved_review(prescription)

        with self.assertRaises(TypeError):
            review.delete()

        self.assertTrue(
            PrescriptionReview.objects.filter(pk=review.pk).exists()
        )

    def test_prescription_review_queryset_blocks_bulk_changes(self):
        prescription = self.create_prescription(
            self.facility_a,
            "PHARM-IMMUTABLE-BULK",
            quantity=5,
        )
        review = self.create_approved_review(prescription)

        queryset = PrescriptionReview.objects.filter(pk=review.pk)

        with self.assertRaises(TypeError):
            queryset.update(notes="Bulk alteration")

        with self.assertRaises(TypeError):
            queryset.delete()

        review.refresh_from_db()
        self.assertEqual(review.notes, "Test approval")
        self.assertTrue(
            PrescriptionReview.objects.filter(pk=review.pk).exists()
        )

    def test_dispensing_history_returns_only_matching_batch_allocations(self):
        from datetime import date, timedelta

        drug_a = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Traceability medicine A",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        drug_b = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Traceability medicine B",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Traceability Pharmacy",
            code="TRACE-PHARMACY",
            location_type=StoreLocation.LocationType.PHARMACY,
            is_active=True,
        )
        issue = StockIssue.objects.create(
            facility=self.facility_a,
            issued_to="Batch traceability test",
            issued_by=self.pharmacist,
            location=location,
        )
        issue_item_a = StockIssueItem.objects.create(
            facility=self.facility_a,
            issue=issue,
            item=drug_a,
            quantity_issued=3,
        )
        issue_item_b = StockIssueItem.objects.create(
            facility=self.facility_a,
            issue=issue,
            item=drug_b,
            quantity_issued=7,
        )
        batch_a = StockBatch.objects.create(
            facility=self.facility_a,
            item=drug_a,
            location=location,
            batch_number="TRACE-A-001",
            expiry_date=date.today() + timedelta(days=180),
            quantity_received=3,
            quantity_available=0,
        )
        batch_b = StockBatch.objects.create(
            facility=self.facility_a,
            item=drug_b,
            location=location,
            batch_number="TRACE-B-001",
            expiry_date=date.today() + timedelta(days=270),
            quantity_received=7,
            quantity_available=0,
        )
        StockIssueBatchAllocation.objects.create(
            facility=self.facility_a,
            issue_item=issue_item_a,
            batch=batch_a,
            quantity_issued=3,
        )
        StockIssueBatchAllocation.objects.create(
            facility=self.facility_a,
            issue_item=issue_item_b,
            batch=batch_b,
            quantity_issued=7,
        )
        Dispensing.objects.create(
            treatment_id=None,
            inventory_item=drug_a,
            stock_issue=issue,
            location=location,
            quantity_dispensed=3,
            selling_price="12.50",
            dispensed_by=self.pharmacist,
        )

        response = self.client.get("/api/v1/pharmacy/history/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        allocations = response.data[0]["batch_allocations"]
        self.assertEqual(len(allocations), 1)
        self.assertEqual(allocations[0]["batch_id"], batch_a.id)
        self.assertEqual(allocations[0]["batch_number"], "TRACE-A-001")
        self.assertEqual(
            allocations[0]["expiry_date"],
            batch_a.expiry_date.isoformat(),
        )
        self.assertEqual(allocations[0]["quantity_issued"], 3)




class DrugInventoryMappingTests(TestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Drug Mapping Facility A",
            facility_code="DRUG-MAP-A",
            type="clinic",
        )
        self.facility_b = Facility.objects.create(
            name="Drug Mapping Facility B",
            facility_code="DRUG-MAP-B",
            type="clinic",
        )

        self.pharmacist_a = User.objects.create_user(
            email="staff-test-124@example.com",
            password="test-password",
            role="pharmacy",
            facility=self.facility_a,
        )
        self.pharmacist_b = User.objects.create_user(
            email="staff-test-125@example.com",
            password="test-password",
            role="pharmacy",
            facility=self.facility_b,
        )
        self.doctor = User.objects.create_user(
            email="staff-test-126@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )

        self.drug = Drug.objects.create(
            name="Drug Mapping Test Medicine",
            generic_name="Test generic",
            strength="500 mg",
            form="tablet",
        )

        self.item_a = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Drug Mapping Supply Item A",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )
        self.item_b = InventoryItem.objects.create(
            facility=self.facility_b,
            name="Drug Mapping Supply Item B",
            category=InventoryItem.Category.DRUG,
            unit="tablet",
        )

    def test_mapping_inventory_lookup_is_facility_and_drug_scoped(self):
        consumable = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Mapping Lookup Consumable",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        response = client.get("/api/v1/pharmacy/inventory-items/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            [{
                "id": self.item_a.id,
                "name": self.item_a.name,
                "category": InventoryItem.Category.DRUG,
                "unit": self.item_a.unit,
            }],
        )
        self.assertNotIn(self.item_b.id, [row["id"] for row in response.data])
        self.assertNotIn(consumable.id, [row["id"] for row in response.data])
        self.assertEqual(
            set(response.data[0].keys()),
            {"id", "name", "category", "unit"},
        )

    def test_mapping_inventory_lookup_denies_doctor(self):
        client = APIClient()
        client.force_authenticate(user=self.doctor)

        response = client.get("/api/v1/pharmacy/inventory-items/")

        self.assertEqual(response.status_code, 403)

    def test_mapping_inventory_lookup_denies_pharmacist_without_facility(self):
        unassigned_pharmacist = User.objects.create_user(
            email="staff-test-127@example.com",
            password="test-password",
            role="pharmacy",
            facility=None,
        )
        client = APIClient()
        client.force_authenticate(user=unassigned_pharmacist)

        response = client.get("/api/v1/pharmacy/inventory-items/")

        self.assertEqual(response.status_code, 403)

    def test_mapping_api_lists_only_current_facility_mappings(self):
        mapping_a = self.make_mapping()
        mapping_a.save()
        mapping_b = DrugInventoryMapping.objects.create(
            facility=self.facility_b,
            drug=self.drug,
            inventory_item=self.item_b,
        )

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.get("/api/v1/pharmacy/mappings/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.data], [mapping_a.id])
        self.assertNotIn(mapping_b.id, [row["id"] for row in response.data])

    def test_mapping_api_creates_new_mapping_inactive(self):
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        response = client.post(
            "/api/v1/pharmacy/mappings/",
            {
                "drug_id": self.drug.id,
                "inventory_item_id": self.item_a.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data["is_active"])
        self.assertIsNone(response.data["approved_by_id"])
        self.assertIsNone(response.data["approved_at"])

        mapping = DrugInventoryMapping.objects.get(pk=response.data["id"])
        self.assertEqual(mapping.facility, self.facility_a)
        self.assertEqual(mapping.drug, self.drug)
        self.assertEqual(mapping.inventory_item, self.item_a)
        self.assertFalse(mapping.is_active)

    def test_mapping_api_rejects_cross_facility_inventory_item(self):
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        mappings_before = DrugInventoryMapping.objects.count()
        response = client.post(
            "/api/v1/pharmacy/mappings/",
            {
                "drug_id": self.drug.id,
                "inventory_item_id": self.item_b.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(DrugInventoryMapping.objects.count(), mappings_before)

    def test_mapping_api_rejects_non_drug_inventory_item(self):
        consumable = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Mapping API Test Consumable",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        mappings_before = DrugInventoryMapping.objects.count()
        response = client.post(
            "/api/v1/pharmacy/mappings/",
            {
                "drug_id": self.drug.id,
                "inventory_item_id": consumable.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(DrugInventoryMapping.objects.count(), mappings_before)

    def test_mapping_api_rejects_client_supplied_approval_fields(self):
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        mappings_before = DrugInventoryMapping.objects.count()
        response = client.post(
            "/api/v1/pharmacy/mappings/",
            {
                "drug_id": self.drug.id,
                "inventory_item_id": self.item_a.id,
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(DrugInventoryMapping.objects.count(), mappings_before)

    def test_mapping_api_denies_doctor(self):
        client = APIClient()
        client.force_authenticate(user=self.doctor)

        response = client.get("/api/v1/pharmacy/mappings/")

        self.assertEqual(response.status_code, 403)

    def test_mapping_api_denies_pharmacist_without_facility(self):
        unassigned_pharmacist = User.objects.create_user(
            email="staff-test-128@example.com",
            password="test-password",
            role="pharmacy",
            facility=None,
        )
        client = APIClient()
        client.force_authenticate(user=unassigned_pharmacist)

        response = client.get("/api/v1/pharmacy/mappings/")

        self.assertEqual(response.status_code, 403)


    def test_mapping_approval_api_activates_mapping_for_same_facility_pharmacist(self):
        mapping = self.make_mapping()
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["approved_by_id"], self.pharmacist_a.id)
        self.assertIsNotNone(response.data["approved_at"])

        mapping.refresh_from_db()
        self.assertTrue(mapping.is_active)
        self.assertEqual(mapping.approved_by, self.pharmacist_a)
        self.assertIsNotNone(mapping.approved_at)

    def test_mapping_approval_api_hides_other_facility_mapping(self):
        mapping = self.make_mapping()
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_b)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)
        self.assertIsNone(mapping.approved_by_id)
        self.assertIsNone(mapping.approved_at)

    def test_mapping_approval_api_denies_doctor(self):
        mapping = self.make_mapping()
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.doctor)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)

    def test_mapping_approval_api_denies_pharmacist_without_facility(self):
        mapping = self.make_mapping()
        mapping.save()
        unassigned_pharmacist = User.objects.create_user(
            email="staff-test-129@example.com",
            password="test-password",
            role="pharmacy",
            facility=None,
        )

        client = APIClient()
        client.force_authenticate(user=unassigned_pharmacist)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)

    def test_mapping_approval_api_repeat_preserves_original_approval(self):
        approved_at = timezone.now()
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.pharmacist_a,
            approved_at=approved_at,
        )
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["approved_by_id"], self.pharmacist_a.id)

        mapping.refresh_from_db()
        self.assertEqual(mapping.approved_by, self.pharmacist_a)
        self.assertEqual(mapping.approved_at, approved_at)

    def test_mapping_approval_api_returns_404_for_unknown_mapping(self):
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            "/api/v1/pharmacy/mappings/999999/approve/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)


    def test_mapping_deactivation_api_deactivates_and_preserves_approval(self):
        approved_at = timezone.now()
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.pharmacist_a,
            approved_at=approved_at,
        )
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)
        self.assertEqual(mapping.approved_by_id, self.pharmacist_a.id)
        self.assertEqual(mapping.approved_at, approved_at)
        self.assertEqual(response.data["approved_by_id"], self.pharmacist_a.id)

    def test_mapping_deactivation_api_hides_other_facility_mapping(self):
        mapping = self.make_mapping()
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_b)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)

    def test_mapping_deactivation_api_denies_doctor(self):
        mapping = self.make_mapping()
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.doctor)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_mapping_deactivation_api_denies_pharmacist_without_facility(self):
        mapping = self.make_mapping()
        mapping.save()
        unassigned_pharmacist = User.objects.create_user(
            email="staff-test-130@example.com",
            password="test-password",
            role="pharmacy",
            facility=None,
        )

        client = APIClient()
        client.force_authenticate(user=unassigned_pharmacist)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_mapping_deactivation_api_repeat_preserves_approval(self):
        approved_at = timezone.now()
        mapping = self.make_mapping(
            is_active=False,
            approved_by=self.pharmacist_a,
            approved_at=approved_at,
        )
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("already inactive", response.data["message"])
        mapping.refresh_from_db()
        self.assertFalse(mapping.is_active)
        self.assertEqual(mapping.approved_by_id, self.pharmacist_a.id)
        self.assertEqual(mapping.approved_at, approved_at)

    def test_mapping_deactivation_api_returns_404_for_unknown_mapping(self):
        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)
        response = client.post(
            "/api/v1/pharmacy/mappings/999999/deactivate/",
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_mapping_can_be_reapproved_after_deactivation(self):
        original_approval = timezone.now()
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.pharmacist_a,
            approved_at=original_approval,
        )
        mapping.save()

        client = APIClient()
        client.force_authenticate(user=self.pharmacist_a)

        deactivate_response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/deactivate/",
            {},
            format="json",
        )
        self.assertEqual(deactivate_response.status_code, 200)

        approve_response = client.post(
            f"/api/v1/pharmacy/mappings/{mapping.id}/approve/",
            {},
            format="json",
        )

        self.assertEqual(approve_response.status_code, 200)
        mapping.refresh_from_db()
        self.assertTrue(mapping.is_active)
        self.assertEqual(mapping.approved_by_id, self.pharmacist_a.id)
        self.assertGreaterEqual(mapping.approved_at, original_approval)


    def make_mapping(self, **overrides):
        values = {
            "facility": self.facility_a,
            "drug": self.drug,
            "inventory_item": self.item_a,
        }
        values.update(overrides)
        return DrugInventoryMapping(**values)

    def test_inactive_mapping_can_be_created_without_approval(self):
        mapping = self.make_mapping()
        mapping.save()

        self.assertFalse(mapping.is_active)
        self.assertIsNone(mapping.approved_by_id)
        self.assertIsNone(mapping.approved_at)

    def test_non_drug_inventory_item_is_rejected(self):
        consumable = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Drug Mapping Test Consumable",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
        )

        mapping = self.make_mapping(inventory_item=consumable)

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_inventory_item_from_another_facility_is_rejected(self):
        mapping = self.make_mapping(inventory_item=self.item_b)

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_active_mapping_without_approval_is_rejected(self):
        mapping = self.make_mapping(is_active=True)

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_non_pharmacy_user_cannot_approve_mapping(self):
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.doctor,
            approved_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_pharmacist_from_another_facility_cannot_approve_mapping(self):
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.pharmacist_b,
            approved_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_same_facility_pharmacist_can_approve_mapping(self):
        approved_at = timezone.now()
        mapping = self.make_mapping(
            is_active=True,
            approved_by=self.pharmacist_a,
            approved_at=approved_at,
        )
        mapping.save()

        self.assertIsNotNone(mapping.pk)
        self.assertTrue(mapping.is_active)
        self.assertEqual(mapping.approved_by, self.pharmacist_a)

    def test_approval_user_and_timestamp_must_be_supplied_together(self):
        mapping = self.make_mapping(approved_by=self.pharmacist_a)

        with self.assertRaises(ValidationError):
            mapping.save()

    def test_duplicate_facility_drug_inventory_mapping_is_rejected(self):
        self.make_mapping().save()

        duplicate = self.make_mapping()

        with self.assertRaises(ValidationError):
            duplicate.save()


class DrugCatalogueRegistrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="staff-test-131@example.com",
            password="test-password",
            role="admin",
        )
        self.doctor = User.objects.create_user(
            email="staff-test-132@example.com",
            password="test-password",
            role="doctor",
        )
        self.pharmacist = User.objects.create_user(
            email="staff-test-133@example.com",
            password="test-password",
            role="pharmacy",
        )
        self.url = "/api/v1/pharmacy/drugs/"

    def payload(self):
        return {
            "name": "Phase One Registration Test Drug",
            "generic_name": "Example Generic",
            "strength": "250 mg",
            "form": "Capsule",
            "manufacturer": "Test Manufacturer",
            "atc_code": "J01CA04",
            "is_formulary": True,
            "requires_approval": False,
            "unit_price": "999.00",
        }

    def test_admin_can_register_drug_without_setting_legacy_price(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.url, self.payload(), format="json")

        self.assertEqual(response.status_code, 201)
        drug = Drug.objects.get(pk=response.data["drug_id"])
        self.assertEqual(drug.name, self.payload()["name"])
        self.assertEqual(drug.unit_price, 0)
        self.assertNotIn("unit_price", response.data)
        self.assertFalse(
            DrugInventoryMapping.objects.filter(drug=drug).exists()
        )

    def test_duplicate_drug_name_is_rejected(self):
        Drug.objects.create(name=self.payload()["name"])
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url, self.payload(), format="json")

        self.assertEqual(response.status_code, 400)

    def test_doctor_cannot_register_drug(self):
        self.client.force_authenticate(user=self.doctor)

        response = self.client.post(self.url, self.payload(), format="json")

        self.assertEqual(response.status_code, 403)

    def test_pharmacist_cannot_register_drug(self):
        self.client.force_authenticate(user=self.pharmacist)

        response = self.client.post(self.url, self.payload(), format="json")

        self.assertEqual(response.status_code, 403)

    def test_admin_can_retire_drug_without_deleting_record(self):
        drug = Drug.objects.create(name="Phase One Retirement Test Drug")
        original_id = drug.pk
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"drug_id": original_id, "is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        drug.refresh_from_db()
        self.assertEqual(drug.pk, original_id)
        self.assertFalse(drug.is_active)
        self.assertTrue(Drug.objects.filter(pk=original_id).exists())
