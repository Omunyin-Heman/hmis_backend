from decimal import Decimal

from django.test import SimpleTestCase



from apps.laboratory.serializers import LabResultSerializer

from datetime import date, datetime, timezone as dt_timezone



from django.urls import reverse

from rest_framework.test import APITestCase



from apps.core.models import Facility, User

from apps.patients.models import Patient

from apps.clinical.models import Encounter

from apps.laboratory.models import (

    LabOrder,

    LabOrderItem,

    LabResult,

    LabTest,

    LabTestParameter,

    Sample,

)

from apps.laboratory.serializers import LabResultSerializer



from datetime import date, datetime, timezone as dt_timezone



from django.urls import reverse

from rest_framework.test import APITestCase



from apps.core.models import Facility, User

from apps.patients.models import Patient

from apps.clinical.models import Encounter

from apps.laboratory.models import LabOrder, LabOrderItem, LabResult, LabTest, LabTestParameter, Sample





from datetime import timedelta
from django.utils import timezone
from apps.supply_chain.models import InventoryItem, StockBatch, StockLedger, StockTransferItem, StoreLocation


class LabResultValidationTests(SimpleTestCase):

    # These tests must not access the live or test database.

    databases = []



    def validate_result(self, result_data):

        serializer = LabResultSerializer(

            data={"result_data": result_data}

        )

        return serializer.is_valid(), serializer.errors



    def test_empty_result_object_is_rejected(self):

        valid, _ = self.validate_result({})

        self.assertFalse(valid)



    def test_blank_generic_result_is_rejected(self):

        valid, _ = self.validate_result({"result": "   "})

        self.assertFalse(valid)



    def test_populated_generic_result_is_accepted(self):

        valid, errors = self.validate_result(

            {"result": "TEST_ONLY"}

        )

        self.assertTrue(valid, errors)



    def test_cbc_comments_without_parameters_are_rejected(self):

        valid, _ = self.validate_result({

            "test_type": "CBC",

            "comments": "TEST_ONLY",

        })

        self.assertFalse(valid)



    def test_cbc_parameter_value_is_accepted(self):

        valid, errors = self.validate_result({

            "test_type": "CBC",

            "HB": "TEST_ONLY",

        })

        self.assertTrue(valid, errors)



    def test_numeric_zero_is_a_valid_supplied_value(self):

        valid, errors = self.validate_result({

            "test_type": "CBC",

            "HB": 0,

        })

        self.assertTrue(valid, errors)



    def test_parameter_code_result_is_accepted(self):

        valid, errors = self.validate_result({"TEST_PARAM": "5"})

        self.assertTrue(valid, errors)



    def test_parameter_code_result_with_numeric_zero_is_accepted(self):

        valid, errors = self.validate_result({"TEST_PARAM": 0})

        self.assertTrue(valid, errors)



    def test_blank_parameter_code_result_is_rejected(self):

        valid, _ = self.validate_result({"TEST_PARAM": "   "})

        self.assertFalse(valid)





class LabTestParameterManagementAPITests(APITestCase):

    @classmethod

    def setUpTestData(cls):

        cls.facility = Facility.objects.create(

            name="Parameter API Facility",

            facility_code="PARAM-API-FACILITY",

            type="hospital",

        )

        cls.lab_user = User.objects.create_user(

            email="staff-test-82@example.com",

            password="TestOnly-Password-123!",

            role="lab",

            facility=cls.facility,

        )

        cls.doctor_user = User.objects.create_user(

            email="staff-test-83@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility,

        )

        cls.test = LabTest.objects.create(

            name="Parameter API Test",

            code="PARAM-API-TEST",

            category="General",

            specimen_type="Blood",

            unit="",

            price=Decimal("0.00"),

            is_active=True,

        )



    def test_lab_can_create_parameter(self):

        self.client.force_authenticate(self.lab_user)

        response = self.client.post(

            reverse("lab-test-parameter-list"),

            {

                "test": self.test.pk,

                "name": "Haemoglobin",

                "code": "HB_PARAM_API",

                "unit": "g/dL",

                "display_order": 1,

                "active": True,

                "required_for_verification": True,

            },

            format="json",

        )

        self.assertEqual(response.status_code, 201, response.data)

        self.assertTrue(

            LabTestParameter.objects.filter(

                test=self.test,

                name="Haemoglobin",

                required_for_verification=True,

                active=True,

            ).exists()

        )



    def test_qualitative_parameter_requires_allowed_values(self):
        self.client.force_authenticate(self.lab_user)
        response = self.client.post(
            reverse("lab-test-parameter-list"),
            {
                "test": self.test.pk,
                "name": "Qualitative API Test",
                "code": "QUAL_API_TEST",
                "result_type": "qualitative",
                "allowed_values": [],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(
            LabTestParameter.objects.filter(
                test=self.test,
                code="QUAL_API_TEST",
            ).exists()
        )

    def test_qualitative_parameter_accepts_configured_values(self):
        self.client.force_authenticate(self.lab_user)
        response = self.client.post(
            reverse("lab-test-parameter-list"),
            {
                "test": self.test.pk,
                "name": "Qualitative API Test",
                "code": "QUAL_API_TEST",
                "result_type": "qualitative",
                "allowed_values": ["Positive", "Negative"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data["allowed_values"],
            ["Positive", "Negative"],
        )
        parameter = LabTestParameter.objects.get(
            test=self.test,
            code="QUAL_API_TEST",
        )
        self.assertEqual(parameter.result_type, "qualitative")
        self.assertEqual(parameter.allowed_values, ["Positive", "Negative"])

    def test_numeric_parameter_rejects_allowed_values(self):
        self.client.force_authenticate(self.lab_user)
        response = self.client.post(
            reverse("lab-test-parameter-list"),
            {
                "test": self.test.pk,
                "name": "Numeric API Test",
                "code": "NUMERIC_API_TEST",
                "result_type": "numeric",
                "allowed_values": ["One", "Two"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)

    def test_doctor_can_list_but_cannot_create_parameter(self):

        self.client.force_authenticate(self.doctor_user)



        listing = self.client.get(reverse("lab-test-parameter-list"))

        self.assertEqual(listing.status_code, 200, listing.data)



        creation = self.client.post(

            reverse("lab-test-parameter-list"),

            {

                "test": self.test.pk,

                "name": "Restricted Parameter",

                "code": "RESTRICTED_PARAM",

            },

            format="json",

        )

        self.assertEqual(creation.status_code, 403, creation.data)

        self.assertFalse(

            LabTestParameter.objects.filter(

                test=self.test,

                name="Restricted Parameter",

            ).exists()

        )



    def test_duplicate_active_parameter_name_is_rejected(self):

        LabTestParameter.objects.create(

            test=self.test,

            name="Haemoglobin",

            code="HB_ONE",

            active=True,

        )

        self.client.force_authenticate(self.lab_user)



        response = self.client.post(

            reverse("lab-test-parameter-list"),

            {

                "test": self.test.pk,

                "name": "  haemoglobin  ",

                "code": "HB_TWO",

                "active": True,

            },

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)

        self.assertFalse(

            LabTestParameter.objects.filter(

                test=self.test,

                code="HB_TWO",

            ).exists()

        )



    def test_duplicate_active_parameter_code_is_rejected(self):

        LabTestParameter.objects.create(

            test=self.test,

            name="Haemoglobin One",

            code="HB_DUPLICATE",

            active=True,

        )

        self.client.force_authenticate(self.lab_user)



        response = self.client.post(

            reverse("lab-test-parameter-list"),

            {

                "test": self.test.pk,

                "name": "Haemoglobin Two",

                "code": "hb_duplicate",

                "active": True,

            },

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)



    def test_delete_deactivates_parameter_and_retains_row(self):

        parameter = LabTestParameter.objects.create(

            test=self.test,

            name="Retained Parameter",

            code="RETAINED_PARAM",

            active=True,

        )

        self.client.force_authenticate(self.lab_user)



        response = self.client.delete(

            reverse("lab-test-parameter-detail", args=[parameter.pk])

        )

        self.assertEqual(response.status_code, 200, response.data)



        parameter.refresh_from_db()

        self.assertFalse(parameter.active)

        self.assertTrue(

            LabTestParameter.objects.filter(pk=parameter.pk).exists()

        )



    def test_list_excludes_inactive_parameters(self):

        active = LabTestParameter.objects.create(

            test=self.test,

            name="Active Parameter",

            code="ACTIVE_PARAM",

            active=True,

        )

        inactive = LabTestParameter.objects.create(

            test=self.test,

            name="Inactive Parameter",

            code="INACTIVE_PARAM",

            active=False,

        )

        self.client.force_authenticate(self.lab_user)



        response = self.client.get(reverse("lab-test-parameter-list"))

        self.assertEqual(response.status_code, 200, response.data)

        returned_ids = {item["id"] for item in response.data}

        self.assertIn(active.pk, returned_ids)

        self.assertNotIn(inactive.pk, returned_ids)



    def test_inactive_test_cannot_receive_new_parameter(self):

        inactive_test = LabTest.objects.create(

            name="Inactive Parameter Parent Test",

            code="INACTIVE-PARAM-PARENT",

            category="General",

            specimen_type="Blood",

            unit="",

            price=Decimal("0.00"),

            is_active=False,

        )

        self.client.force_authenticate(self.lab_user)



        response = self.client.post(

            reverse("lab-test-parameter-list"),

            {

                "test": inactive_test.pk,

                "name": "Blocked Parameter",

                "code": "BLOCKED_PARAM",

                "active": True,

            },

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)

        self.assertFalse(

            LabTestParameter.objects.filter(

                test=inactive_test,

                name="Blocked Parameter",

            ).exists()

        )



class LabFacilityIsolationTests(APITestCase):

    """Verify laboratory records are isolated by assigned doctor's facility."""



    @classmethod

    def setUpTestData(cls):

        cls.facility_a = Facility.objects.create(

            name="Lab Test Facility A",

            facility_code="LAB-TEST-A",

            type="hospital",

        )

        cls.facility_b = Facility.objects.create(

            name="Lab Test Facility B",

            facility_code="LAB-TEST-B",

            type="hospital",

        )



        cls.doctor_a = User.objects.create_user(

            email="staff-test-84@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility_a,

        )

        cls.doctor_b = User.objects.create_user(

            email="staff-test-85@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility_b,

        )

        cls.lab_a = User.objects.create_user(

            email="staff-test-86@example.com",

            password="TestOnly-Password-123!",

            role="lab",

            facility=cls.facility_a,

        )

        cls.admin_a = User.objects.create_user(

            email="staff-test-87@example.com",

            password="TestOnly-Password-123!",

            role="admin",

            facility=cls.facility_a,

        )

        cls.finance_a = User.objects.create_user(

            email="staff-test-88@example.com",

            password="TestOnly-Password-123!",

            role="finance",

            facility=cls.facility_a,

        )

        cls.lab_b = User.objects.create_user(

            email="staff-test-89@example.com",

            password="TestOnly-Password-123!",

            role="lab",

            facility=cls.facility_b,

        )

        cls.lab_without_facility = User.objects.create_user(

            email="staff-test-90@example.com",

            password="TestOnly-Password-123!",

            role="lab",

            facility=None,

        )



        cls.patient_a = Patient.objects.create(

            first_name="Test",

            last_name="PatientA",

            date_of_birth=date(1990, 1, 1),

            gender="M",

            national_id="LAB-TEST-NID-A",

            created_by=cls.doctor_a,

        )

        cls.patient_b = Patient.objects.create(

            first_name="Test",

            last_name="PatientB",

            date_of_birth=date(1991, 1, 1),

            gender="F",

            national_id="LAB-TEST-NID-B",

            created_by=cls.doctor_b,

        )



        cls.encounter_a = Encounter.objects.create(
            patient=cls.patient_a,
            facility=cls.facility_a,
            visit_number="LAB-TEST-VISIT-A",
            doctor=cls.doctor_a,
            created_by=cls.doctor_a,
        )

        cls.encounter_b = Encounter.objects.create(
            patient=cls.patient_b,
            facility=cls.facility_b,
            visit_number="LAB-TEST-VISIT-B",
            doctor=cls.doctor_b,
            created_by=cls.doctor_b,
        )



        cls.order_a = LabOrder.objects.create(

            patient=cls.patient_a,

            encounter=cls.encounter_a,

            ordered_by=cls.doctor_a,

        )

        cls.order_b = LabOrder.objects.create(

            patient=cls.patient_b,

            encounter=cls.encounter_b,

            ordered_by=cls.doctor_b,

        )



        cls.result_a = LabResult.objects.create(

            order=cls.order_a,

            result_data={"result": "TEST-RESULT-A"},

        )

        cls.result_b = LabResult.objects.create(

            order=cls.order_b,

            result_data={"result": "TEST-RESULT-B"},

        )



        cls.test_item = LabTest.objects.create(

            name="Isolation Test",

            code="LAB-ISOLATION-TEST",

            category="General",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="100.00",

        )



    def _validate_configured_qualitative_result(self, submitted_value):
        LabOrderItem.objects.create(
            order=self.order_a,
            test=self.test_item,
        )
        LabTestParameter.objects.create(
            test=self.test_item,
            name="HIV Result",
            code="HIV_RESULT",
            result_type="qualitative",
            allowed_values=["Positive", "Negative"],
            active=True,
        )
        serializer = LabResultSerializer(
            instance=self.result_a,
            data={"result_data": {"hiv_result": submitted_value}},
            partial=True,
        )
        return serializer.is_valid(), serializer.errors

    def test_configured_qualitative_result_accepts_case_insensitive_choice(self):
        valid, errors = self._validate_configured_qualitative_result(" positive ")
        self.assertTrue(valid, errors)

    def test_configured_qualitative_result_rejects_unconfigured_choice(self):
        valid, errors = self._validate_configured_qualitative_result("Equivocal")
        self.assertFalse(valid)
        self.assertIn("result_data", errors)

    def test_order_list_is_facility_scoped(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.get(reverse("lab-order-list"))

        self.assertEqual(response.status_code, 200)

        returned_ids = {item["id"] for item in response.data}

        self.assertIn(self.order_a.id, returned_ids)

        self.assertNotIn(self.order_b.id, returned_ids)



    def test_other_facility_order_cannot_be_retrieved(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.get(

            reverse("lab-order-detail", args=[self.order_b.id])

        )

        self.assertEqual(response.status_code, 404)



    def test_result_list_is_facility_scoped(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.get(reverse("lab-result-list"))

        self.assertEqual(response.status_code, 200)

        returned_ids = {item["id"] for item in response.data}

        self.assertIn(self.result_a.id, returned_ids)

        self.assertNotIn(self.result_b.id, returned_ids)



    def test_other_facility_result_cannot_be_retrieved(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.get(

            reverse("lab-result-detail", args=[self.result_b.id])

        )

        self.assertEqual(response.status_code, 404)



    def test_other_facility_result_cannot_be_verified(self):

        self.client.force_authenticate(self.admin_a)

        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_b.id]),

            {},

            format="json",

        )

        self.assertEqual(response.status_code, 404)

        self.result_b.refresh_from_db()

        self.assertIsNone(self.result_b.verified_by)



    def test_lab_staff_cannot_verify_results(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )

        self.assertEqual(response.status_code, 403)

        self.result_a.refresh_from_db()

        self.assertIsNone(self.result_a.verified_by)



    def test_user_without_facility_sees_no_orders_or_results(self):

        self.client.force_authenticate(self.lab_without_facility)



        orders = self.client.get(reverse("lab-order-list"))

        results = self.client.get(reverse("lab-result-list"))



        self.assertEqual(orders.status_code, 200)

        self.assertEqual(results.status_code, 200)

        self.assertEqual(orders.data, [])

        self.assertEqual(results.data, [])



    def test_sample_list_is_facility_scoped(self):

        sample_a = Sample.objects.create(

            order=self.order_a,

            collected_by=self.lab_a,

            collected_at=datetime.now(dt_timezone.utc),

            specimen_id="LAB-TEST-SAMPLE-A",

        )

        sample_b = Sample.objects.create(

            order=self.order_b,

            collected_by=self.lab_b,

            collected_at=datetime.now(dt_timezone.utc),

            specimen_id="LAB-TEST-SAMPLE-B",

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.get(reverse("sample-list"))



        self.assertEqual(response.status_code, 200)

        returned_ids = {item["id"] for item in response.data}

        self.assertIn(sample_a.id, returned_ids)

        self.assertNotIn(sample_b.id, returned_ids)



    def test_empty_result_cannot_be_verified_or_complete_order(self):

        self.result_a.result_data = {}

        self.result_a.save(update_fields=["result_data"])

        original_status = self.order_a.status



        self.client.force_authenticate(self.admin_a)

        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertIsNone(self.result_a.verified_by)

        self.assertEqual(self.order_a.status, original_status)



    def test_linked_cbc_order_rejects_generic_result_without_test_type(self):
        cbc_order = LabOrder.objects.create(
            patient=self.patient_a,
            encounter=self.encounter_a,
            ordered_by=self.doctor_a,
        )

        cbc_test = LabTest.objects.create(
            name="Complete Blood Count",
            code="CBC",
            category="Haematology",
            specimen_type="Blood",
            normal_range="",
            unit="",
            price="500.00",
        )

        LabOrderItem.objects.create(
            order=cbc_order,
            test=cbc_test,
        )

        serializer = LabResultSerializer(
            data={
                "order": cbc_order.id,
                "result_data": {
                    "result": "TEST-ONLY",
                    "comments": "TEST-ONLY",
                },
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn(
            "CBC/FBC parameter value",
            str(serializer.errors),
        )



    def _prepare_cbc_verification(self, result_data):

            cbc_test = LabTest.objects.create(

                name="Complete Blood Count",

                code="CBC",

                category="Haematology",

                specimen_type="Blood",

                normal_range="",

                unit="",

                price="500.00",

            )

            LabOrderItem.objects.create(

                order=self.order_a,

                test=cbc_test,

            )

            self.order_a.status = "processing"

            self.order_a.save(update_fields=["status"])

            self.result_a.result_data = result_data

            self.result_a.save(update_fields=["result_data"])

            self.client.force_authenticate(self.admin_a)



            return cbc_test



    def test_cbc_verification_blocked_without_required_parameters(self):

        self._prepare_cbc_verification({

            "test_type": "CBC",

            "HB": 12,

        })



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertIn("verification blocked", response.data["detail"].lower())

        self.order_a.refresh_from_db()

        self.result_a.refresh_from_db()

        self.assertEqual(self.order_a.status, "processing")

        self.assertIsNone(self.result_a.verified_by)



    def test_cbc_verification_rejects_missing_required_parameter(self):

        cbc_test = self._prepare_cbc_verification({

            "test_type": "CBC",

            "HB": 12,

        })

        LabTestParameter.objects.create(

            test=cbc_test,

            name="Hemoglobin",

            code="HB",

            required_for_verification=True,

        )

        LabTestParameter.objects.create(

            test=cbc_test,

            name="White Blood Cell Count",

            code="WBC",

            required_for_verification=True,

        )



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertIn(

            "White Blood Cell Count",

            response.data["missing_parameters"],

        )

        self.order_a.refresh_from_db()

        self.result_a.refresh_from_db()

        self.assertEqual(self.order_a.status, "processing")

        self.assertIsNone(self.result_a.verified_by)



    def test_cbc_verification_accepts_all_required_values_including_zero(self):

        cbc_test = self._prepare_cbc_verification({

            "test_type": "CBC",

            "HB": 0,

            "WBC": 5.2,

        })

        LabTestParameter.objects.create(

            test=cbc_test,

            name="Hemoglobin",

            code="HB",

            required_for_verification=True,

        )

        LabTestParameter.objects.create(

            test=cbc_test,

            name="White Blood Cell Count",

            code="WBC",

            required_for_verification=True,

        )



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertEqual(self.result_a.verified_by_id, self.admin_a.id)

        self.assertEqual(self.order_a.status, "completed")



    def test_cbc_verification_accepts_legacy_aliases(self):

        cbc_test = self._prepare_cbc_verification({

            "test_type": "CBC",

            "hemoglobin": 12,

            "wbc": 5.2,

        })

        LabTestParameter.objects.create(

            test=cbc_test,

            name="Hemoglobin",

            code="HB",

            required_for_verification=True,

        )

        LabTestParameter.objects.create(

            test=cbc_test,

            name="White Blood Cell Count",

            code="WBC",

            required_for_verification=True,

        )



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertEqual(self.result_a.verified_by_id, self.admin_a.id)

        self.assertEqual(self.order_a.status, "completed")



    def test_cbc_verification_blank_primary_key_does_not_hide_alias(self):

        cbc_test = self._prepare_cbc_verification({

            "test_type": "CBC",

            "HB": "   ",

            "hemoglobin": 12,

            "WBC": 5.2,

        })

        LabTestParameter.objects.create(

            test=cbc_test,

            name="Hemoglobin",

            code="HB",

            required_for_verification=True,

        )

        LabTestParameter.objects.create(

            test=cbc_test,

            name="White Blood Cell Count",

            code="WBC",

            required_for_verification=True,

        )



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertEqual(self.result_a.verified_by_id, self.admin_a.id)

        self.assertEqual(self.order_a.status, "completed")

    def _prepare_mixed_cbc_lipid_verification(self, result_data):

        cbc_test = self._prepare_cbc_verification(result_data)



        LabTestParameter.objects.create(

            test=cbc_test,

            name="Hemoglobin",

            code="HB",

            required_for_verification=True,

        )



        lipid_test = LabTest.objects.create(

            name="Lipid Profile",

            code="LIPID",

            category="Biochemistry",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="500.00",

        )

        LabOrderItem.objects.create(order=self.order_a, test=lipid_test)



        for name, code in (

            ("Total Cholesterol", "TOTAL_CHOLESTEROL"),

            ("Triglycerides", "TRIGLYCERIDES"),

            ("HDL Cholesterol", "HDL"),

            ("LDL Cholesterol", "LDL"),

        ):

            LabTestParameter.objects.create(

                test=lipid_test,

                name=name,

                code=code,

                required_for_verification=True,

            )



        return lipid_test



    def test_mixed_cbc_lipid_verification_rejects_missing_lipid_parameter(self):

        self._prepare_mixed_cbc_lipid_verification({

            "test_type": "CBC",

            "HB": 12,

            "TOTAL_CHOLESTEROL": 200,

            "TRIGLYCERIDES": 150,

            "HDL": 50,

        })



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertIn("LDL Cholesterol", response.data.get("missing_parameters", []))

        self.order_a.refresh_from_db()

        self.result_a.refresh_from_db()

        self.assertEqual(self.order_a.status, "processing")

        self.assertIsNone(self.result_a.verified_by)



    def test_mixed_cbc_lipid_verification_accepts_all_required_parameters(self):

        self._prepare_mixed_cbc_lipid_verification({

            "test_type": "CBC",

            "HB": 12,

            "TOTAL_CHOLESTEROL": 200,

            "TRIGLYCERIDES": 150,

            "HDL": 50,

            "LDL": 120,

        })



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertEqual(self.result_a.verified_by_id, self.admin_a.id)

        self.assertEqual(self.order_a.status, "completed")



    def test_cross_facility_result_creation_is_rejected(self):

        self.client.force_authenticate(self.lab_a)

        response = self.client.post(

            reverse("lab-result-list"),

            {

                "order": self.order_b.id,

                "result_data": {"result": "SHOULD-NOT-SAVE"},

            },

            format="json",

        )

        self.assertIn(response.status_code, (400, 403))

        self.assertFalse(

            LabResult.objects.filter(

                order=self.order_b,

                result_data={"result": "SHOULD-NOT-SAVE"},

            ).exists()

        )



    def test_new_order_rejects_inactive_catalogue_test(self):

        inactive_test = LabTest.objects.create(

            name="Inactive Order Creation Test",

            code="LAB-INACTIVE-CREATE-GUARD",

            category="General",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="100.00",

            is_active=False,

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.post(

            reverse("lab-order-list"),

            {

                "encounter": self.encounter_a.id,

                "items": [

                    {"test": inactive_test.id, "quantity": 1}

                ],

            },

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertFalse(

            LabOrder.objects.filter(

                encounter=self.encounter_a,

                items__test=inactive_test,

            ).exists()

        )



    def test_pending_order_rejects_inactive_replacement_without_deleting_items(self):

        original_item = LabOrderItem.objects.create(

            order=self.order_a,

            test=self.test_item,

        )

        inactive_test = LabTest.objects.create(

            name="Inactive Order Replacement Test",

            code="LAB-INACTIVE-REPLACE-GUARD",

            category="General",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="100.00",

            is_active=False,

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.patch(

            reverse("lab-order-detail", args=[self.order_a.id]),

            {

                "items": [

                    {"test": inactive_test.id, "quantity": 1}

                ]

            },

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertTrue(

            LabOrderItem.objects.filter(

                pk=original_item.pk,

                order=self.order_a,

                test=self.test_item,

            ).exists()

        )

        self.assertEqual(

            LabOrderItem.objects.filter(order=self.order_a).count(),

            1,

        )

    def test_pending_order_tests_can_be_amended(self):

        LabOrderItem.objects.create(

            order=self.order_a,

            test=self.test_item,

        )

        replacement_test = LabTest.objects.create(

            name="Pending Amendment Test",

            code="LAB-PENDING-AMENDMENT",

            category="General",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="150.00",

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.patch(

            reverse("lab-order-detail", args=[self.order_a.id]),

            {

                "items": [

                    {

                        "test": replacement_test.id,

                        "quantity": 1,

                    }

                ]

            },

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.assertEqual(

            list(

                LabOrderItem.objects.filter(order=self.order_a)

                .values_list("test_id", flat=True)

            ),

            [replacement_test.id],

        )



    def test_client_cannot_set_order_completed_directly(self):

        self.client.force_authenticate(self.lab_a)



        response = self.client.patch(

            reverse("lab-order-detail", args=[self.order_a.id]),

            {"status": "completed"},

            format="json",

        )



        self.assertEqual(response.status_code, 400)

        self.order_a.refresh_from_db()

        self.assertEqual(self.order_a.status, "pending")



    def test_processing_order_tests_cannot_be_replaced(self):

        LabOrderItem.objects.create(

            order=self.order_a,

            test=self.test_item,

        )

        self.order_a.status = "processing"

        self.order_a.save(update_fields=["status"])



        replacement_test = LabTest.objects.create(

            name="Replacement Test",

            code="LAB-REPLACEMENT-TEST",

            category="General",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="150.00",

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.patch(

            reverse("lab-order-detail", args=[self.order_a.id]),

            {

                "items": [

                    {

                        "test": replacement_test.id,

                        "quantity": 1,

                    }

                ]

            },

            format="json",

        )



        self.assertEqual(response.status_code, 400)

        self.assertTrue(

            LabOrderItem.objects.filter(

                order=self.order_a,

                test=self.test_item,

            ).exists()

        )



    def test_order_with_linked_result_cannot_be_deleted(self):

        self.client.force_authenticate(self.lab_a)



        response = self.client.delete(

            reverse("lab-order-detail", args=[self.order_a.id])

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertTrue(

            LabOrder.objects.filter(pk=self.order_a.id).exists()

        )

        self.assertTrue(

            LabResult.objects.filter(pk=self.result_a.id).exists()

        )





    def test_order_with_linked_sample_cannot_be_deleted(self):

        order = LabOrder.objects.create(

            patient=self.patient_a,

            encounter=self.encounter_a,

            ordered_by=self.doctor_a,

        )

        sample = Sample.objects.create(

            order=order,

            collected_by=self.lab_a,

            collected_at=datetime.now(dt_timezone.utc),

            specimen_id="LAB-DELETE-SAMPLE-TEST",

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.delete(

            reverse("lab-order-detail", args=[order.id])

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertTrue(LabOrder.objects.filter(pk=order.id).exists())

        self.assertTrue(Sample.objects.filter(pk=sample.id).exists())



    def test_non_pending_order_without_links_cannot_be_deleted(self):

        order = LabOrder.objects.create(

            patient=self.patient_a,

            encounter=self.encounter_a,

            ordered_by=self.doctor_a,

            status="processing",

        )



        self.client.force_authenticate(self.lab_a)

        response = self.client.delete(

            reverse("lab-order-detail", args=[order.id])

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertTrue(LabOrder.objects.filter(pk=order.id).exists())



    def test_pending_order_result_cannot_be_verified(self):

        self.client.force_authenticate(self.admin_a)



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertIsNone(self.result_a.verified_by)

        self.assertEqual(self.order_a.status, "pending")



    def test_processing_order_result_can_be_verified(self):

        self.order_a.status = "processing"

        self.order_a.save(update_fields=["status"])

        self.client.force_authenticate(self.admin_a)



        response = self.client.patch(

            reverse("lab-result-verify", args=[self.result_a.id]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        self.result_a.refresh_from_db()

        self.order_a.refresh_from_db()

        self.assertEqual(self.result_a.verified_by_id, self.admin_a.id)

        self.assertEqual(self.order_a.status, "completed")

    def _create_api_test_analyzer_parameter_mapping(self, parameter):
        from apps.laboratory.models import (
            LabAnalyzer,
            LabAnalyzerTestMapping,
            LabAnalyzerParameterMapping,
        )

        analyzer = LabAnalyzer.objects.create(
            facility=self.facility_a,
            name=f"API Range Analyzer {parameter.pk}",
            interface_type="manual",
            status="active",
            created_by=self.lab_a,
        )

        test_mapping = LabAnalyzerTestMapping.objects.create(
            analyzer=analyzer,
            test=parameter.test,
            analyzer_test_code=f"API-RANGE-TEST-{parameter.pk}",
        )

        return LabAnalyzerParameterMapping.objects.create(
            test_mapping=test_mapping,
            parameter=parameter,
            analyzer_parameter_code=f"API-RANGE-PARAM-{parameter.pk}",
            analyzer_parameter_name=parameter.name,
            analyzer_unit=parameter.unit,
        )


    def _create_api_test_analyzer_parameter_mapping(self, parameter):
        from apps.laboratory.models import (
            LabAnalyzer,
            LabAnalyzerTestMapping,
            LabAnalyzerParameterMapping,
        )

        analyzer = LabAnalyzer.objects.create(
            facility=self.facility_a,
            name=f"API Range Analyzer {parameter.pk}",
            interface_type="manual",
            status="active",
            created_by=self.lab_a,
        )

        test_mapping = LabAnalyzerTestMapping.objects.create(
            analyzer=analyzer,
            test=parameter.test,
            analyzer_test_code=f"API-RANGE-TEST-{parameter.pk}",
        )

        return LabAnalyzerParameterMapping.objects.create(
            test_mapping=test_mapping,
            parameter=parameter,
            analyzer_parameter_code=f"API-RANGE-PARAM-{parameter.pk}",
            analyzer_parameter_name=parameter.name,
            analyzer_unit=parameter.unit,
        )

    def _create_api_test_reference_range(self, approved=False):
        from apps.laboratory.models import LabReferenceRange, LabTestParameter

        test = LabTest.objects.create(
            name="API Reference Range Test",
            code="API-RANGE-TEST",
            category="Chemistry",
            specimen_type="Serum",
            price="100.00",
        )

        parameter = LabTestParameter.objects.create(
            test=test,
            name="API Test Analyte",
            code="API-ANALYTE",
            unit="mmol/L",
        )

        analyzer_parameter_mapping = (
            self._create_api_test_analyzer_parameter_mapping(parameter)
        )

        return LabReferenceRange.objects.create(
            parameter=parameter,
            facility=self.facility_a,
            analyzer_parameter_mapping=analyzer_parameter_mapping,
            sex="A",
            min_value="1",
            max_value="10",
            display_range="1-10 mmol/L",
            is_approved=approved,
        )


    def test_reference_range_api_lab_can_create_unapproved_draft(self):

        self.client.force_authenticate(self.lab_a)

        test = LabTest.objects.create(

            name="Draft API Test",

            code="DRAFT-API-TEST",

            category="Chemistry",

            specimen_type="Serum",

            price="100.00",

        )

        from apps.laboratory.models import LabTestParameter

        parameter = LabTestParameter.objects.create(

            test=test,

            name="Draft Analyte",

            code="DRAFT-ANALYTE",

            unit="mmol/L",

        )



        response = self.client.post(

            reverse("lab-reference-range-list"),

            {

                "parameter": parameter.pk,
                "analyzer_parameter_mapping": self._create_api_test_analyzer_parameter_mapping(parameter).pk,

                "sex": "A",

                "min_value": "1",

                "max_value": "10",

                "display_range": "1-10 mmol/L",
                "approved_by": self.admin_a.pk,
                "approved_at": "2026-01-01T00:00:00Z",

            },

            format="json",

        )



        self.assertEqual(response.status_code, 201, response.data)

        self.assertFalse(response.data["is_approved"])
        self.assertIsNone(response.data["approved_by"])
        self.assertIsNone(response.data["approved_at"])



    def test_reference_range_api_rejects_negative_minimum_age(self):
        self.client.force_authenticate(self.lab_a)
        test = LabTest.objects.create(
            name="Negative Minimum Age Test",
            code="NEG-MIN-AGE",
            category="Chemistry",
            specimen_type="Serum",
            price="100.00",
        )
        from apps.laboratory.models import LabTestParameter
        parameter = LabTestParameter.objects.create(
            test=test,
            name="Negative Minimum Age Analyte",
            code="NEG-MIN-AGE-PARAM",
            unit="mmol/L",
        )
        response = self.client.post(
            reverse("lab-reference-range-list"),
            {
                "parameter": parameter.pk,
                "analyzer_parameter_mapping": self._create_api_test_analyzer_parameter_mapping(parameter).pk,
                "sex": "A",
                "min_age_years": "-1",
                "max_age_years": "10",
                "min_value": "1",
                "max_value": "10",
                "display_range": "1-10 mmol/L",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("min_age_years", response.data)

    def test_reference_range_api_rejects_negative_maximum_age(self):
        self.client.force_authenticate(self.lab_a)
        test = LabTest.objects.create(
            name="Negative Maximum Age Test",
            code="NEG-MAX-AGE",
            category="Chemistry",
            specimen_type="Serum",
            price="100.00",
        )
        from apps.laboratory.models import LabTestParameter
        parameter = LabTestParameter.objects.create(
            test=test,
            name="Negative Maximum Age Analyte",
            code="NEG-MAX-AGE-PARAM",
            unit="mmol/L",
        )
        response = self.client.post(
            reverse("lab-reference-range-list"),
            {
                "parameter": parameter.pk,
                "analyzer_parameter_mapping": self._create_api_test_analyzer_parameter_mapping(parameter).pk,
                "sex": "A",
                "max_age_years": "-0.5",
                "min_value": "1",
                "max_value": "10",
                "display_range": "1-10 mmol/L",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("max_age_years", response.data)

    def test_reference_range_api_rejects_negative_age_on_update(self):
        reference_range = self._create_api_test_reference_range()
        self.client.force_authenticate(self.lab_a)
        response = self.client.patch(
            reverse("lab-reference-range-detail", args=[reference_range.pk]),
            {"min_age_years": "-1"},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("min_age_years", response.data)
        reference_range.refresh_from_db()
        self.assertIsNone(reference_range.min_age_years)

    def test_reference_range_approval_rejects_negative_age_draft(self):
        from decimal import Decimal
        from apps.laboratory.models import LabReferenceRange

        reference_range = self._create_api_test_reference_range()
        reference_range.min_age_years = Decimal("-1")
        reference_range.save(update_fields=["min_age_years"])

        self.client.force_authenticate(self.admin_a)
        response = self.client.post(
            reverse("lab-reference-range-approve", args=[reference_range.pk]),
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        reference_range.refresh_from_db()
        self.assertFalse(reference_range.is_approved)
    def test_reference_range_api_doctor_cannot_create_draft(self):

        self.client.force_authenticate(self.doctor_a)

        response = self.client.post(

            reverse("lab-reference-range-list"),

            {},

            format="json",

        )

        self.assertEqual(response.status_code, 403)



    def test_reference_range_approval_rejects_overlapping_same_sex_ages(self):

        from apps.laboratory.models import LabReferenceRange

        from decimal import Decimal



        existing = self._create_api_test_reference_range(approved=True)

        existing.min_age_years = Decimal("5")

        existing.max_age_years = Decimal("15")

        existing.save(update_fields=["min_age_years", "max_age_years"])



        candidate = LabReferenceRange.objects.create(

            parameter=existing.parameter,
            facility=existing.facility,
            analyzer_parameter_mapping=existing.analyzer_parameter_mapping,

            sex=existing.sex,

            min_age_years=Decimal("10"),

            max_age_years=Decimal("20"),

            min_value="2",

            max_value="8",

            display_range="2-8 mmol/L",

            is_approved=False,

        )



        self.client.force_authenticate(self.admin_a)

        response = self.client.post(

            reverse("lab-reference-range-approve", args=[candidate.pk]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        candidate.refresh_from_db()

        self.assertFalse(candidate.is_approved)



    def test_reference_range_approval_allows_nonoverlapping_age_bands(self):

        from apps.laboratory.models import LabReferenceRange

        from decimal import Decimal



        existing = self._create_api_test_reference_range(approved=True)

        existing.min_age_years = Decimal("0")

        existing.max_age_years = Decimal("10")

        existing.save(update_fields=["min_age_years", "max_age_years"])



        candidate = LabReferenceRange.objects.create(

            parameter=existing.parameter,
            facility=existing.facility,
            analyzer_parameter_mapping=existing.analyzer_parameter_mapping,

            sex=existing.sex,

            min_age_years=Decimal("10.01"),

            max_age_years=Decimal("20"),

            min_value="2",

            max_value="8",

            display_range="2-8 mmol/L",

            is_approved=False,

        )



        self.client.force_authenticate(self.admin_a)

        response = self.client.post(

            reverse("lab-reference-range-approve", args=[candidate.pk]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        candidate.refresh_from_db()

        self.assertTrue(candidate.is_approved)



    def test_reference_range_approval_allows_sex_specific_fallback_overlap(self):

        from apps.laboratory.models import LabReferenceRange

        from decimal import Decimal



        existing = self._create_api_test_reference_range(approved=True)

        existing.min_age_years = Decimal("0")

        existing.max_age_years = Decimal("20")

        existing.save(update_fields=["min_age_years", "max_age_years"])



        candidate = LabReferenceRange.objects.create(

            parameter=existing.parameter,
            facility=existing.facility,
            analyzer_parameter_mapping=existing.analyzer_parameter_mapping,

            sex="M",

            min_age_years=Decimal("5"),

            max_age_years=Decimal("15"),

            min_value="2",

            max_value="8",

            display_range="2-8 mmol/L",

            is_approved=False,

        )



        self.client.force_authenticate(self.admin_a)

        response = self.client.post(

            reverse("lab-reference-range-approve", args=[candidate.pk]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        candidate.refresh_from_db()

        self.assertTrue(candidate.is_approved)



    def test_reference_range_approval_rejects_missing_limits(self):

        reference_range = self._create_api_test_reference_range()

        reference_range.min_value = None

        reference_range.max_value = None

        reference_range.display_range = ""

        reference_range.save(update_fields=["min_value", "max_value", "display_range"])



        self.client.force_authenticate(self.admin_a)

        response = self.client.post(

            reverse("lab-reference-range-approve", args=[reference_range.pk]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        reference_range.refresh_from_db()

        self.assertFalse(reference_range.is_approved)



    def test_reference_range_approval_rejects_reversed_numeric_limits(self):

        from decimal import Decimal



        reference_range = self._create_api_test_reference_range()

        reference_range.min_value = Decimal("10")

        reference_range.max_value = Decimal("1")

        reference_range.display_range = "10-1 mmol/L"

        reference_range.save(update_fields=["min_value", "max_value", "display_range"])



        self.client.force_authenticate(self.admin_a)

        response = self.client.post(

            reverse("lab-reference-range-approve", args=[reference_range.pk]),

            {},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        reference_range.refresh_from_db()

        self.assertFalse(reference_range.is_approved)



    def test_reference_range_api_only_admin_can_approve(self):

        reference_range = self._create_api_test_reference_range()

        url = reverse(

            "lab-reference-range-approve",

            args=[reference_range.pk],

        )



        self.client.force_authenticate(self.lab_a)

        lab_response = self.client.post(url, {}, format="json")

        self.assertEqual(lab_response.status_code, 403)



        self.client.force_authenticate(self.admin_a)

        admin_response = self.client.post(url, {}, format="json")

        self.assertEqual(admin_response.status_code, 200, admin_response.data)

        reference_range.refresh_from_db()

        self.assertTrue(reference_range.is_approved)



    def test_reference_range_api_editing_approved_range_revokes_approval(self):

        reference_range = self._create_api_test_reference_range(approved=True)

        self.client.force_authenticate(self.lab_a)



        response = self.client.patch(

            reverse("lab-reference-range-detail", args=[reference_range.pk]),

            {"min_value": "2"},

            format="json",

        )



        self.assertEqual(response.status_code, 200, response.data)

        reference_range.refresh_from_db()

        self.assertFalse(reference_range.is_approved)



    def test_reference_range_api_approved_range_cannot_be_deleted(self):

        reference_range = self._create_api_test_reference_range(approved=True)

        self.client.force_authenticate(self.lab_a)



        response = self.client.delete(

            reverse("lab-reference-range-detail", args=[reference_range.pk])

        )



        self.assertEqual(response.status_code, 400)

        self.assertTrue(

            type(reference_range).objects.filter(pk=reference_range.pk).exists()

        )



    def test_reference_range_api_deactivation_requires_admin_for_approved_range(self):
        reference_range = self._create_api_test_reference_range(approved=True)
        url = reverse(
            "lab-reference-range-deactivate",
            args=[reference_range.pk],
        )

        self.client.force_authenticate(self.lab_a)
        lab_response = self.client.post(url, {}, format="json")
        self.assertEqual(lab_response.status_code, 403, lab_response.data)

        reference_range.refresh_from_db()
        self.assertTrue(reference_range.is_active)
        self.assertTrue(reference_range.is_approved)

        self.client.force_authenticate(self.admin_a)
        admin_response = self.client.post(url, {}, format="json")
        self.assertEqual(admin_response.status_code, 200, admin_response.data)

        reference_range.refresh_from_db()
        self.assertFalse(reference_range.is_active)
        self.assertTrue(reference_range.is_approved)
        self.assertTrue(
            type(reference_range).objects.filter(pk=reference_range.pk).exists()
        )


    def test_catalogue_writes_are_restricted_to_laboratory_staff(self):
        list_url = reverse("lab-test-list")

        # Doctors and administrators may read the shared catalogue.
        for user in (self.doctor_a, self.admin_a):
            self.client.force_authenticate(user)
            listing = self.client.get(list_url)
            self.assertEqual(listing.status_code, 200, listing.data)

            create_response = self.client.post(
                list_url,
                {
                    "name": "Permission Regression Test",
                    "code": f"PERM-REG-{user.role.upper()}",
                    "category": "Chemistry",
                    "specimen_type": "Serum",
                    "normal_range": "",
                    "unit": "",
                    "price": "100.00",
                },
                format="json",
            )
            self.assertEqual(create_response.status_code, 403)

        test = LabTest.objects.create(
            name="Protected Catalogue Entry",
            code="PERM-REG-PROTECTED",
            category="Chemistry",
            specimen_type="Serum",
            price="100.00",
        )
        detail_url = reverse("lab-test-detail", args=[test.pk])

        for user in (self.doctor_a, self.admin_a):
            self.client.force_authenticate(user)

            update_response = self.client.patch(
                detail_url,
                {"name": "Unauthorized Rename"},
                format="json",
            )
            self.assertEqual(update_response.status_code, 403)

            deactivate_response = self.client.delete(detail_url)
            self.assertEqual(deactivate_response.status_code, 403)

        test.refresh_from_db()
        self.assertEqual(test.name, "Protected Catalogue Entry")
        self.assertTrue(test.is_active)
    def test_lab_test_delete_deactivates_instead_of_removing_record(self):

        test = LabTest.objects.create(

            name="Retirement API Test",

            code="RETIRE-API-TEST",

            category="Chemistry",

            specimen_type="Serum",

            price="100.00",

        )

        self.client.force_authenticate(self.lab_a)



        response = self.client.delete(

            reverse("lab-test-detail", args=[test.pk])

        )



        self.assertEqual(response.status_code, 200, response.data)

        test.refresh_from_db()

        self.assertFalse(test.is_active)

        self.assertTrue(LabTest.objects.filter(pk=test.pk).exists())



        listing = self.client.get(reverse("lab-test-list"))

        self.assertEqual(listing.status_code, 200)

        returned_ids = {item["id"] for item in listing.data}

        self.assertNotIn(test.pk, returned_ids)





    def test_catalogue_api_rejects_negative_legacy_price(self):

        self.client.force_authenticate(self.lab_a)



        response = self.client.post(

            reverse("lab-test-list"),

            {

                "name": "Negative Price Regression Test",

                "code": "NEG-PRICE-REGRESSION",

                "category": "Chemistry",

                "specimen_type": "Serum",

                "normal_range": "",

                "unit": "",

                "price": "-1.00",

            },

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        self.assertFalse(

            LabTest.objects.filter(code="NEG-PRICE-REGRESSION").exists()

        )



    def test_retired_catalogue_test_cannot_be_reactivated_by_patch(self):

        test = LabTest.objects.create(

            name="Retired Reactivation Regression Test",

            code="RETIRED-REACTIVATION-REGRESSION",

            category="Chemistry",

            specimen_type="Serum",

            price="100.00",

            is_active=False,

        )

        self.client.force_authenticate(self.lab_a)



        response = self.client.patch(

            reverse("lab-test-detail", args=[test.pk]),

            {"is_active": True},

            format="json",

        )



        self.assertEqual(response.status_code, 400, response.data)

        test.refresh_from_db()

        self.assertFalse(test.is_active)



    # ----------------------------------------------------------

    # PAYER-SPECIFIC LABORATORY TARIFF API TESTS

    # ----------------------------------------------------------



    def _tariff_payload(self, **overrides):

        payload = {

            "test": self.test_item.pk,

            "payer_category": "sha_standard",

            "payer_name": "Tariff API Test Payer",

            "price": "250.00",

            "effective_from": date.today().isoformat(),

            "effective_to": None,

            "is_active": True,

        }

        payload.update(overrides)

        return payload



    def _create_test_tariff(self, facility=None, user=None, **overrides):

        from apps.laboratory.models import LabTestTariff



        facility = facility or self.facility_a

        user = user or self.lab_a



        values = {

            "facility": facility,

            "test": self.test_item,

            "payer_category": "sha_standard",

            "payer_name": "Tariff API Test Payer",

            "price": "250.00",

            "effective_from": date.today(),

            "is_active": True,

            "created_by": user,

            "updated_by": user,

        }

        values.update(overrides)

        return LabTestTariff.objects.create(**values)



    def test_tariff_api_query_filters_and_search(self):

        standard = self._create_test_tariff(

            payer_category="sha_standard",

            payer_name="Needle Standard Payer",

        )

        comprehensive = self._create_test_tariff(

            payer_category="sha_comprehensive",

            payer_name="Needle Comprehensive Payer",

        )

        inactive = self._create_test_tariff(

            payer_category="sha_standard",

            payer_name="Inactive Needle Payer",

            is_active=False,

        )

        corporate = self._create_test_tariff(

            payer_category="corporate",

            payer_name="Corporate Filter Payer",

        )



        self.client.force_authenticate(user=self.doctor_a)

        endpoint = "/api/v1/laboratory/tariffs/"



        def get_results(query=""):

            response = self.client.get(endpoint + query)

            self.assertEqual(response.status_code, 200, response.data)

            data = response.data

            return data.get("results", data) if isinstance(data, dict) else data



        # Exact payer-category filtering.

        rows = get_results("?payer_category=sha_standard")

        self.assertEqual(

            {row["id"] for row in rows},

            {standard.pk, inactive.pk},

        )



        # Exact payer-name filtering.

        rows = get_results("?payer_name=Needle%20Standard%20Payer")

        self.assertEqual({row["id"] for row in rows}, {standard.pk})



        # Boolean filtering must distinguish inactive tariffs.

        rows = get_results("?is_active=false")

        self.assertEqual({row["id"] for row in rows}, {inactive.pk})



        # Search should match payer names.

        rows = get_results("?search=Needle")

        self.assertEqual(

            {row["id"] for row in rows},

            {standard.pk, comprehensive.pk, inactive.pk},

        )



        # Multiple query parameters should narrow the same queryset.

        rows = get_results(

            "?payer_category=sha_standard"

            "&payer_name=Needle%20Standard%20Payer"

            "&is_active=true"

        )

        self.assertEqual({row["id"] for row in rows}, {standard.pk})



    def test_tariff_api_facility_isolation(self):

        self._create_test_tariff(

            facility=self.facility_a,

            user=self.lab_a,

            payer_name="Facility A payer",

        )

        foreign = self._create_test_tariff(

            facility=self.facility_b,

            user=self.lab_b,

            payer_name="Facility B payer",

        )



        self.client.force_authenticate(user=self.doctor_a)

        response = self.client.get("/api/v1/laboratory/tariffs/")



        self.assertEqual(response.status_code, 200)

        results = (

            response.data.get("results", response.data)

            if isinstance(response.data, dict)

            else response.data

        )

        returned_ids = {row["id"] for row in results}

        self.assertIn(

            self._get_facility_a_tariff_id(),

            returned_ids,

        )

        self.assertNotIn(foreign.pk, returned_ids)



    def _get_facility_a_tariff_id(self):

        from apps.laboratory.models import LabTestTariff



        return LabTestTariff.objects.get(

            facility=self.facility_a,

            payer_name="Facility A payer",

        ).pk



    def test_tariff_api_finance_can_read_tariffs(self):
        tariff = self._create_test_tariff()

        self.client.force_authenticate(user=self.finance_a)
        listing = self.client.get("/api/v1/laboratory/tariffs/")
        detail = self.client.get(
            f"/api/v1/laboratory/tariffs/{tariff.pk}/"
        )

        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["id"], tariff.pk)

    def test_tariff_api_doctor_can_read_but_cannot_create(self):

        self._create_test_tariff()



        self.client.force_authenticate(user=self.doctor_a)

        listing = self.client.get("/api/v1/laboratory/tariffs/")

        creation = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(payer_name="Doctor-created payer"),

            format="json",

        )



        self.assertEqual(listing.status_code, 200)

        self.assertEqual(creation.status_code, 403)



    def test_tariff_api_lab_cannot_create(self):

        from apps.laboratory.models import LabTestTariff



        self.client.force_authenticate(user=self.lab_a)

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(payer_name="Lab-created payer"),

            format="json",

        )



        self.assertEqual(response.status_code, 403, response.data)

        self.assertFalse(

            LabTestTariff.objects.filter(

                facility=self.facility_a,

                payer_name="Lab-created payer",

            ).exists()

        )



    def test_tariff_api_finance_can_create_with_server_assigned_audit_fields(self):

        from apps.laboratory.models import LabTestTariff



        self.client.force_authenticate(user=self.finance_a)

        payload = self._tariff_payload(

            facility=self.facility_b.pk,

            created_by=self.lab_b.pk,

            updated_by=self.lab_b.pk,

        )

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            payload,

            format="json",

        )



        self.assertEqual(response.status_code, 201, response.data)

        tariff = LabTestTariff.objects.get(pk=response.data["id"])

        self.assertEqual(tariff.facility_id, self.facility_a.pk)

        self.assertEqual(tariff.created_by_id, self.finance_a.pk)

        self.assertEqual(tariff.updated_by_id, self.finance_a.pk)



    def test_tariff_api_rejects_negative_price(self):

        self.client.force_authenticate(user=self.finance_a)

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(price="-1.00"),

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)



    def test_tariff_api_rejects_end_date_before_start_date(self):

        self.client.force_authenticate(user=self.finance_a)

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(

                effective_from="2026-10-20",

                effective_to="2026-10-19",

            ),

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)



    def test_tariff_api_rejects_duplicate_active_tariff(self):

        self._create_test_tariff()



        self.client.force_authenticate(user=self.finance_a)

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(),

            format="json",

        )

        self.assertEqual(response.status_code, 400, response.data)



    def test_tariff_api_allows_sequential_active_tariffs(self):

        self._create_test_tariff(

            payer_name="Sequential Period Test",

            effective_from=date(2026, 10, 1),

            effective_to=date(2026, 10, 31),

        )

        self.client.force_authenticate(user=self.finance_a)



        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(

                payer_name="Sequential Period Test",

                effective_from="2026-11-01",

                effective_to=None,

            ),

            format="json",

        )



        self.assertEqual(response.status_code, 201, response.data)



    def test_tariff_api_allows_replacement_after_deactivation(self):

        existing = self._create_test_tariff(

            payer_name="Inactive Replacement Test",

        )

        existing.is_active = False

        existing.save(update_fields=["is_active"])



        self.client.force_authenticate(user=self.finance_a)

        response = self.client.post(

            "/api/v1/laboratory/tariffs/",

            self._tariff_payload(

                payer_name="Inactive Replacement Test",

            ),

            format="json",

        )



        self.assertEqual(response.status_code, 201, response.data)



    def test_tariff_api_update_excludes_self_but_rejects_overlap(self):

        from apps.laboratory.models import LabTestTariff



        first = self._create_test_tariff(

            payer_name="Update Overlap Test",

            effective_from=date(2026, 10, 1),

            effective_to=date(2026, 10, 31),

        )

        second = self._create_test_tariff(

            payer_name="Update Overlap Test",

            effective_from=date(2026, 11, 1),

            effective_to=None,

        )

        self.client.force_authenticate(user=self.finance_a)



        # A price-only edit must not conflict with the same tariff.

        price_response = self.client.patch(

            f"/api/v1/laboratory/tariffs/{first.pk}/",

            {"price": "275.00"},

            format="json",

        )

        self.assertEqual(price_response.status_code, 200, price_response.data)



        # Extending the first period into the second must be rejected.

        overlap_response = self.client.patch(

            f"/api/v1/laboratory/tariffs/{first.pk}/",

            {"effective_to": "2026-11-15"},

            format="json",

        )

        self.assertEqual(overlap_response.status_code, 400, overlap_response.data)



        first.refresh_from_db()

        second.refresh_from_db()

        self.assertEqual(str(first.price), "275.00")

        self.assertEqual(first.effective_to, date(2026, 10, 31))

        self.assertTrue(second.is_active)



    def test_tariff_api_lab_and_doctor_cannot_update_but_finance_can(self):

        tariff = self._create_test_tariff()



        for user in (self.lab_a, self.doctor_a):

            self.client.force_authenticate(user=user)

            response = self.client.patch(

                f"/api/v1/laboratory/tariffs/{tariff.pk}/",

                {"price": "300.00"},

                format="json",

            )

            self.assertEqual(response.status_code, 403, response.data)



        tariff.refresh_from_db()

        self.assertEqual(str(tariff.price), "250.00")



        self.client.force_authenticate(user=self.finance_a)

        response = self.client.patch(

            f"/api/v1/laboratory/tariffs/{tariff.pk}/",

            {"price": "300.00"},

            format="json",

        )

        self.assertEqual(response.status_code, 200, response.data)



        tariff.refresh_from_db()

        self.assertEqual(str(tariff.price), "300.00")

        self.assertEqual(tariff.updated_by_id, self.finance_a.pk)



    def test_tariff_api_delete_soft_deactivates_and_retains_record(self):

        from apps.laboratory.models import LabTestTariff



        tariff = self._create_test_tariff()



        self.client.force_authenticate(user=self.finance_a)

        response = self.client.delete(

            f"/api/v1/laboratory/tariffs/{tariff.pk}/"

        )



        self.assertEqual(response.status_code, 200, response.data)

        tariff.refresh_from_db()

        self.assertFalse(tariff.is_active)

        self.assertEqual(tariff.updated_by_id, self.finance_a.pk)

        self.assertTrue(

            LabTestTariff.objects.filter(pk=tariff.pk).exists()

        )



    def test_tariff_database_rejects_negative_price(self):

        from django.db import IntegrityError, transaction



        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self._create_test_tariff(price="-1.00")

    def test_tariff_database_rejects_invalid_effective_dates(self):

        from datetime import timedelta

        from django.db import IntegrityError, transaction



        today = date.today()



        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self._create_test_tariff(

                    payer_name="Invalid Dates DB Test",

                    effective_from=today,

                    effective_to=today - timedelta(days=1),

                )



    def test_tariff_database_rejects_duplicate_active_tariff(self):

        from django.db import IntegrityError, transaction



        self._create_test_tariff(payer_name="Duplicate Active DB Test")



        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self._create_test_tariff(

                    payer_name="Duplicate Active DB Test",

                )



    def test_tariff_database_rejects_overlapping_active_periods(self):

        from django.db import IntegrityError, transaction



        self._create_test_tariff(

            payer_name="Overlap DB Regression Test",

            effective_from=date(2026, 10, 1),

            effective_to=date(2026, 10, 31),

        )



        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                self._create_test_tariff(

                    payer_name="Overlap DB Regression Test",

                    effective_from=date(2026, 10, 31),

                    effective_to=date(2026, 11, 30),

                )



    def test_tariff_database_allows_overlap_when_old_tariff_inactive(self):

        old = self._create_test_tariff(

            payer_name="Inactive Overlap DB Test",

            effective_from=date(2026, 10, 1),

            effective_to=date(2026, 10, 31),

            is_active=False,

        )



        replacement = self._create_test_tariff(

            payer_name="Inactive Overlap DB Test",

            effective_from=date(2026, 10, 15),

            effective_to=date(2026, 11, 15),

        )



        self.assertFalse(old.is_active)

        self.assertTrue(replacement.is_active)



class LabReferenceRangeSafetyTests(APITestCase):

    """Only approved reference ranges may be used for interpretation."""



    @classmethod

    def setUpTestData(cls):

        from datetime import date, timedelta



        from apps.laboratory.models import (

            LabReferenceRange,

            LabTestParameter,

        )



        cls.facility = Facility.objects.create(

            name="Reference Range Test Facility",

            facility_code="LAB-RANGE-TEST",

            type="hospital",

        )

        cls.doctor = User.objects.create_user(

            email="staff-test-91@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility,

        )

        today = date.today()

        cls.patient = Patient.objects.create(

            first_name="Range",

            last_name="Test",

            date_of_birth=today - timedelta(days=365 * 30),

            gender="M",

            national_id="LAB-RANGE-TEST-001",

            created_by=cls.doctor,

        )

        cls.test = LabTest.objects.create(

            name="Range Safety Test",

            code="LAB-RANGE-SAFETY",

            category="General",

            specimen_type="Blood",

            price="100.00",

        )

        cls.parameter = LabTestParameter.objects.create(

            test=cls.test,

            name="Test Parameter",

            code="TEST_PARAM",

            unit="units",

            active=True,

        )

        from apps.clinical.models import Encounter



        cls.encounter = Encounter.objects.create(
            patient=cls.patient,
            visit_number="LAB-RANGE-TEST-VISIT",
            doctor=cls.doctor,
            facility=cls.facility,
            created_by=cls.doctor,
        )

        cls.order = LabOrder.objects.create(

            patient=cls.patient,

            encounter=cls.encounter,

            ordered_by=cls.doctor,

        )

        LabOrderItem.objects.create(

            order=cls.order,

            test=cls.test,

        )

        cls.result = LabResult.objects.create(

            order=cls.order,

            result_data={"TEST_PARAM": "5"},

        )



        cls.unapproved_range = LabReferenceRange.objects.create(

            parameter=cls.parameter,
            facility=cls.facility,

            sex="M",

            min_age_years=18,

            max_age_years=150,

            min_value="10",

            max_value="20",

            display_range="10-20 TEST ONLY",

            unit="units",

            notes="Test-only unapproved range",

            is_approved=False,

        )

        cls.approved_range = LabReferenceRange.objects.create(

            parameter=cls.parameter,
            facility=cls.facility,

            sex="M",

            min_age_years=18,

            max_age_years=150,

            min_value="1",

            max_value="9",

            display_range="1-9 TEST ONLY",

            unit="units",

            notes="Test-only approved range",

            is_approved=True,

        )



    def test_provisional_limit_is_display_only_when_approved_range_exists(self):

        from apps.laboratory.models import LabReferenceRange

        from apps.laboratory.serializers import LabTestParameterSerializer



        LabReferenceRange.objects.filter(

            pk=self.unapproved_range.pk

        ).update(

            notes="PROVISIONAL_DISPLAY_ONLY: test-only display"

        )



        data = LabTestParameterSerializer(

            self.parameter,

            context={"patient": self.patient, "facility_id": self.facility.pk},

        ).data



        self.assertEqual(

            data["reference_range"]["display_range"],

            "1-9 TEST ONLY",

        )

        self.assertIsNotNone(data["provisional_decision_limit"])

        self.assertEqual(

            data["provisional_decision_limit"]["display_range"],

            "10-20 TEST ONLY",

        )

        self.assertIn(

            "PROVISIONAL",

            data["provisional_decision_limit"]["label"],

        )



    def test_provisional_limit_never_creates_a_clinical_flag(self):

        from apps.laboratory.models import LabReferenceRange

        from apps.laboratory.serializers import (

            LabTestParameterSerializer,

            LabResultSerializer,

        )



        LabReferenceRange.objects.filter(

            pk=self.approved_range.pk

        ).update(is_approved=False)



        LabReferenceRange.objects.filter(

            pk=self.unapproved_range.pk

        ).update(

            notes="PROVISIONAL_DISPLAY_ONLY: test-only display"

        )



        parameter_data = LabTestParameterSerializer(

            self.parameter,

            context={"patient": self.patient, "facility_id": self.facility.pk},

        ).data



        self.assertIsNone(parameter_data["reference_range"])

        self.assertIsNotNone(parameter_data["provisional_decision_limit"])



        serializer = LabResultSerializer(self.result)

        reference_range = serializer._get_reference_range(

            self.parameter,

            self.patient,

            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )



        self.assertIsNone(reference_range)

        self.assertEqual(

            serializer._calculate_flag("15", reference_range),

            "-",

        )



    def test_lipid_unapproved_provisional_limit_does_not_create_clinical_flag(self):

        from apps.laboratory.models import LabReferenceRange, LabTestParameter

        from apps.laboratory.serializers import LabResultSerializer



        lipid_test = LabTest.objects.create(

            name="Lipid Profile Provisional Flag Test",

            code="LIPID",

            category="Biochemistry",

            specimen_type="Blood",

            price="100.00",

        )

        lipid_parameter = LabTestParameter.objects.create(

            test=lipid_test,

            name="Total Cholesterol",

            code="TOTAL_CHOLESTEROL",

            unit="mg/dL",

            active=True,

        )

        LabOrderItem.objects.create(order=self.order, test=lipid_test)

        LabReferenceRange.objects.create(

            parameter=lipid_parameter,
            facility=self.facility,

            sex="M",

            min_age_years=18,

            max_age_years=150,

            min_value="0",

            max_value="199",

            display_range="Below 200 mg/dL",

            unit="mg/dL",

            notes="PROVISIONAL_DISPLAY_ONLY: test-only decision limit",

            is_approved=False,

        )



        self.result.result_data = {

            "TEST_PARAM": "5",

            "TOTAL_CHOLESTEROL": "210",

        }

        self.result.save(update_fields=["result_data"])



        serializer = LabResultSerializer(self.result)

        lipid_result = next(

            item

            for item in serializer.get_parameter_results(self.result)

            if item["code"] == "TOTAL_CHOLESTEROL"

        )



        self.assertIsNone(lipid_result["normal_range"])

        self.assertIsNotNone(lipid_result["provisional_decision_limit"])

        self.assertEqual(lipid_result["flag"], "-")
        self.assertEqual(lipid_result["provisional_flag"], "HIGH")

    def test_provisional_numeric_flag_is_generic_and_keeps_clinical_flag_separate(self):
        from apps.laboratory.serializers import LabResultSerializer

        serializer = LabResultSerializer(self.result)
        provisional_limit = {"min_value": "3", "max_value": "9"}

        cases = [
            ("2", "LOW"),
            ("5", "NORMAL"),
            ("10", "HIGH"),
            ("NaN", "-"),
            ("Infinity", "-"),
            ("not numeric", "-"),
            ("", "-"),
        ]

        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(
                    serializer._calculate_provisional_numeric_flag(
                        value, provisional_limit
                    ),
                    expected,
                )

        self.assertEqual(
            serializer._calculate_provisional_numeric_flag("5", None),
            "-",
        )

    def test_unapproved_range_is_not_selected_for_parameter_serializer(self):

        from apps.laboratory.serializers import LabTestParameterSerializer



        data = LabTestParameterSerializer(

            self.parameter,

            context={"patient": self.patient, "facility_id": self.facility.pk},

        ).data



        self.assertEqual(data["reference_range"], {

            "display_range": "1-9 TEST ONLY",

            "min_value": "1.0000",

            "max_value": "9.0000",

            "unit": "units",

        })



    def test_unapproved_range_alone_is_not_selected(self):

        from apps.laboratory.models import LabReferenceRange

        from apps.laboratory.serializers import LabTestParameterSerializer



        LabReferenceRange.objects.filter(

            pk=self.approved_range.pk

        ).update(is_approved=False)



        data = LabTestParameterSerializer(

            self.parameter,

            context={"patient": self.patient, "facility_id": self.facility.pk},

        ).data



        self.assertIsNone(data["reference_range"])



    def test_unapproved_range_does_not_create_clinical_flag(self):

        from apps.laboratory.models import LabReferenceRange

        from apps.laboratory.serializers import LabResultSerializer



        LabReferenceRange.objects.filter(

            pk=self.approved_range.pk

        ).update(is_approved=False)



        serializer = LabResultSerializer(self.result)

        reference_range = serializer._get_reference_range(

            self.parameter,

            self.patient,

            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )



        self.assertIsNone(reference_range)

        self.assertEqual(

            serializer._calculate_flag("5", reference_range),

            "-",

        )



    def test_lipid_provisional_decision_categories(self):

        from apps.laboratory.serializers import LabResultSerializer



        serializer = LabResultSerializer(self.result)

        cases = [

            ("210", "TOTAL_CHOLESTEROL", "F", "BORDERLINE HIGH"),

            ("170", "TRIGLYCERIDES", "F", "BORDERLINE HIGH"),

            ("55", "HDL", "F", "BELOW FAVORABLE"),

            ("35", "HDL", "F", "LOW"),

            ("65", "HDL", "F", "FAVORABLE"),

            ("98", "LDL", "F", "OPTIMAL"),

            ("130", "LDL", "F", "BORDERLINE HIGH"),

            ("510", "TRIGLYCERIDES", "F", "VERY HIGH"),

        ]



        for value, code, gender, expected in cases:

            with self.subTest(value=value, code=code, gender=gender):

                self.assertEqual(

                    serializer._calculate_lipid_decision_flag(

                        value,

                        code,

                        gender,

                    ),

                    expected,

                )



    def test_lipid_decision_category_does_not_replace_generic_flag_logic(self):

        from apps.laboratory.serializers import LabResultSerializer



        serializer = LabResultSerializer(self.result)

        self.assertIsNone(

            serializer._calculate_lipid_decision_flag(

                "210",

                "UNRELATED_TEST",

                "F",

            )

        )

        self.assertIsNone(

            serializer._calculate_lipid_decision_flag(

                "",

                "TOTAL_CHOLESTEROL",

                "F",

            )

        )



    def test_non_finite_values_never_receive_numeric_reference_flags(self):

        from apps.laboratory.serializers import LabResultSerializer



        serializer = LabResultSerializer(self.result)

        reference_range = self.approved_range

        reference_range.refresh_from_db()



        for value in ("NaN", "Infinity", "-Infinity"):

            with self.subTest(value=value):

                self.assertEqual(

                    serializer._calculate_flag(value, reference_range),

                    "-",

                )



        for value, expected in (

            ("0", "LOW"),

            ("5", "NORMAL"),

            ("25", "HIGH"),

        ):

            with self.subTest(value=value):

                self.assertEqual(

                    serializer._calculate_flag(value, reference_range),

                    expected,

                )



    def test_fractional_age_range_matches_in_both_serializers(self):

        from datetime import date, timedelta



        from apps.laboratory.models import (

            LabReferenceRange,

            LabTestParameter,

        )

        from apps.laboratory.serializers import (

            LabResultSerializer,

            LabTestParameterSerializer,

        )



        # Roughly 30.5 years old: completed-year matching would still say 30.

        patient = self.patient

        patient.date_of_birth = date.today() - timedelta(

            days=(30 * 365) + 180

        )

        patient.save(update_fields=["date_of_birth"])



        parameter = LabTestParameter.objects.create(

            test=self.test,

            name="Fractional Age Test Parameter",

            code="AGE_BOUNDARY_TEST",

            unit="test units",

            active=True,

        )



        lower_range = LabReferenceRange.objects.create(

            parameter=parameter,
            facility=self.facility,

            sex="M",

            min_age_years="30.00",

            max_age_years="30.25",

            min_value="1",

            max_value="9",

            display_range="LOWER AGE BAND TEST ONLY",

            unit="test units",

            notes="Regression-test-only age band",

            is_approved=True,

        )

        expected_range = LabReferenceRange.objects.create(

            parameter=parameter,
            facility=self.facility,

            sex="M",

            min_age_years="30.25",

            max_age_years="31.00",

            min_value="10",

            max_value="20",

            display_range="FRACTIONAL AGE BAND TEST ONLY",

            unit="test units",

            notes="Regression-test-only age band",

            is_approved=True,

        )



        parameter_data = LabTestParameterSerializer(

            parameter,

            context={"patient": patient, "facility_id": self.facility.pk},

        ).data



        result_serializer = LabResultSerializer(self.result)

        result_range = result_serializer._get_reference_range(

            parameter,

            patient,

            facility_id=self.facility.pk,
            result_unit=parameter.unit,
        )



        self.assertNotEqual(lower_range.pk, expected_range.pk)

        self.assertEqual(

            parameter_data["reference_range"]["display_range"],

            "FRACTIONAL AGE BAND TEST ONLY",

        )

        self.assertEqual(result_range.pk, expected_range.pk)





    def test_approved_range_is_used_for_result_interpretation(self):

        from apps.laboratory.serializers import LabResultSerializer



        serializer = LabResultSerializer(self.result)

        reference_range = serializer._get_reference_range(

            self.parameter,

            self.patient,

            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )



        self.assertIsNotNone(reference_range)

        self.assertEqual(reference_range.pk, self.approved_range.pk)

        self.assertEqual(

            serializer._calculate_flag("5", reference_range),

            "NORMAL",

        )









    def test_inactive_approved_range_is_excluded_from_clinical_lookup(self):
        self.approved_range.is_active = False
        self.approved_range.save(update_fields=["is_active", "updated_at"])

        reference_range = LabResultSerializer(self.result)._get_reference_range(
            self.parameter,
            self.patient,
            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )

        self.assertIsNone(reference_range)
        self.assertTrue(
            type(self.approved_range).objects.filter(
                pk=self.approved_range.pk
            ).exists()
        )


    def test_approved_facility_range_is_reused_across_different_patient_orders(self):
        from datetime import timedelta
        from apps.clinical.models import Encounter
        from apps.laboratory.serializers import LabResultSerializer

        second_patient = Patient.objects.create(
            first_name="Second",
            last_name="Range Patient",
            date_of_birth=self.patient.date_of_birth,
            gender="M",
            national_id="LAB-RANGE-TEST-002",
            created_by=self.doctor,
        )

        second_encounter = Encounter.objects.create(
            patient=second_patient,
            visit_number="LAB-RANGE-TEST-VISIT-002",
            doctor=self.doctor,
            created_by=self.doctor,
        )

        second_order = LabOrder.objects.create(
            patient=second_patient,
            encounter=second_encounter,
            ordered_by=self.doctor,
        )

        LabOrderItem.objects.create(
            order=second_order,
            test=self.test,
        )

        second_result = LabResult.objects.create(
            order=second_order,
            result_data={"TEST_PARAM": "6"},
        )

        first_range = LabResultSerializer(self.result)._get_reference_range(
            self.parameter,
            self.patient,
            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )

        second_range = LabResultSerializer(second_result)._get_reference_range(
            self.parameter,
            second_patient,
            facility_id=self.facility.pk,
            result_unit=self.parameter.unit,
        )

        self.assertNotEqual(self.patient.pk, second_patient.pk)
        self.assertNotEqual(self.order.pk, second_order.pk)
        self.assertEqual(first_range.pk, self.approved_range.pk)
        self.assertEqual(second_range.pk, self.approved_range.pk)
        self.assertEqual(first_range.pk, second_range.pk)



class LabOrderBillingAPITests(APITestCase):

    """Explicit Finance-only lab billing; all records are test fixtures."""



    @classmethod

    def setUpTestData(cls):

        from apps.laboratory.models import LabTestTariff
        from apps.insurance.models import InsuranceProvider, InsurancePlan


        cls.facility_a = Facility.objects.create(

            name="Billing Test Facility A",

            facility_code="LAB-BILL-A",

            type="hospital",

        )

        cls.facility_b = Facility.objects.create(

            name="Billing Test Facility B",

            facility_code="LAB-BILL-B",

            type="hospital",

        )



        cls.doctor_a = User.objects.create_user(

            email="staff-test-92@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility_a,

        )

        cls.doctor_b = User.objects.create_user(

            email="staff-test-93@example.com",

            password="TestOnly-Password-123!",

            role="doctor",

            facility=cls.facility_b,

        )

        cls.finance_a = User.objects.create_user(

            email="staff-test-94@example.com",

            password="TestOnly-Password-123!",

            role="finance",

            facility=cls.facility_a,

        )

        cls.finance_b = User.objects.create_user(

            email="staff-test-95@example.com",

            password="TestOnly-Password-123!",

            role="finance",

            facility=cls.facility_b,

        )

        cls.finance_no_facility = User.objects.create_user(

            email="staff-test-96@example.com",

            password="TestOnly-Password-123!",

            role="finance",

            facility=None,

        )

        cls.lab_a = User.objects.create_user(

            email="staff-test-97@example.com",

            password="TestOnly-Password-123!",

            role="lab",

            facility=cls.facility_a,

        )

        cls.patient_a = Patient.objects.create(

            first_name="Billing",

            last_name="PatientA",

            date_of_birth=date(1990, 1, 1),

            gender="M",

            national_id="LAB-BILL-NID-A",

            created_by=cls.doctor_a,

        )

        cls.patient_b = Patient.objects.create(

            first_name="Billing",

            last_name="PatientB",

            date_of_birth=date(1991, 1, 1),

            gender="F",

            national_id="LAB-BILL-NID-B",

            created_by=cls.doctor_b,

        )



        cls.encounter_a = Encounter.objects.create(

            patient=cls.patient_a,

            visit_number="LAB-BILL-VISIT-A",

            doctor=cls.doctor_a,

            created_by=cls.doctor_a,

        )

        cls.encounter_b = Encounter.objects.create(

            patient=cls.patient_b,

            visit_number="LAB-BILL-VISIT-B",

            doctor=cls.doctor_b,

            created_by=cls.doctor_b,

        )



        cls.test_item = LabTest.objects.create(

            name="Billing Test CBC",

            code="LAB-BILL-CBC",

            category="Haematology",

            specimen_type="Blood",

            normal_range="",

            unit="",

            price="999.00",

        )



        cls.order_a = LabOrder.objects.create(

            patient=cls.patient_a,

            encounter=cls.encounter_a,

            ordered_by=cls.doctor_a,

        )

        cls.order_b = LabOrder.objects.create(

            patient=cls.patient_b,

            encounter=cls.encounter_b,

            ordered_by=cls.doctor_b,

        )

        LabOrderItem.objects.create(

            order=cls.order_a,

            test=cls.test_item,

            quantity=2,

        )

        LabOrderItem.objects.create(

            order=cls.order_b,

            test=cls.test_item,

            quantity=1,

        )

        cls.tariff = LabTestTariff.objects.create(

            facility=cls.facility_a,

            test=cls.test_item,

            payer_category="sha_standard",

            payer_name="",

            price="250.00",

            effective_from=date.today(),

            is_active=True,

            created_by=cls.lab_a,

            updated_by=cls.lab_a,

        )

        cls.provider_a = InsuranceProvider.objects.create(
            facility=cls.facility_a,
            name="Lab Billing Insurer A",
            code="LAB-BILL-INS-A",
            is_active=True,
        )

        cls.plan_a = InsurancePlan.objects.create(
            facility=cls.facility_a,
            provider=cls.provider_a,
            name="Lab Billing Plan A",
            code="LAB-BILL-PLAN-A",
            is_active=True,
        )

        cls.provider_b = InsuranceProvider.objects.create(
            facility=cls.facility_b,
            name="Lab Billing Insurer B",
            code="LAB-BILL-INS-B",
            is_active=True,
        )

        cls.plan_b = InsurancePlan.objects.create(
            facility=cls.facility_b,
            provider=cls.provider_b,
            name="Lab Billing Plan B",
            code="LAB-BILL-PLAN-B",
            is_active=True,
        )

    def bill_url(self, order=None):

        order = order or self.order_a

        return reverse("lab-order-bill", args=[order.pk])

    def post_bill(self, order=None, **extra):

        payload = {

            "payer_category": "sha_standard",

            "payer_name": "",

        }

        payload.update(extra)

        return self.client.post(

            self.bill_url(order),

            payload,

            format="json",

        )

    def test_sha_comprehensive_tariff_prices_bill_correctly(self):
        from decimal import Decimal
        from apps.finance.models import Bill, BillItem
        from apps.laboratory.models import LabOrderBilling, LabTestTariff

        comprehensive_tariff = LabTestTariff.objects.create(
            facility=self.facility_a,
            test=self.test_item,
            payer_category="sha_comprehensive",
            payer_name="sha mwalimu",
            price=Decimal("4500.00"),
            effective_from=date.today(),
            is_active=True,
            created_by=self.lab_a,
            updated_by=self.lab_a,
        )

        self.client.force_authenticate(self.finance_a)

        response = self.post_bill(
            payer_category="sha_comprehensive",
            payer_name="sha mwalimu",
        )

        self.assertEqual(response.status_code, 201, response.data)

        bill = Bill.objects.get(pk=response.data["bill_id"])
        item = BillItem.objects.get(bill=bill)
        record = LabOrderBilling.objects.get(order=self.order_a)

        self.assertEqual(item.unit_price, Decimal("4500.00"))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(bill.total_amount, Decimal("9000.00"))
        self.assertEqual(record.payer_category, "sha_comprehensive")
        self.assertEqual(record.payer_name, "sha mwalimu")
        self.assertEqual(record.bill_id, bill.id)

    def test_provider_plan_tariff_prices_bill_correctly(self):
        from decimal import Decimal
        from apps.finance.models import Bill, BillItem
        from apps.laboratory.models import LabOrderBilling, LabTestTariff

        LabTestTariff.objects.create(
            facility=self.facility_a,
            test=self.test_item,
            provider=self.provider_a,
            plan=self.plan_a,
            payer_category=None,
            payer_name="",
            price=Decimal("1250.00"),
            effective_from=date.today(),
            is_active=True,
            created_by=self.lab_a,
            updated_by=self.lab_a,
        )

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        bill = Bill.objects.get(pk=response.data["bill_id"])
        item = BillItem.objects.get(bill=bill)
        record = LabOrderBilling.objects.get(order=self.order_a)

        self.assertEqual(item.unit_price, Decimal("1250.00"))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(bill.total_amount, Decimal("2500.00"))

        self.assertEqual(record.provider_id, self.provider_a.pk)
        self.assertEqual(record.plan_id, self.plan_a.pk)
        self.assertIsNone(record.payer_category)
        self.assertEqual(record.bill_id, bill.pk)

    def test_provider_plan_with_legacy_payer_fields_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
                "payer_category": "sha_standard",
                "payer_name": "",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_provider_from_another_facility_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_b.pk,
                "plan": self.plan_b.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_provider_without_plan_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_plan_without_provider_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_finance_billing_uses_tariff_and_records_facility(self):

        from apps.finance.models import Bill, BillItem

        from apps.laboratory.models import LabOrderBilling



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 201, response.data)

        bill = Bill.objects.get(pk=response.data["bill_id"])

        item = BillItem.objects.get(bill=bill)

        record = LabOrderBilling.objects.get(order=self.order_a)



        self.assertEqual(bill.facility_id, self.facility_a.pk)

        self.assertEqual(bill.patient_id, self.patient_a.pk)

        self.assertEqual(bill.encounter_id, self.encounter_a.pk)

        self.assertEqual(bill.status, "draft")

        self.assertEqual(item.unit_price, Decimal(str(self.tariff.price)))

        self.assertEqual(item.quantity, 2)

        self.assertEqual(bill.total_amount, Decimal(str(self.tariff.price)) * 2)

        self.assertEqual(record.bill_id, bill.pk)

        self.assertEqual(record.billed_by_id, self.finance_a.pk)

        self.assertEqual(record.payer_category, "sha_standard")

        self.assertEqual(Bill.objects.count(), 1)



    def test_explicit_zero_price_tariff_is_billed_as_zero(self):
        from apps.finance.models import Bill, BillItem
        from apps.laboratory.models import LabOrderBilling

        self.tariff.price = Decimal("0.00")
        self.tariff.save(update_fields=["price"])

        self.client.force_authenticate(self.finance_a)
        response = self.post_bill()

        self.assertEqual(response.status_code, 201, response.data)
        bill = Bill.objects.get(pk=response.data["bill_id"])
        item = BillItem.objects.get(bill=bill)
        record = LabOrderBilling.objects.get(order=self.order_a)

        self.assertEqual(item.unit_price, Decimal("0.00"))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(bill.total_amount, Decimal("0.00"))
        self.assertEqual(record.payer_category, "sha_standard")
        self.assertEqual(Bill.objects.count(), 1)
        self.assertEqual(LabOrderBilling.objects.count(), 1)
    def test_missing_tariff_does_not_fall_back_to_legacy_test_price(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.tariff.is_active = False

        self.tariff.save(update_fields=["is_active"])



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 400, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_expired_tariff_is_not_used(self):

        from datetime import timedelta

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.tariff.effective_from = date.today() - timedelta(days=30)

        self.tariff.effective_to = date.today() - timedelta(days=1)

        self.tariff.save(update_fields=["effective_from", "effective_to"])



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 400, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_duplicate_billing_is_rejected(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.client.force_authenticate(self.finance_a)

        first = self.post_bill()

        self.assertEqual(first.status_code, 201, first.data)



        second = self.post_bill()

        self.assertEqual(second.status_code, 400, second.data)

        self.assertEqual(Bill.objects.count(), 1)

        self.assertEqual(LabOrderBilling.objects.count(), 1)



    def test_cross_facility_order_is_not_visible_to_finance_user(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill(self.order_b)



        self.assertEqual(response.status_code, 404, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_inactive_provider_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.provider_a.is_active = False
        self.provider_a.save(update_fields=["is_active"])

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_inactive_plan_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.plan_a.is_active = False
        self.plan_a.save(update_fields=["is_active"])

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_tariff_for_different_plan_is_rejected(self):
        from decimal import Decimal
        from apps.finance.models import Bill
        from apps.insurance.models import InsurancePlan
        from apps.laboratory.models import LabOrderBilling, LabTestTariff

        other_plan = InsurancePlan.objects.create(
            facility=self.facility_a,
            provider=self.provider_a,
            name="Lab Billing Other Plan",
            code="LAB-BILL-OTHER-PLAN",
            is_active=True,
        )

        LabTestTariff.objects.create(
            facility=self.facility_a,
            test=self.test_item,
            provider=self.provider_a,
            plan=other_plan,
            payer_category=None,
            payer_name="",
            price=Decimal("1400.00"),
            effective_from=date.today(),
            is_active=True,
            created_by=self.lab_a,
            updated_by=self.lab_a,
        )

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_provider_plan_without_matching_tariff_is_rejected(self):
        from apps.finance.models import Bill
        from apps.laboratory.models import LabOrderBilling

        self.client.force_authenticate(self.finance_a)

        response = self.client.post(
            self.bill_url(),
            {
                "provider": self.provider_a.pk,
                "plan": self.plan_a.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(Bill.objects.count(), 0)
        self.assertEqual(LabOrderBilling.objects.count(), 0)

    def test_lab_role_cannot_use_finance_billing_action(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.client.force_authenticate(self.lab_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 403, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_finance_user_without_facility_is_rejected(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.client.force_authenticate(self.finance_no_facility)

        response = self.post_bill()



        self.assertEqual(response.status_code, 403, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_cancelled_order_cannot_be_billed(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        self.order_a.status = "cancelled"

        self.order_a.save(update_fields=["status"])



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 400, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_order_without_items_cannot_be_billed(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling



        empty_order = LabOrder.objects.create(

            patient=self.patient_a,

            encounter=self.encounter_a,

            ordered_by=self.doctor_a,

        )



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill(empty_order)



        self.assertEqual(response.status_code, 400, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)



    def test_client_supplied_price_cannot_override_tariff(self):

        from apps.finance.models import BillItem



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill(price="0.01")



        self.assertEqual(response.status_code, 201, response.data)

        bill_item = BillItem.objects.get(bill_id=response.data["bill_id"])

        self.assertEqual(bill_item.unit_price, Decimal(str(self.tariff.price)))



    def test_tariff_from_another_facility_cannot_price_order(self):

        from apps.finance.models import Bill

        from apps.laboratory.models import LabOrderBilling, LabTestTariff



        self.tariff.is_active = False

        self.tariff.save(update_fields=["is_active"])



        LabTestTariff.objects.create(

            facility=self.facility_b,

            test=self.test_item,

            payer_category="sha_standard",

            payer_name="",

            price="1.00",

            effective_from=date.today(),

            is_active=True,

            created_by=self.lab_a,

            updated_by=self.lab_a,

        )



        self.client.force_authenticate(self.finance_a)

        response = self.post_bill()



        self.assertEqual(response.status_code, 400, response.data)

        self.assertEqual(Bill.objects.count(), 0)

        self.assertEqual(LabOrderBilling.objects.count(), 0)





class LabStockReadOnlyEndpointTests(APITestCase):
    """Read-only stock endpoint: facility, location, expiry and access guards."""

    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Stock Test Facility A",
            facility_code="LAB-STOCK-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Stock Test Facility B",
            facility_code="LAB-STOCK-B",
            type="hospital",
        )

        cls.lab_a = User.objects.create_user(
            email="staff-test-98@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_a,
        )
        cls.lab_b = User.objects.create_user(
            email="staff-test-99@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_b,
        )
        cls.finance_a = User.objects.create_user(
            email="staff-test-100@example.com",
            password="TestOnly-Password-123!",
            role="finance",
            facility=cls.facility_a,
        )
        cls.lab_without_facility = User.objects.create_user(
            email="staff-test-101@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=None,
        )

        cls.lab_location_a = StoreLocation.objects.create(
            facility=cls.facility_a,
            name="Stock Test Laboratory A",
            code="LAB-STOCK-LOC-A",
            location_type=StoreLocation.LocationType.LABORATORY,
        )
        cls.main_location_a = StoreLocation.objects.create(
            facility=cls.facility_a,
            name="Stock Test Main Store A",
            code="LAB-STOCK-MAIN-A",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        cls.lab_location_b = StoreLocation.objects.create(
            facility=cls.facility_b,
            name="Stock Test Laboratory B",
            code="LAB-STOCK-LOC-B",
            location_type=StoreLocation.LocationType.LABORATORY,
        )

        cls.reagent_a = InventoryItem.objects.create(
            facility=cls.facility_a,
            name="Stock Test Reagent A",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=6,
        )
        cls.reagent_b = InventoryItem.objects.create(
            facility=cls.facility_b,
            name="Stock Test Reagent B",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=5,
        )
        cls.consumable_a = InventoryItem.objects.create(
            facility=cls.facility_a,
            name="Stock Test Consumable A",
            category=InventoryItem.Category.CONSUMABLE,
            unit="piece",
            reorder_level=2,
        )

        today = timezone.localdate()

        cls.expired_batch = StockBatch.objects.create(
            facility=cls.facility_a,
            item=cls.reagent_a,
            location=cls.lab_location_a,
            batch_number="STOCK-EXPIRED-A",
            expiry_date=today - timedelta(days=1),
            quantity_received=3,
            quantity_available=3,
        )
        cls.soon_batch = StockBatch.objects.create(
            facility=cls.facility_a,
            item=cls.reagent_a,
            location=cls.lab_location_a,
            batch_number="STOCK-SOON-A",
            expiry_date=today + timedelta(days=10),
            quantity_received=2,
            quantity_available=2,
        )
        cls.good_batch = StockBatch.objects.create(
            facility=cls.facility_a,
            item=cls.reagent_a,
            location=cls.lab_location_a,
            batch_number="STOCK-GOOD-A",
            expiry_date=today + timedelta(days=90),
            quantity_received=4,
            quantity_available=4,
        )
        StockBatch.objects.create(
            facility=cls.facility_a,
            item=cls.reagent_a,
            location=cls.main_location_a,
            batch_number="STOCK-MAIN-A",
            expiry_date=today + timedelta(days=90),
            quantity_received=100,
            quantity_available=100,
        )
        StockBatch.objects.create(
            facility=cls.facility_b,
            item=cls.reagent_b,
            location=cls.lab_location_b,
            batch_number="STOCK-OTHER-FACILITY",
            expiry_date=today + timedelta(days=90),
            quantity_received=99,
            quantity_available=99,
        )
        StockBatch.objects.create(
            facility=cls.facility_a,
            item=cls.consumable_a,
            location=cls.lab_location_a,
            batch_number="STOCK-CONSUMABLE-A",
            expiry_date=today + timedelta(days=90),
            quantity_received=50,
            quantity_available=50,
        )

    def setUp(self):
        self.url = reverse("lab-stock-list")

    def test_lab_user_sees_only_own_facility_reagents_at_lab_locations(self):
        self.client.force_authenticate(user=self.lab_a)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["item_id"] for row in response.data],
            [self.reagent_a.pk],
        )
        row = response.data[0]
        self.assertEqual(row["total_available"], 9)
        self.assertEqual(row["usable_available"], 6)
        self.assertTrue(row["low_stock"])
        self.assertNotIn("unit_cost", row)
        self.assertNotIn("selling_price", row)

        batch_numbers = {batch["batch_number"] for batch in row["batches"]}
        self.assertEqual(
            batch_numbers,
            {"STOCK-EXPIRED-A", "STOCK-SOON-A", "STOCK-GOOD-A"},
        )

    def test_expiry_statuses_are_reported_without_changing_stock(self):
        self.client.force_authenticate(user=self.lab_a)

        response = self.client.get(self.url)
        row = response.data[0]
        statuses = {
            batch["batch_number"]: batch["expiry_status"]
            for batch in row["batches"]
        }

        self.assertEqual(statuses["STOCK-EXPIRED-A"], "expired")
        self.assertEqual(statuses["STOCK-SOON-A"], "expiring_soon")
        self.assertEqual(statuses["STOCK-GOOD-A"], "ok")

        self.expired_batch.refresh_from_db()
        self.soon_batch.refresh_from_db()
        self.good_batch.refresh_from_db()
        self.assertEqual(self.expired_batch.quantity_available, 3)
        self.assertEqual(self.soon_batch.quantity_available, 2)
        self.assertEqual(self.good_batch.quantity_available, 4)

    def test_unknown_expiry_batch_is_visible_but_not_counted_as_usable(self):
        unknown_batch = StockBatch.objects.create(
            facility=self.facility_a,
            item=self.reagent_a,
            location=self.lab_location_a,
            batch_number="STOCK-UNKNOWN-EXPIRY-A",
            expiry_date=None,
            quantity_received=5,
            quantity_available=5,
        )

        self.client.force_authenticate(user=self.lab_a)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        row = next(
            row for row in response.data
            if row["item_id"] == self.reagent_a.pk
        )

        self.assertEqual(row["total_available"], 14)
        self.assertEqual(row["usable_available"], 6)
        self.assertTrue(row["low_stock"])

        unknown_row = next(
            batch for batch in row["batches"]
            if batch["batch_number"] == "STOCK-UNKNOWN-EXPIRY-A"
        )
        self.assertIsNone(unknown_row["expiry_date"])
        self.assertEqual(unknown_row["expiry_status"], "unknown")
        self.assertEqual(unknown_row["quantity_available"], 5)

        unknown_batch.refresh_from_db()
        self.assertEqual(unknown_batch.quantity_available, 5)
    def test_inactive_lab_location_stock_remains_visible_for_reconciliation(self):
        inactive_location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Stock Test Inactive Laboratory",
            code="LAB-STOCK-INACTIVE-A",
            location_type=StoreLocation.LocationType.LABORATORY,
            is_active=False,
        )
        inactive_batch = StockBatch.objects.create(
            facility=self.facility_a,
            item=self.reagent_a,
            location=inactive_location,
            batch_number="STOCK-INACTIVE-LOCATION-A",
            expiry_date=timezone.localdate() + timedelta(days=60),
            quantity_received=7,
            quantity_available=7,
        )

        self.client.force_authenticate(user=self.lab_a)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        row = next(
            row for row in response.data
            if row["item_id"] == self.reagent_a.pk
        )
        self.assertEqual(row["total_available"], 16)
        self.assertEqual(row["usable_available"], 13)

        batch_row = next(
            batch for batch in row["batches"]
            if batch["batch_number"] == "STOCK-INACTIVE-LOCATION-A"
        )
        self.assertEqual(batch_row["location"], inactive_location.name)
        self.assertEqual(batch_row["quantity_available"], 7)
        self.assertEqual(batch_row["expiry_status"], "ok")

        inactive_batch.refresh_from_db()
        self.assertEqual(inactive_batch.quantity_available, 7)
    def test_lab_user_without_facility_gets_empty_list(self):
        self.client.force_authenticate(user=self.lab_without_facility)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_finance_role_cannot_access_lab_stock_endpoint(self):
        self.client.force_authenticate(user=self.finance_a)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_request_is_rejected(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 401)



from apps.laboratory.models import LabReagentConsumption, LabReagentRequest


class LabReagentRequestWorkflowAPITests(APITestCase):
    """Regression tests for the laboratory reagent request workflow."""

    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Reagent Request Facility A",
            facility_code="LAB-REQ-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Reagent Request Facility B",
            facility_code="LAB-REQ-B",
            type="hospital",
        )

        cls.lab_user = User.objects.create_user(
            email="staff-test-102@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_a,
        )
        cls.admin_user = User.objects.create_user(
            email="staff-test-103@example.com",
            password="TestOnly-Password-123!",
            role="admin",
            facility=cls.facility_a,
        )
        cls.other_lab_user = User.objects.create_user(
            email="staff-test-104@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_b,
        )

        cls.lab_location = StoreLocation.objects.create(
            facility=cls.facility_a,
            name="Reagent Request Laboratory",
            code="LAB-REQ-DEST-A",
            location_type=StoreLocation.LocationType.LABORATORY,
        )
        cls.store_location = StoreLocation.objects.create(
            facility=cls.facility_a,
            name="Reagent Request Main Store",
            code="LAB-REQ-SOURCE-A",
            location_type=StoreLocation.LocationType.MAIN_STORE,
        )
        cls.other_lab_location = StoreLocation.objects.create(
            facility=cls.facility_b,
            name="Other Facility Laboratory",
            code="LAB-REQ-DEST-B",
            location_type=StoreLocation.LocationType.LABORATORY,
        )

        cls.reagent = InventoryItem.objects.create(
            facility=cls.facility_a,
            name="Reagent Request Test Kit",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )
        cls.other_reagent = InventoryItem.objects.create(
            facility=cls.facility_b,
            name="Other Facility Test Kit",
            category=InventoryItem.Category.REAGENT,
            unit="kit",
            reorder_level=1,
        )

    def setUp(self):
        self.list_url = reverse("lab-reagent-request-list")
        self.client.force_authenticate(user=self.lab_user)

    def test_lab_user_gets_only_facility_reagent_request_options(self):
        inactive_location = StoreLocation.objects.create(
            facility=self.facility_a,
            name="Inactive Laboratory",
            code="LAB-REQ-INACTIVE",
            location_type=StoreLocation.LocationType.LABORATORY,
            is_active=False,
        )
        non_reagent = InventoryItem.objects.create(
            facility=self.facility_a,
            name="Non-reagent Supply",
            category=InventoryItem.Category.CONSUMABLE,
            unit="box",
            reorder_level=0,
        )

        response = self.client.get(
            reverse("lab-reagent-request-options-list")
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["items"],
            [{
                "id": self.reagent.pk,
                "name": self.reagent.name,
                "unit": self.reagent.unit,
            }],
        )
        self.assertNotIn(
            non_reagent.pk,
            [item["id"] for item in response.data["items"]],
        )
        self.assertEqual(
            response.data["destinations"],
            [{
                "id": self.lab_location.pk,
                "name": self.lab_location.name,
                "code": self.lab_location.code,
            }],
        )
        self.assertNotIn(
            inactive_location.pk,
            [item["id"] for item in response.data["destinations"]],
        )
        self.assertNotIn("unit_cost", str(response.data))
        self.assertNotIn(self.other_reagent.name, str(response.data))
        self.assertNotIn(self.other_lab_location.name, str(response.data))

    def test_reagent_request_options_reject_other_roles(self):
        self.client.force_authenticate(user=self.admin_user)
        response = self.client.get(
            reverse("lab-reagent-request-options-list")
        )
        self.assertEqual(response.status_code, 403, response.data)

    def test_reagent_request_options_require_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(
            reverse("lab-reagent-request-options-list")
        )
        self.assertEqual(response.status_code, 401, response.data)

    def create_request(self, quantity=2):
        return self.client.post(
            self.list_url,
            {
                "item": self.reagent.pk,
                "quantity": quantity,
                "destination_location": self.lab_location.pk,
                "notes": "Automated workflow test",
            },
            format="json",
        )

    def make_batch(self, number, expiry_date, quantity=10):
        return StockBatch.objects.create(
            facility=self.facility_a,
            item=self.reagent,
            location=self.store_location,
            batch_number=number,
            expiry_date=expiry_date,
            quantity_received=quantity,
            quantity_available=quantity,
            unit_cost=Decimal("12.50"),
        )

    def approve_request(self, request_id):
        self.client.force_authenticate(user=self.admin_user)
        url = reverse(
            "lab-reagent-request-approve",
            kwargs={"pk": request_id},
        )
        return self.client.post(url, {}, format="json")

    def test_lab_user_can_create_pending_request(self):
        response = self.create_request()

        self.assertEqual(response.status_code, 201, response.data)
        obj = LabReagentRequest.objects.get(pk=response.data["id"])
        self.assertEqual(obj.facility_id, self.facility_a.pk)
        self.assertEqual(obj.requested_by_id, self.lab_user.pk)
        self.assertEqual(obj.status, LabReagentRequest.Status.PENDING)
        self.assertEqual(obj.quantity, 2)

    def test_request_cannot_use_another_facility_reagent(self):
        response = self.client.post(
            self.list_url,
            {
                "item": self.other_reagent.pk,
                "quantity": 1,
                "destination_location": self.lab_location.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(LabReagentRequest.objects.count(), 0)

    def test_request_list_is_facility_scoped(self):
        created = self.create_request(quantity=1)
        self.assertEqual(created.status_code, 201, created.data)

        self.client.force_authenticate(user=self.other_lab_user)
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, [])

    def test_admin_can_approve_pending_request_only_once(self):
        created = self.create_request(quantity=1)
        self.assertEqual(created.status_code, 201, created.data)

        approved = self.approve_request(created.data["id"])
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(
            approved.data["status"],
            LabReagentRequest.Status.APPROVED,
        )

        repeated = self.client.post(
            reverse(
                "lab-reagent-request-approve",
                kwargs={"pk": created.data["id"]},
            ),
            {},
            format="json",
        )
        self.assertEqual(repeated.status_code, 400, repeated.data)

    def test_fulfilment_transfers_stock_and_records_audit_metadata(self):
        batch = self.make_batch(
            "LAB-REQ-GOOD-BATCH",
            timezone.localdate() + timedelta(days=90),
        )
        created = self.create_request(quantity=3)
        self.assertEqual(created.status_code, 201, created.data)

        approved = self.approve_request(created.data["id"])
        self.assertEqual(approved.status_code, 200, approved.data)

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(
            reverse(
                "lab-reagent-request-fulfill",
                kwargs={"pk": created.data["id"]},
            ),
            {
                "source_location": self.store_location.pk,
                "allocations": [{"batch": batch.pk, "quantity": 3}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data["status"],
            LabReagentRequest.Status.FULFILLED,
        )

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 7)

        obj = LabReagentRequest.objects.get(pk=created.data["id"])
        self.assertIsNotNone(obj.transfer_id)
        self.assertEqual(obj.fulfilled_by_id, self.admin_user.pk)
        self.assertEqual(
            obj.transfer.source_location_id,
            self.store_location.pk,
        )
        self.assertEqual(
            obj.transfer.destination_location_id,
            self.lab_location.pk,
        )

        # The transfer must create the destination batch with the
        # transferred quantity and preserve source batch metadata.
        destination_batch = StockBatch.objects.get(
            facility=self.facility_a,
            item=self.reagent,
            location=self.lab_location,
            batch_number=batch.batch_number,
        )
        self.assertEqual(destination_batch.quantity_received, 3)
        self.assertEqual(destination_batch.quantity_available, 3)
        self.assertEqual(destination_batch.expiry_date, batch.expiry_date)
        self.assertEqual(destination_batch.unit_cost, Decimal("12.50"))

        # Exactly one transfer item must record the allocated source batch.
        transfer_items = StockTransferItem.objects.filter(
            transfer=obj.transfer,
            item=self.reagent,
            batch=batch,
            quantity=3,
        )
        self.assertEqual(transfer_items.count(), 1)

        # The shared Supply Chain ledger must contain paired movements.
        transfer_ref = obj.transfer.transfer_no

        source_entries = StockLedger.objects.filter(
            item=self.reagent,
            location=self.store_location,
            transaction_type="issue",
            quantity=-3,
            reference=f"Transfer-{transfer_ref}-OUT",
            cost_price=Decimal("12.50"),
            performed_by=self.admin_user,
        )
        destination_entries = StockLedger.objects.filter(
            item=self.reagent,
            location=self.lab_location,
            transaction_type="receipt",
            quantity=3,
            reference=f"Transfer-{transfer_ref}-IN",
            cost_price=Decimal("12.50"),
            performed_by=self.admin_user,
        )

        self.assertEqual(source_entries.count(), 1)
        self.assertEqual(destination_entries.count(), 1)

    def test_fulfilment_updates_existing_destination_batch_and_copies_expiry(self):
        source_expiry = timezone.localdate() + timedelta(days=120)

        source_batch = self.make_batch(
            "LAB-REQ-EXISTING-DEST-BATCH",
            source_expiry,
            quantity=10,
        )

        destination_batch = StockBatch.objects.create(
            facility=self.facility_a,
            item=self.reagent,
            location=self.lab_location,
            batch_number=source_batch.batch_number,
            expiry_date=None,
            quantity_received=5,
            quantity_available=2,
            unit_cost=Decimal("9.75"),
        )

        created = self.create_request(quantity=3)
        self.assertEqual(created.status_code, 201, created.data)

        approved = self.approve_request(created.data["id"])
        self.assertEqual(approved.status_code, 200, approved.data)

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(
            reverse(
                "lab-reagent-request-fulfill",
                kwargs={"pk": created.data["id"]},
            ),
            {
                "source_location": self.store_location.pk,
                "allocations": [
                    {"batch": source_batch.pk, "quantity": 3}
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        source_batch.refresh_from_db()
        destination_batch.refresh_from_db()

        self.assertEqual(source_batch.quantity_available, 7)
        self.assertEqual(destination_batch.quantity_received, 8)
        self.assertEqual(destination_batch.quantity_available, 5)
        self.assertEqual(destination_batch.expiry_date, source_expiry)

        # An existing non-zero destination cost must not be overwritten.
        self.assertEqual(
            destination_batch.unit_cost,
            Decimal("9.75"),
        )

        # The transfer must update the existing batch, not create a duplicate.
        self.assertEqual(
            StockBatch.objects.filter(
                facility=self.facility_a,
                item=self.reagent,
                location=self.lab_location,
                batch_number=source_batch.batch_number,
            ).count(),
            1,
        )

        request_obj = LabReagentRequest.objects.get(
            pk=created.data["id"]
        )
        self.assertEqual(
            request_obj.status,
            LabReagentRequest.Status.FULFILLED,
        )
        self.assertIsNotNone(request_obj.transfer_id)


    def test_duplicate_batch_allocation_is_rejected_without_stock_movement(self):
        batch = self.make_batch(
            "LAB-REQ-DUPLICATE-BATCH",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )
        created = self.create_request(quantity=4)
        self.assertEqual(created.status_code, 201, created.data)

        approved = self.approve_request(created.data["id"])
        self.assertEqual(approved.status_code, 200, approved.data)

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(
            reverse(
                "lab-reagent-request-fulfill",
                kwargs={"pk": created.data["id"]},
            ),
            {
                "source_location": self.store_location.pk,
                "allocations": [
                    {"batch": batch.pk, "quantity": 2},
                    {"batch": batch.pk, "quantity": 2},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("allocations", response.data)

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 10)

        obj = LabReagentRequest.objects.get(pk=created.data["id"])
        self.assertEqual(obj.status, LabReagentRequest.Status.APPROVED)
        self.assertIsNone(obj.transfer_id)

    def test_fractional_and_boolean_allocation_quantities_are_rejected(self):
        batch = self.make_batch(
            "LAB-REQ-INVALID-QUANTITY",
            timezone.localdate() + timedelta(days=90),
            quantity=10,
        )

        invalid_cases = [
            (True, 1),
            (2.7, 2),
        ]

        self.client.force_authenticate(user=self.lab_user)

        for index, (invalid_quantity, requested_quantity) in enumerate(
            invalid_cases,
            start=1,
        ):
            with self.subTest(quantity=invalid_quantity):
                created = self.create_request(quantity=requested_quantity)
                self.assertEqual(created.status_code, 201, created.data)

                approved = self.approve_request(created.data["id"])
                self.assertEqual(approved.status_code, 200, approved.data)

                self.client.force_authenticate(user=self.admin_user)
                response = self.client.post(
                    reverse(
                        "lab-reagent-request-fulfill",
                        kwargs={"pk": created.data["id"]},
                    ),
                    {
                        "source_location": self.store_location.pk,
                        "allocations": [{
                            "batch": batch.pk,
                            "quantity": invalid_quantity,
                        }],
                    },
                    format="json",
                )

                self.assertEqual(response.status_code, 400, response.data)

                obj = LabReagentRequest.objects.get(pk=created.data["id"])
                self.assertEqual(obj.status, LabReagentRequest.Status.APPROVED)
                self.assertIsNone(obj.transfer_id)

                batch.refresh_from_db()
                self.assertEqual(batch.quantity_available, 10)

                self.client.force_authenticate(user=self.lab_user)


    def test_expired_batch_is_rejected_without_stock_movement(self):
        batch = self.make_batch(
            "LAB-REQ-EXPIRED-BATCH",
            timezone.localdate() - timedelta(days=1),
            quantity=5,
        )
        created = self.create_request(quantity=2)
        self.assertEqual(created.status_code, 201, created.data)

        approved = self.approve_request(created.data["id"])
        self.assertEqual(approved.status_code, 200, approved.data)

        self.client.force_authenticate(user=self.admin_user)
        response = self.client.post(
            reverse(
                "lab-reagent-request-fulfill",
                kwargs={"pk": created.data["id"]},
            ),
            {
                "source_location": self.store_location.pk,
                "allocations": [{"batch": batch.pk, "quantity": 2}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 5)

        obj = LabReagentRequest.objects.get(pk=created.data["id"])
        self.assertEqual(obj.status, LabReagentRequest.Status.APPROVED)
        self.assertIsNone(obj.transfer_id)


    def make_consumption_batch(self, number, expiry_date, quantity):
        return StockBatch.objects.create(
            facility=self.facility_a,
            item=self.reagent,
            location=self.lab_location,
            batch_number=number,
            expiry_date=expiry_date,
            quantity_received=quantity,
            quantity_available=quantity,
            unit_cost=Decimal("12.50"),
        )

    def post_consumption(self, *, key=None, quantity=1, notes="Routine reagent use"):
        import uuid

        return self.client.post(
            reverse("lab-reagent-consumption-list"),
            {
                "item_id": self.reagent.pk,
                "location_id": self.lab_location.pk,
                "quantity": quantity,
                "idempotency_key": str(key or uuid.uuid4()),
                "notes": notes,
            },
            format="json",
        )

    def test_consumption_uses_fefo_batches_and_posts_one_issue_ledger_entry(self):
        from datetime import timedelta
        from apps.supply_chain.models import (
            StockIssue,
            StockIssueItem,
            StockIssueBatchAllocation,
        )

        today = timezone.localdate()
        later_batch = self.make_consumption_batch(
            "LAB-CONS-LATER",
            today + timedelta(days=90),
            5,
        )
        earlier_batch = self.make_consumption_batch(
            "LAB-CONS-EARLIER",
            today + timedelta(days=30),
            2,
        )

        response = self.post_consumption(quantity=4)

        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data["replayed"])

        consumption = LabReagentConsumption.objects.get(pk=response.data["id"])
        issue = StockIssue.objects.get(pk=response.data["stock_issue_id"])
        issue_item = StockIssueItem.objects.get(
            issue=issue,
            item=self.reagent,
        )

        self.assertEqual(consumption.facility_id, self.facility_a.pk)
        self.assertEqual(consumption.item_id, self.reagent.pk)
        self.assertEqual(consumption.location_id, self.lab_location.pk)
        self.assertEqual(consumption.quantity, 4)
        self.assertEqual(consumption.consumed_by_id, self.lab_user.pk)
        self.assertEqual(issue.issued_to, "Laboratory reagent consumption")
        self.assertEqual(issue_item.quantity_issued, 4)

        allocations = list(
            StockIssueBatchAllocation.objects
            .filter(issue_item=issue_item)
            .order_by("batch__expiry_date")
            .values_list("batch_id", "quantity_issued")
        )
        self.assertEqual(
            allocations,
            [
                (earlier_batch.pk, 2),
                (later_batch.pk, 2),
            ],
        )

        earlier_batch.refresh_from_db()
        later_batch.refresh_from_db()
        self.assertEqual(earlier_batch.quantity_available, 0)
        self.assertEqual(later_batch.quantity_available, 3)

        issue_ledger_entries = StockLedger.objects.filter(
            item=self.reagent,
            location=self.lab_location,
            transaction_type="issue",
        )
        self.assertEqual(issue_ledger_entries.count(), 1)
        self.assertEqual(
            issue_ledger_entries.get().quantity,
            -4,
        )
        self.assertEqual(
            StockIssue.objects.filter(
                issued_to="Laboratory reagent consumption"
            ).count(),
            1,
        )

    def test_same_idempotency_key_replays_without_second_deduction(self):
        from apps.supply_chain.models import StockIssue

        from uuid import uuid4

        batch = self.make_consumption_batch(
            "LAB-CONS-IDEMPOTENT",
            timezone.localdate() + timedelta(days=60),
            8,
        )
        key = uuid4()

        first = self.post_consumption(key=key, quantity=3)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertFalse(first.data["replayed"])

        second = self.post_consumption(key=key, quantity=3)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertTrue(second.data["replayed"])
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(
            second.data["stock_issue_id"],
            first.data["stock_issue_id"],
        )

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(LabReagentConsumption.objects.count(), 1)
        self.assertEqual(
            StockIssue.objects.filter(
                issued_to="Laboratory reagent consumption"
            ).count(),
            1,
        )
        self.assertEqual(
            StockLedger.objects.filter(
                item=self.reagent,
                location=self.lab_location,
                transaction_type="issue",
            ).count(),
            1,
        )

    def test_idempotency_key_cannot_be_reused_for_different_request(self):
        from uuid import uuid4

        batch = self.make_consumption_batch(
            "LAB-CONS-KEY-CONFLICT",
            timezone.localdate() + timedelta(days=60),
            8,
        )
        key = uuid4()

        first = self.post_consumption(key=key, quantity=2)
        self.assertEqual(first.status_code, 201, first.data)

        second = self.post_consumption(key=key, quantity=3)
        self.assertEqual(second.status_code, 400, second.data)
        self.assertIn("idempotency_key", second.data)

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 6)
        self.assertEqual(LabReagentConsumption.objects.count(), 1)
        self.assertEqual(
            StockLedger.objects.filter(
                item=self.reagent,
                location=self.lab_location,
                transaction_type="issue",
            ).count(),
            1,
        )

    def test_expired_and_unknown_expiry_batches_are_not_consumed(self):
        from datetime import timedelta

        expired = self.make_consumption_batch(
            "LAB-CONS-EXPIRED",
            timezone.localdate() - timedelta(days=1),
            5,
        )
        unknown = self.make_consumption_batch(
            "LAB-CONS-UNKNOWN-EXPIRY",
            None,
            5,
        )

        response = self.post_consumption(quantity=2)

        self.assertEqual(response.status_code, 400, response.data)

        expired.refresh_from_db()
        unknown.refresh_from_db()
        self.assertEqual(expired.quantity_available, 5)
        self.assertEqual(unknown.quantity_available, 5)
        self.assertEqual(LabReagentConsumption.objects.count(), 0)
        self.assertEqual(
            StockLedger.objects.filter(
                item=self.reagent,
                location=self.lab_location,
                transaction_type="issue",
            ).count(),
            0,
        )

    def test_insufficient_eligible_stock_rolls_back_consumption_and_issue(self):
        from datetime import timedelta
        from apps.supply_chain.models import StockIssue

        batch = self.make_consumption_batch(
            "LAB-CONS-INSUFFICIENT",
            timezone.localdate() + timedelta(days=45),
            1,
        )

        response = self.post_consumption(quantity=2)

        self.assertEqual(response.status_code, 400, response.data)

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 1)
        self.assertEqual(LabReagentConsumption.objects.count(), 0)
        self.assertEqual(
            StockIssue.objects.filter(
                issued_to="Laboratory reagent consumption"
            ).count(),
            0,
        )
        self.assertEqual(
            StockLedger.objects.filter(
                item=self.reagent,
                location=self.lab_location,
                transaction_type="issue",
            ).count(),
            0,
        )


    def test_non_lab_role_cannot_record_reagent_consumption(self):
        self.client.force_authenticate(user=self.admin_user)

        response = self.post_consumption(quantity=1)

        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(LabReagentConsumption.objects.count(), 0)

    def test_other_facility_lab_user_cannot_consume_this_facility_reagent(self):
        import uuid
        from datetime import timedelta

        batch = self.make_consumption_batch(
            "LAB-CONS-FACILITY-SCOPE",
            timezone.localdate() + timedelta(days=30),
            5,
        )
        self.client.force_authenticate(user=self.other_lab_user)

        response = self.client.post(
            reverse("lab-reagent-consumption-list"),
            {
                "item_id": self.reagent.pk,
                "location_id": self.lab_location.pk,
                "quantity": 1,
                "idempotency_key": str(uuid.uuid4()),
                "notes": "Cross-facility attempt",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(LabReagentConsumption.objects.count(), 0)

    def test_non_positive_consumption_quantities_are_rejected(self):
        from datetime import timedelta
        from apps.supply_chain.models import StockIssue

        batch = self.make_consumption_batch(
            "LAB-CONS-INVALID-QUANTITY",
            timezone.localdate() + timedelta(days=30),
            5,
        )

        for quantity in (0, -1):
            with self.subTest(quantity=quantity):
                response = self.post_consumption(quantity=quantity)
                self.assertEqual(response.status_code, 400, response.data)

        batch.refresh_from_db()
        self.assertEqual(batch.quantity_available, 5)
        self.assertEqual(LabReagentConsumption.objects.count(), 0)
        self.assertEqual(
            StockIssue.objects.filter(
                issued_to="Laboratory reagent consumption"
            ).count(),
            0,
        )

    def create_other_facility_request(self, quantity=1):
        self.client.force_authenticate(user=self.other_lab_user)
        response = self.client.post(
            self.list_url,
            {
                "item": self.other_reagent.pk,
                "quantity": quantity,
                "destination_location": self.other_lab_location.pk,
                "notes": "Cross-facility action regression test",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data["id"]

    def test_admin_cannot_approve_another_facility_request(self):
        request_id = self.create_other_facility_request()
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.post(
            reverse("lab-reagent-request-approve", kwargs={"pk": request_id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404, response.data)
        obj = LabReagentRequest.objects.get(pk=request_id)
        self.assertEqual(obj.status, LabReagentRequest.Status.PENDING)
        self.assertIsNone(obj.reviewed_by_id)

    def test_admin_cannot_reject_another_facility_request(self):
        request_id = self.create_other_facility_request()
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.post(
            reverse("lab-reagent-request-reject", kwargs={"pk": request_id}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404, response.data)
        obj = LabReagentRequest.objects.get(pk=request_id)
        self.assertEqual(obj.status, LabReagentRequest.Status.PENDING)
        self.assertIsNone(obj.reviewed_by_id)

    def test_admin_cannot_fulfil_another_facility_request(self):
        request_id = self.create_other_facility_request()
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.post(
            reverse("lab-reagent-request-fulfill", kwargs={"pk": request_id}),
            {
                "source_location": self.store_location.pk,
                "allocations": [{"batch": 999999, "quantity": 1}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404, response.data)
        obj = LabReagentRequest.objects.get(pk=request_id)
        self.assertEqual(obj.status, LabReagentRequest.Status.PENDING)
        self.assertIsNone(obj.transfer_id)



# ==========================================================
# ANALYZER CONFIGURATION API TESTS
# ==========================================================

from apps.laboratory.models import (
    LabAnalyzer,
    LabAnalyzerTestMapping,
    LabAnalyzerParameterMapping,
)


class LabAnalyzerConfigurationAPITests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Analyzer Test Facility A",
            facility_code="ANALYZER-TEST-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Analyzer Test Facility B",
            facility_code="ANALYZER-TEST-B",
            type="hospital",
        )

        cls.lab_a = User.objects.create_user(
            email="staff-test-105@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_a,
        )
        cls.lab_b = User.objects.create_user(
            email="staff-test-106@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=cls.facility_b,
        )

        cls.admin_a = User.objects.create_user(
            email="staff-test-107@example.com",
            password="TestOnly-Password-123!",
            role="admin",
            facility=cls.facility_a,
        )
        cls.doctor_a = User.objects.create_user(
            email="staff-test-108@example.com",
            password="TestOnly-Password-123!",
            role="doctor",
            facility=cls.facility_a,
        )
        cls.lab_without_facility = User.objects.create_user(
            email="staff-test-109@example.com",
            password="TestOnly-Password-123!",
            role="lab",
            facility=None,
        )

        cls.test_a = LabTest.objects.create(
            name="Analyzer CBC Test",
            code="ANALYZER-CBC-A",
            category="Haematology",
            specimen_type="Blood",
            price="100.00",
        )
        cls.test_b = LabTest.objects.create(
            name="Analyzer Chemistry Test",
            code="ANALYZER-CHEM-B",
            category="Chemistry",
            specimen_type="Blood",
            price="150.00",
        )

        cls.parameter_a = LabTestParameter.objects.create(
            test=cls.test_a,
            name="Haemoglobin",
            code="HB",
            result_type="numeric",
            active=True,
        )
        cls.parameter_b = LabTestParameter.objects.create(
            test=cls.test_b,
            name="Glucose",
            code="GLU",
            result_type="numeric",
            active=True,
        )
        cls.inactive_parameter = LabTestParameter.objects.create(
            test=cls.test_a,
            name="Inactive CBC Parameter",
            code="INACTIVE-CBC",
            result_type="numeric",
            active=False,
        )

        cls.analyzer_a = LabAnalyzer.objects.create(
            facility=cls.facility_a,
            name="Analyzer A",
            manufacturer="Test Manufacturer",
            model="Model A",
            serial_number="ANALYZER-SERIAL-A",
            interface_type="manual",
            created_by=cls.lab_a,
        )
        cls.analyzer_b = LabAnalyzer.objects.create(
            facility=cls.facility_b,
            name="Analyzer B",
            manufacturer="Test Manufacturer",
            model="Model B",
            serial_number="ANALYZER-SERIAL-B",
            interface_type="manual",
            created_by=cls.lab_b,
        )

        cls.test_mapping_a = LabAnalyzerTestMapping.objects.create(
            analyzer=cls.analyzer_a,
            test=cls.test_a,
            analyzer_test_code="CBC-A",
        )

    def test_lab_staff_can_create_analyzer_in_own_facility(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.post(
            reverse("lab-analyzer-list"),
            {
                "name": "New Analyzer",
                "manufacturer": "Test Manufacturer",
                "model": "New Model",
                "interface_type": "manual",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        analyzer = LabAnalyzer.objects.get(name="New Analyzer")
        self.assertEqual(analyzer.facility_id, self.facility_a.id)
        self.assertEqual(analyzer.created_by_id, self.lab_a.id)

    def test_doctor_can_read_but_cannot_create_analyzer(self):
        self.client.force_authenticate(self.doctor_a)

        listing = self.client.get(reverse("lab-analyzer-list"))
        self.assertEqual(listing.status_code, 200)

        creation = self.client.post(
            reverse("lab-analyzer-list"),
            {
                "name": "Doctor Attempt",
                "interface_type": "manual",
            },
            format="json",
        )
        self.assertEqual(creation.status_code, 403)

    def test_analyzer_list_is_facility_scoped(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.get(reverse("lab-analyzer-list"))

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data["results"]}             if isinstance(response.data, dict) and "results" in response.data             else {item["id"] for item in response.data}

        self.assertIn(self.analyzer_a.id, returned_ids)
        self.assertNotIn(self.analyzer_b.id, returned_ids)

    def test_user_cannot_retrieve_another_facility_analyzer(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.get(
            reverse(
                "lab-analyzer-detail",
                args=[self.analyzer_b.id],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_user_without_facility_cannot_create_analyzer(self):
        self.client.force_authenticate(self.lab_without_facility)

        response = self.client.post(
            reverse("lab-analyzer-list"),
            {
                "name": "No Facility Analyzer",
                "interface_type": "manual",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            LabAnalyzer.objects.filter(
                name="No Facility Analyzer"
            ).exists()
        )

    def test_parameter_from_wrong_test_is_rejected(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.post(
            reverse("lab-analyzer-parameter-mapping-list"),
            {
                "test_mapping": self.test_mapping_a.id,
                "parameter": self.parameter_b.id,
                "analyzer_parameter_code": "GLU",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            LabAnalyzerParameterMapping.objects.filter(
                test_mapping=self.test_mapping_a,
                parameter=self.parameter_b,
            ).exists()
        )

    def test_inactive_parameter_cannot_be_mapped(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.post(
            reverse("lab-analyzer-parameter-mapping-list"),
            {
                "test_mapping": self.test_mapping_a.id,
                "parameter": self.inactive_parameter.id,
                "analyzer_parameter_code": "INACTIVE-CBC",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_analyzer_deactivation_preserves_test_mappings(self):
        self.client.force_authenticate(self.lab_a)

        response = self.client.delete(
            reverse(
                "lab-analyzer-detail",
                args=[self.analyzer_a.id],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.analyzer_a.refresh_from_db()
        self.assertFalse(self.analyzer_a.active)
        self.assertEqual(
            self.analyzer_a.status,
            LabAnalyzer.Status.INACTIVE,
        )
        self.assertTrue(
            LabAnalyzerTestMapping.objects.filter(
                pk=self.test_mapping_a.id
            ).exists()
        )







# ==========================================================


    def test_analyzer_configuration_submit_verify_approve_lifecycle(self):
        self.client.force_authenticate(self.lab_a)

        submit = self.client.post(
            reverse("lab-analyzer-submit", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(submit.status_code, 200, submit.data)

        self.analyzer_a.refresh_from_db()
        self.assertEqual(
            self.analyzer_a.configuration_status,
            "pending_verification",
        )

        verify = self.client.post(
            reverse("lab-analyzer-verify", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(verify.status_code, 200, verify.data)

        self.analyzer_a.refresh_from_db()
        self.assertEqual(self.analyzer_a.configuration_status, "verified")
        self.assertEqual(self.analyzer_a.verified_by_id, self.lab_a.id)
        self.assertIsNotNone(self.analyzer_a.verified_at)

        self.client.force_authenticate(self.admin_a)
        approve = self.client.post(
            reverse("lab-analyzer-approve", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(approve.status_code, 200, approve.data)

        self.analyzer_a.refresh_from_db()
        self.assertEqual(self.analyzer_a.configuration_status, "approved")
        self.assertEqual(self.analyzer_a.approved_by_id, self.admin_a.id)
        self.assertIsNotNone(self.analyzer_a.approved_at)

    def test_analyzer_workflow_actions_enforce_roles_and_order(self):
        self.client.force_authenticate(self.doctor_a)
        doctor_submit = self.client.post(
            reverse("lab-analyzer-submit", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(doctor_submit.status_code, 403)

        self.client.force_authenticate(self.lab_a)
        premature_approval = self.client.post(
            reverse("lab-analyzer-approve", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(premature_approval.status_code, 403)

        self.client.force_authenticate(self.admin_a)
        admin_submit = self.client.post(
            reverse("lab-analyzer-submit", args=[self.analyzer_a.id]),
            {},
            format="json",
        )
        self.assertEqual(admin_submit.status_code, 403)

        self.analyzer_a.refresh_from_db()
        self.assertEqual(self.analyzer_a.configuration_status, "draft")


    def test_test_mapping_cannot_be_approved_before_analyzer(self):
        self.test_mapping_a.configuration_status = "verified"
        self.test_mapping_a.save(update_fields=["configuration_status"])

        self.client.force_authenticate(self.admin_a)
        response = self.client.post(
            reverse(
                "lab-analyzer-test-mapping-approve",
                args=[self.test_mapping_a.id],
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.test_mapping_a.refresh_from_db()
        self.assertEqual(
            self.test_mapping_a.configuration_status,
            "verified",
        )

    def test_parameter_mapping_cannot_be_approved_before_test_mapping(self):
        parameter_mapping = LabAnalyzerParameterMapping.objects.create(
            test_mapping=self.test_mapping_a,
            parameter=self.parameter_a,
            analyzer_parameter_code="HB",
            analyzer_parameter_name="Haemoglobin",
            analyzer_unit="g/dL",
            configuration_status="verified",
        )

        self.analyzer_a.configuration_status = "approved"
        self.analyzer_a.save(update_fields=["configuration_status"])

        self.client.force_authenticate(self.admin_a)
        response = self.client.post(
            reverse(
                "lab-analyzer-parameter-mapping-approve",
                args=[parameter_mapping.id],
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        parameter_mapping.refresh_from_db()
        self.assertEqual(
            parameter_mapping.configuration_status,
            "verified",
        )


    def test_editing_analyzer_resets_descendant_approvals(self):
        parameter_mapping = LabAnalyzerParameterMapping.objects.create(
            test_mapping=self.test_mapping_a,
            parameter=self.parameter_a,
            analyzer_parameter_code="HB",
            analyzer_parameter_name="Haemoglobin",
            analyzer_unit="g/dL",
            configuration_status="approved",
            approved_by=self.admin_a,
            approved_at=timezone.now(),
        )

        self.analyzer_a.configuration_status = "approved"
        self.analyzer_a.approved_by = self.admin_a
        self.analyzer_a.approved_at = timezone.now()
        self.analyzer_a.save()

        self.test_mapping_a.configuration_status = "approved"
        self.test_mapping_a.approved_by = self.admin_a
        self.test_mapping_a.approved_at = timezone.now()
        self.test_mapping_a.save()

        self.client.force_authenticate(self.lab_a)
        response = self.client.patch(
            reverse("lab-analyzer-detail", args=[self.analyzer_a.id]),
            {"name": "Analyzer A Updated"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)

        self.analyzer_a.refresh_from_db()
        self.test_mapping_a.refresh_from_db()
        parameter_mapping.refresh_from_db()

        for record in (
            self.analyzer_a,
            self.test_mapping_a,
            parameter_mapping,
        ):
            self.assertEqual(record.configuration_status, "draft")
            self.assertIsNone(record.approved_by_id)
            self.assertIsNone(record.approved_at)

        self.assertTrue(
            LabAnalyzerParameterMapping.objects.filter(
                pk=parameter_mapping.pk
            ).exists()
        )

    def test_editing_test_mapping_resets_parameter_approval(self):
        parameter_mapping = LabAnalyzerParameterMapping.objects.create(
            test_mapping=self.test_mapping_a,
            parameter=self.parameter_a,
            analyzer_parameter_code="HB",
            analyzer_parameter_name="Haemoglobin",
            analyzer_unit="g/dL",
            configuration_status="approved",
            approved_by=self.admin_a,
            approved_at=timezone.now(),
        )

        self.analyzer_a.configuration_status = "approved"
        self.analyzer_a.save(update_fields=["configuration_status"])

        self.test_mapping_a.configuration_status = "approved"
        self.test_mapping_a.save(update_fields=["configuration_status"])

        self.client.force_authenticate(self.lab_a)
        response = self.client.patch(
            reverse(
                "lab-analyzer-test-mapping-detail",
                args=[self.test_mapping_a.id],
            ),
            {"analyzer_test_code": "CBC-A-UPDATED"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)

        self.test_mapping_a.refresh_from_db()
        parameter_mapping.refresh_from_db()

        self.assertEqual(self.test_mapping_a.configuration_status, "draft")
        self.assertEqual(parameter_mapping.configuration_status, "draft")
        self.assertIsNone(parameter_mapping.approved_by_id)
        self.assertIsNone(parameter_mapping.approved_at)


# ANALYZER RESULT INTERPRETATION REGRESSION TESTS
# ==========================================================

class LabAnalyzerResultInterpretationTests(APITestCase):
    """
    Regression coverage for analyzer-specific result interpretation.

    All records created here belong to the isolated Django test database.
    No live laboratory orders, results, or reference ranges are modified.
    """

    @classmethod
    def setUpTestData(cls):
        from datetime import date, timedelta
        from apps.laboratory.models import (
            LabAnalyzer,
            LabAnalyzerTestMapping,
            LabAnalyzerParameterMapping,
            LabReferenceRange,
        )

        cls.facility = Facility.objects.create(
            name="Analyzer Interpretation Test Facility",
            facility_code="ANALYZER-INTERPRET-TEST",
            type="hospital",
        )

        cls.doctor = User.objects.create_user(
            email="staff-test-110@example.com",
            password="TestOnly-Password-123!",
            role="doctor",
            facility=cls.facility,
        )

        cls.admin = User.objects.create_user(
            email="staff-test-111@example.com",
            password="TestOnly-Password-123!",
            role="admin",
            facility=cls.facility,
        )

        today = date.today()
        cls.patient = Patient.objects.create(
            first_name="Analyzer",
            last_name="Interpretation",
            date_of_birth=today - timedelta(days=365 * 30),
            gender="M",
            national_id="ANALYZER-INTERPRET-001",
            created_by=cls.doctor,
        )

        cls.test = LabTest.objects.create(
            name="Analyzer Interpretation Test",
            code="ANALYZER-INTERPRET",
            category="General",
            specimen_type="Blood",
            unit="catalogue-test-unit",
            price="100.00",
        )

        cls.parameter = LabTestParameter.objects.create(
            test=cls.test,
            name="Measured Parameter",
            code="MEASURED",
            unit="catalogue-unit",
            active=True,
            result_type="numeric",
        )

        cls.encounter = Encounter.objects.create(
            patient=cls.patient,
            visit_number="ANALYZER-INTERPRET-VISIT",
            doctor=cls.doctor,
            facility=cls.facility,
            created_by=cls.doctor,
        )

        cls.order = LabOrder.objects.create(
            patient=cls.patient,
            encounter=cls.encounter,
            ordered_by=cls.doctor,
        )

        cls.analyzer_a = LabAnalyzer.objects.create(
            facility=cls.facility,
            name="Interpretation Analyzer A",
            manufacturer="Test Manufacturer",
            model="Model A",
            serial_number="INTERPRET-SERIAL-A",
            interface_type="manual",
            status="active",
            configuration_status="approved",
            created_by=cls.doctor,
        )

        cls.analyzer_b = LabAnalyzer.objects.create(
            facility=cls.facility,
            name="Interpretation Analyzer B",
            manufacturer="Test Manufacturer",
            model="Model B",
            serial_number="INTERPRET-SERIAL-B",
            interface_type="manual",
            status="active",
            configuration_status="approved",
            created_by=cls.doctor,
        )

        cls.test_mapping_a = LabAnalyzerTestMapping.objects.create(
            analyzer=cls.analyzer_a,
            test=cls.test,
            analyzer_test_code="TEST-A",
            analyzer_test_name="Analyzer A Test",
            configuration_status="approved",
        )

        cls.test_mapping_b = LabAnalyzerTestMapping.objects.create(
            analyzer=cls.analyzer_b,
            test=cls.test,
            analyzer_test_code="TEST-B",
            analyzer_test_name="Analyzer B Test",
            configuration_status="approved",
        )

        cls.parameter_mapping_a = LabAnalyzerParameterMapping.objects.create(
            test_mapping=cls.test_mapping_a,
            parameter=cls.parameter,
            analyzer_parameter_code="VALUE-A",
            analyzer_parameter_name="Analyzer A Value",
            analyzer_unit="analyzer-unit-A",
            configuration_status="approved",
        )

        cls.parameter_mapping_b = LabAnalyzerParameterMapping.objects.create(
            test_mapping=cls.test_mapping_b,
            parameter=cls.parameter,
            analyzer_parameter_code="VALUE-B",
            analyzer_parameter_name="Analyzer B Value",
            analyzer_unit="analyzer-unit-B",
            configuration_status="approved",
        )

        cls.order_item_a = LabOrderItem.objects.create(
            order=cls.order,
            test=cls.test,
            analyzer_test_mapping=cls.test_mapping_a,
        )

        cls.order_item_b = LabOrderItem.objects.create(
            order=cls.order,
            test=cls.test,
            analyzer_test_mapping=cls.test_mapping_b,
        )

        cls.result = LabResult.objects.create(
            order=cls.order,
            result_data={
                "VALUE-A": "5",
                "VALUE-B": "6",
                "MEASURED": "99",
            },
        )

        # A generic range must not override analyzer-specific ranges.
        cls.generic_range = LabReferenceRange.objects.create(
            parameter=cls.parameter,
            facility=cls.facility,
            sex="M",
            min_age_years=18,
            max_age_years=150,
            min_value="1",
            max_value="100",
            display_range="GENERIC RANGE",
            unit="catalogue-unit",
            is_approved=True,
        )

        cls.range_a = LabReferenceRange.objects.create(
            parameter=cls.parameter,
            facility=cls.facility,
            analyzer_parameter_mapping=cls.parameter_mapping_a,
            sex="M",
            min_age_years=18,
            max_age_years=150,
            min_value="4",
            max_value="6",
            critical_low="2",
            critical_high="8",
            display_range="ANALYZER A RANGE",
            unit="analyzer-unit-A",
            is_approved=True,
        )

        cls.range_b = LabReferenceRange.objects.create(
            parameter=cls.parameter,
            facility=cls.facility,
            analyzer_parameter_mapping=cls.parameter_mapping_b,
            sex="M",
            min_age_years=18,
            max_age_years=150,
            min_value="5",
            max_value="7",
            critical_low="2",
            critical_high="8",
            display_range="ANALYZER B RANGE",
            unit="analyzer-unit-B",
            is_approved=True,
        )

        cls.generic_provisional_range = LabReferenceRange.objects.create(
            parameter=cls.parameter,
            facility=cls.facility,
            sex="M",
            min_age_years=18,
            max_age_years=150,
            min_value="3",
            max_value="9",
            display_range="GENERIC PROVISIONAL",
            unit="generic-provisional-unit",
            notes="PROVISIONAL_DISPLAY_ONLY: test fixture",
            is_approved=False,
        )

    def get_parameter_results(self):
        return LabResultSerializer(self.result).data["parameter_results"]

    def get_entry_parameter(self, order_item):
        from apps.laboratory.serializers import LabOrderItemSerializer

        data = LabOrderItemSerializer(order_item).data
        return data["test_detail"]["parameters"][0]

    def test_valid_analyzer_mapping_falls_back_to_matching_generic_approved_range(self):
        # Remove Analyzer A's specific range to exercise generic fallback.
        self.range_a.is_active = False
        self.range_a.save(update_fields=["is_active"])

        # Generic fallback is permitted only when its unit matches exactly.
        self.generic_range.unit = "analyzer-unit-A"
        self.generic_range.save(update_fields=["unit"])

        parameter_a = self.get_entry_parameter(self.order_item_a)
        parameter_b = self.get_entry_parameter(self.order_item_b)

        self.assertEqual(
            parameter_a["reference_range"]["display_range"],
            "GENERIC RANGE",
        )
        self.assertEqual(parameter_a["reference_range"]["unit"], "analyzer-unit-A")

        # Analyzer B must continue using its own specific range.
        self.assertEqual(
            parameter_b["reference_range"]["display_range"],
            "ANALYZER B RANGE",
        )

    def test_nested_parameter_configuration_uses_each_order_items_analyzer(self):
        parameter_a = self.get_entry_parameter(self.order_item_a)
        parameter_b = self.get_entry_parameter(self.order_item_b)

        self.assertEqual(parameter_a["unit"], "analyzer-unit-A")
        self.assertEqual(parameter_b["unit"], "analyzer-unit-B")
        self.assertEqual(
            parameter_a["reference_range"]["display_range"],
            "ANALYZER A RANGE",
        )
        self.assertEqual(
            parameter_b["reference_range"]["display_range"],
            "ANALYZER B RANGE",
        )

        # The generic provisional interval must not leak into mapped orders.
        self.assertIsNone(parameter_a["provisional_decision_limit"])
        self.assertIsNone(parameter_b["provisional_decision_limit"])

    def test_unapproved_analyzer_range_is_excluded_from_clinical_decision_limits(self):
        from apps.laboratory.models import LabReferenceRange

        LabReferenceRange.objects.create(
            parameter=self.parameter,
            facility=self.facility,
            analyzer_parameter_mapping=self.parameter_mapping_a,
            sex="M",
            min_age_years=18,
            max_age_years=150,
            min_value="4",
            max_value="6",
            display_range="ANALYZER A PROVISIONAL",
            unit="analyzer-unit-A",
            notes="PROVISIONAL_DISPLAY_ONLY: analyzer A test fixture",
            is_approved=False,
        )

        parameter_a = self.get_entry_parameter(self.order_item_a)
        parameter_b = self.get_entry_parameter(self.order_item_b)

        self.assertEqual(
            parameter_a["reference_range"]["display_range"],
            "ANALYZER A RANGE",
        )
        self.assertEqual(
            parameter_b["reference_range"]["display_range"],
            "ANALYZER B RANGE",
        )
        # Analyzer A's mapped draft is display-only; the approved
        # reference_range above remains the clinical interpretation range.
        self.assertEqual(
            parameter_a["provisional_decision_limit"]["display_range"],
            "ANALYZER A PROVISIONAL",
        )
        self.assertEqual(
            parameter_a["provisional_decision_limit"]["label"],
            "PROVISIONAL - LAB REVIEW REQUIRED",
        )

        # Analyzer A's draft must not leak into Analyzer B.
        self.assertIsNone(parameter_b["provisional_decision_limit"])

    def test_inactive_analyzer_parameter_mapping_does_not_fall_back_to_generic(self):
        self.parameter_mapping_a.active = False
        self.parameter_mapping_a.save(update_fields=["active"])

        parameter_a = self.get_entry_parameter(self.order_item_a)

        self.assertIsNone(parameter_a["unit"])
        self.assertIsNone(parameter_a["reference_range"])
        self.assertIsNone(parameter_a["provisional_decision_limit"])

    def test_draft_parameter_mapping_cannot_supply_entry_unit_or_range(self):
        self.parameter_mapping_a.configuration_status = "draft"
        self.parameter_mapping_a.save(update_fields=["configuration_status"])

        parameter_a = self.get_entry_parameter(self.order_item_a)

        self.assertIsNone(parameter_a["unit"])
        self.assertIsNone(parameter_a["reference_range"])
        self.assertIsNone(parameter_a["provisional_decision_limit"])

    def test_draft_parameter_mapping_cannot_supply_saved_result_interpretation(self):
        self.result.result_data = {
            "VALUE-A": "2",
            "VALUE-B": "8",
            "MEASURED": "99",
        }
        self.result.save(update_fields=["result_data"])

        self.parameter_mapping_a.configuration_status = "draft"
        self.parameter_mapping_a.save(update_fields=["configuration_status"])

        rows = self.get_parameter_results()
        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )

        # Preserve the historical result value, but do not interpret it
        # through an unapproved analyzer parameter mapping.
        self.assertEqual(row_a["input_value"], "2")
        self.assertIsNone(row_a["analyzer_parameter_mapping_id"])
        self.assertIsNone(row_a["analyzer_parameter_code"])
        self.assertIsNone(row_a["normal_range"])
        self.assertEqual(row_a["flag"], "-")

    def test_draft_test_mapping_cannot_activate_analyzer_interpretation(self):
        self.test_mapping_a.configuration_status = "draft"
        self.test_mapping_a.save(update_fields=["configuration_status"])

        parameter_a = self.get_entry_parameter(self.order_item_a)
        self.assertIsNone(parameter_a["unit"])
        self.assertIsNone(parameter_a["reference_range"])
        self.assertIsNone(parameter_a["provisional_decision_limit"])

        rows = self.get_parameter_results()
        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )

        self.assertIsNone(row_a["analyzer_parameter_mapping_id"])
        self.assertIsNone(row_a["analyzer_parameter_code"])
        self.assertIsNone(row_a["normal_range"])
        self.assertEqual(row_a["flag"], "-")

    def test_unassigned_order_item_uses_only_generic_reference_ranges(self):
        from apps.laboratory.serializers import LabOrderItemSerializer

        unassigned_order = LabOrder.objects.create(
            patient=self.patient,
            encounter=self.encounter,
            ordered_by=self.doctor,
        )
        unassigned_item = LabOrderItem.objects.create(
            order=unassigned_order,
            test=self.test,
        )

        parameter = self.get_entry_parameter(unassigned_item)

        self.assertEqual(parameter["unit"], "catalogue-unit")
        self.assertEqual(
            parameter["reference_range"]["display_range"],
            "GENERIC RANGE",
        )
        self.assertIsNone(parameter["provisional_decision_limit"])


    def test_saved_results_use_each_approved_analyzer_range_and_critical_limits(self):
        self.result.result_data = {
            "VALUE-A": "2",
            "VALUE-B": "8",
            "MEASURED": "99",
        }
        self.result.save(update_fields=["result_data"])

        rows = self.get_parameter_results()
        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertEqual(row_a["normal_range"], "ANALYZER A RANGE")
        self.assertEqual(row_a["flag"], "CRITICAL_LOW")
        self.assertEqual(row_a["min_value"], "4.0000")
        self.assertEqual(row_a["max_value"], "6.0000")

        self.assertEqual(row_b["normal_range"], "ANALYZER B RANGE")
        self.assertEqual(row_b["flag"], "CRITICAL_HIGH")
        self.assertEqual(row_b["min_value"], "5.0000")
        self.assertEqual(row_b["max_value"], "7.0000")

    def test_saved_mapped_result_does_not_fall_back_to_generic_range(self):
        # Make the generic range's unit match Analyzer A deliberately.
        # This ensures the test detects an incorrect generic-range fallback.
        self.generic_range.unit = "analyzer-unit-A"
        self.generic_range.save(update_fields=["unit"])

        self.range_a.is_active = False
        self.range_a.save(update_fields=["is_active"])

        self.result.result_data = {
            "VALUE-A": "2",
            "VALUE-B": "6",
            "MEASURED": "99",
        }
        self.result.save(update_fields=["result_data"])

        rows = self.get_parameter_results()
        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )

        self.assertEqual(row_a["input_value"], "2")
        self.assertIsNone(row_a["normal_range"])
        self.assertEqual(row_a["flag"], "-")

    def test_unassigned_saved_result_uses_approved_generic_range(self):
        unassigned_order = LabOrder.objects.create(
            patient=self.patient,
            encounter=self.encounter,
            ordered_by=self.doctor,
        )
        unassigned_item = LabOrderItem.objects.create(
            order=unassigned_order,
            test=self.test,
        )
        unassigned_result = LabResult.objects.create(
            order=unassigned_order,
            result_data={"MEASURED": "50"},
        )

        rows = LabResultSerializer(unassigned_result).data["parameter_results"]
        row = next(
            item for item in rows
            if item["order_item_id"] == unassigned_item.id
        )

        self.assertEqual(row["input_value"], "50")
        self.assertEqual(row["normal_range"], "GENERIC RANGE")
        self.assertEqual(row["flag"], "NORMAL")

    def test_analyzer_values_take_precedence_over_catalogue_value(self):
        rows = self.get_parameter_results()

        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertEqual(row_a["input_value"], "5")
        self.assertEqual(row_b["input_value"], "6")
        self.assertNotEqual(row_a["input_value"], "99")
        self.assertNotEqual(row_b["input_value"], "99")

    def test_each_analyzer_uses_its_own_approved_range_and_unit(self):
        rows = self.get_parameter_results()

        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertEqual(row_a["normal_range"], "ANALYZER A RANGE")
        self.assertEqual(row_b["normal_range"], "ANALYZER B RANGE")
        self.assertEqual(row_a["unit"], "analyzer-unit-A")
        self.assertEqual(row_b["unit"], "analyzer-unit-B")
        self.assertNotEqual(row_a["normal_range"], "GENERIC RANGE")
        self.assertNotEqual(row_b["normal_range"], "GENERIC RANGE")

    def test_duplicate_catalogue_order_items_are_preserved_separately(self):
        rows = self.get_parameter_results()

        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {row["order_item_id"] for row in rows},
            {self.order_item_a.id, self.order_item_b.id},
        )
        self.assertEqual(
            {row["analyzer_parameter_code"] for row in rows},
            {"VALUE-A", "VALUE-B"},
        )

    def test_inactive_parameter_mapping_does_not_fall_back_to_generic_range(self):
        self.parameter_mapping_b.active = False
        self.parameter_mapping_b.save(update_fields=["active"])

        rows = self.get_parameter_results()
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertIsNone(row_b["analyzer_parameter_mapping_id"])
        self.assertIsNone(row_b["normal_range"])
        self.assertIsNone(row_b["provisional_decision_limit"])

    def test_inactive_test_mapping_does_not_fall_back_to_generic_range(self):
        self.test_mapping_b.active = False
        self.test_mapping_b.save(update_fields=["active"])

        rows = self.get_parameter_results()
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertIsNone(row_b["analyzer_parameter_mapping_id"])
        self.assertIsNone(row_b["normal_range"])
        self.assertIsNone(row_b["provisional_decision_limit"])

    def test_saved_results_exclude_parameters_not_supported_by_each_analyzer(self):
        unsupported = LabTestParameter.objects.create(
            test=self.test,
            name="Unsupported Catalogue Parameter",
            code="UNSUPPORTED",
            unit="catalogue-only-unit",
            active=True,
            result_type="numeric",
        )

        rows = self.get_parameter_results()

        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {row["parameter_id"] for row in rows},
            {self.parameter.id},
        )
        self.assertNotIn(
            unsupported.id,
            {row["parameter_id"] for row in rows},
        )


    def test_mapped_order_rejects_unsupported_catalogue_parameter(self):
        unsupported = LabTestParameter.objects.create(
            test=self.test,
            name="Unsupported Validation Parameter",
            code="UNSUPPORTED_VALIDATION",
            unit="catalogue-unit",
            active=True,
            result_type="numeric",
        )

        serializer = LabResultSerializer(
            instance=self.result,
            data={
                "result_data": {
                    unsupported.code: "7",
                },
            },
            partial=True,
        )

        self.assertFalse(
            serializer.is_valid(),
            "A mapped order must not accept an unmapped catalogue parameter.",
        )

    def test_mapped_order_accepts_configured_analyzer_parameter_code(self):
        serializer = LabResultSerializer(
            instance=self.result,
            data={
                "result_data": {
                    self.parameter_mapping_a.analyzer_parameter_code: "5",
                },
            },
            partial=True,
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_cross_facility_analyzer_mapping_is_not_interpreted(self):
        other_facility = Facility.objects.create(
            name="Other Analyzer Facility",
            facility_code="OTHER-ANALYZER-FACILITY",
            type="hospital",
        )

        self.analyzer_a.facility = other_facility
        self.analyzer_a.save(update_fields=["facility"])

        rows = self.get_parameter_results()

        self.assertEqual(
            {row["order_item_id"] for row in rows},
            {self.order_item_b.id},
        )
        self.assertNotIn(
            self.order_item_a.id,
            {row["order_item_id"] for row in rows},
        )

    def test_critical_thresholds_are_inclusive(self):
        self.result.result_data = {
            "VALUE-A": "2",
            "VALUE-B": "8",
        }
        self.result.save(update_fields=["result_data"])

        rows = self.get_parameter_results()

        row_a = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_a.id
        )
        row_b = next(
            row for row in rows
            if row["order_item_id"] == self.order_item_b.id
        )

        self.assertEqual(row_a["flag"], "CRITICAL_LOW")
        self.assertEqual(row_b["flag"], "CRITICAL_HIGH")

# ==========================================================
    def _prepare_analyzer_verification(self, result_data, mark_required=True):
        self.parameter_mapping_a.required_for_verification = mark_required
        self.parameter_mapping_a.save(update_fields=["required_for_verification"])

        self.parameter_mapping_b.required_for_verification = mark_required
        self.parameter_mapping_b.save(update_fields=["required_for_verification"])

        self.order.status = "processing"
        self.order.save(update_fields=["status"])

        self.result.result_data = result_data
        self.result.save(update_fields=["result_data"])

        self.client.force_authenticate(self.admin)

    def test_analyzer_verification_blocks_missing_required_mapping_value(self):
        self._prepare_analyzer_verification({
            "VALUE-B": "6",
            "MEASURED": "99",
        })

        response = self.client.patch(
            reverse("lab-result-verify", args=[self.result.id]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("missing_parameters", response.data)
        self.assertIn("Measured Parameter", response.data["missing_parameters"])

    def test_analyzer_verification_accepts_numeric_zero(self):
        self._prepare_analyzer_verification({
            "VALUE-A": "0",
            "VALUE-B": "6",
            "MEASURED": "99",
        })

        response = self.client.patch(
            reverse("lab-result-verify", args=[self.result.id]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)


    def test_analyzer_verification_accepts_approved_mappings_without_required_flags(self):
        self._prepare_analyzer_verification({
            "VALUE-A": "5",
            "VALUE-B": "6",
            "MEASURED": "99",
        }, mark_required=False)

        response = self.client.patch(
            reverse("lab-result-verify", args=[self.result.id]),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)


# AUTOMATIC FACILITY-SCOPED ANALYSER ASSIGNMENT TESTS
# ==========================================================

class LabOrderAnalyzerAutoAssignmentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.laboratory.models import (
            LabAnalyzer,
            LabAnalyzerTestMapping,
        )

        cls.facility_a = Facility.objects.create(
            name="Auto Analyzer Facility A",
            facility_code="AUTO-ANALYZER-A",
            type="hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Auto Analyzer Facility B",
            facility_code="AUTO-ANALYZER-B",
            type="hospital",
        )

        cls.doctor_a = User.objects.create_user(
            email="auto-staff-test-108@example.com",
            password="TestOnly-Password-123!",
            role="doctor",
            facility=cls.facility_a,
        )
        cls.doctor_b = User.objects.create_user(
            email="staff-test-113@example.com",
            password="TestOnly-Password-123!",
            role="doctor",
            facility=cls.facility_a,
        )
        cls.doctor_other = User.objects.create_user(
            email="staff-test-114@example.com",
            password="TestOnly-Password-123!",
            role="doctor",
            facility=cls.facility_b,
        )

        cls.patient_a = Patient.objects.create(
            first_name="Auto",
            last_name="PatientA",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="AUTO-ANALYZER-PATIENT-A",
            created_by=cls.doctor_a,
        )
        cls.patient_b = Patient.objects.create(
            first_name="Auto",
            last_name="PatientB",
            date_of_birth=date(1991, 1, 1),
            gender="F",
            national_id="AUTO-ANALYZER-PATIENT-B",
            created_by=cls.doctor_b,
        )
        cls.patient_other = Patient.objects.create(
            first_name="Auto",
            last_name="PatientOther",
            date_of_birth=date(1992, 1, 1),
            gender="F",
            national_id="AUTO-ANALYZER-PATIENT-OTHER",
            created_by=cls.doctor_other,
        )

        
        cls.encounter_a = Encounter.objects.create(
            patient=cls.patient_a,
            visit_number="AUTO-ANALYZER-VISIT-A",
            doctor=cls.doctor_a,
            created_by=cls.doctor_a,
            facility=cls.facility_a,
        )
        cls.encounter_b = Encounter.objects.create(
            patient=cls.patient_b,
            visit_number="AUTO-ANALYZER-VISIT-B",
            doctor=cls.doctor_b,
            created_by=cls.doctor_b,
            facility=cls.facility_a,
        )
        cls.encounter_other = Encounter.objects.create(
            patient=cls.patient_other,
            visit_number="AUTO-ANALYZER-VISIT-OTHER",
            doctor=cls.doctor_other,
            created_by=cls.doctor_other,
            facility=cls.facility_b,
        )

        cls.cbc_test = LabTest.objects.create(
            name="Automatic Assignment CBC",
            code="AUTO-CBC",
            category="Haematology",
            specimen_type="Blood",
            price="100.00",
        )
        cls.unmapped_test = LabTest.objects.create(
            name="Automatic Assignment Unmapped Test",
            code="AUTO-UNMAPPED",
            category="Chemistry",
            specimen_type="Blood",
            price="100.00",
        )

        cls.analyzer_a = LabAnalyzer.objects.create(
            facility=cls.facility_a,
            name="Automatic Analyzer A",
            manufacturer="Test Manufacturer",
            model="Test Model A",
            serial_number="AUTO-ANALYZER-SERIAL-A",
            interface_type="manual",
            status="active",
            active=True,
            configuration_status="approved",
            created_by=cls.doctor_a,
        )
        cls.analyzer_other = LabAnalyzer.objects.create(
            facility=cls.facility_b,
            name="Automatic Analyzer Other Facility",
            manufacturer="Test Manufacturer",
            model="Test Model B",
            serial_number="AUTO-ANALYZER-SERIAL-B",
            interface_type="manual",
            status="active",
            active=True,
            configuration_status="approved",
            created_by=cls.doctor_other,
        )

        cls.mapping_a = LabAnalyzerTestMapping.objects.create(
            analyzer=cls.analyzer_a,
            test=cls.cbc_test,
            analyzer_test_code="AUTO-CBC-A",
            active=True,
            configuration_status="approved",
        )
        cls.mapping_other = LabAnalyzerTestMapping.objects.create(
            analyzer=cls.analyzer_other,
            test=cls.cbc_test,
            analyzer_test_code="AUTO-CBC-OTHER",
            active=True,
            configuration_status="approved",
        )

    def create_order(self, encounter, test=None, mapping=None):
        from apps.laboratory.serializers import LabOrderSerializer

        item = {"test": (test or self.cbc_test).pk}
        if mapping is not None:
            item["analyzer_test_mapping"] = mapping.pk

        serializer = LabOrderSerializer(
            data={
                "encounter": encounter.pk,
                "items": [item],
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        return serializer.save(
            patient=encounter.patient,
            ordered_by=encounter.doctor,
        )

    def test_single_active_analyzer_is_assigned_automatically(self):
        order = self.create_order(self.encounter_a)

        item = order.items.get(test=self.cbc_test)
        self.assertEqual(
            item.analyzer_test_mapping_id,
            self.mapping_a.id,
        )

    def test_same_facility_mapping_is_reused_for_different_doctors_and_patients(self):
        order_a = self.create_order(self.encounter_a)
        order_b = self.create_order(self.encounter_b)

        item_a = order_a.items.get(test=self.cbc_test)
        item_b = order_b.items.get(test=self.cbc_test)

        self.assertEqual(item_a.analyzer_test_mapping_id, self.mapping_a.id)
        self.assertEqual(item_b.analyzer_test_mapping_id, self.mapping_a.id)
        self.assertNotEqual(order_a.patient_id, order_b.patient_id)

    def test_assignment_uses_the_encounter_facility_mapping(self):
        order_a = self.create_order(self.encounter_a)
        order_b = self.create_order(self.encounter_other)

        item_a = order_a.items.get(test=self.cbc_test)
        item_b = order_b.items.get(test=self.cbc_test)

        self.assertEqual(item_a.analyzer_test_mapping_id, self.mapping_a.id)
        self.assertEqual(
            item_b.analyzer_test_mapping_id,
            self.mapping_other.id,
        )
        self.assertNotEqual(
            item_b.analyzer_test_mapping.analyzer.facility_id,
            self.facility_a.id,
        )

    def test_draft_analyzer_is_not_assigned_automatically(self):
        self.analyzer_a.configuration_status = "draft"
        self.analyzer_a.save(update_fields=["configuration_status"])

        order = self.create_order(self.encounter_a)
        item = order.items.get(test=self.cbc_test)

        self.assertIsNone(item.analyzer_test_mapping_id)

    def test_draft_test_mapping_is_not_assigned_automatically(self):
        self.mapping_a.configuration_status = "draft"
        self.mapping_a.save(update_fields=["configuration_status"])

        order = self.create_order(self.encounter_a)
        item = order.items.get(test=self.cbc_test)

        self.assertIsNone(item.analyzer_test_mapping_id)

    def test_explicit_unapproved_mapping_is_rejected(self):
        from apps.laboratory.serializers import LabOrderSerializer

        self.mapping_a.configuration_status = "draft"
        self.mapping_a.save(update_fields=["configuration_status"])

        serializer = LabOrderSerializer(
            data={
                "encounter": self.encounter_a.pk,
                "items": [{
                    "test": self.cbc_test.pk,
                    "analyzer_test_mapping": self.mapping_a.pk,
                }],
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("items", serializer.errors)

    def test_no_eligible_analyzer_leaves_item_unassigned(self):
        order = self.create_order(
            self.encounter_a,
            test=self.unmapped_test,
        )

        item = order.items.get(test=self.unmapped_test)
        self.assertIsNone(item.analyzer_test_mapping_id)

    def test_inactive_analyzer_is_never_assigned(self):
        self.analyzer_a.active = False
        self.analyzer_a.save(update_fields=["active"])

        order = self.create_order(self.encounter_a)
        item = order.items.get(test=self.cbc_test)

        self.assertIsNone(item.analyzer_test_mapping_id)

    def test_multiple_active_analyzers_require_explicit_selection(self):
        from apps.laboratory.models import LabAnalyzer, LabAnalyzerTestMapping
        from rest_framework.exceptions import ValidationError
        from apps.laboratory.serializers import LabOrderSerializer

        analyzer_extra = LabAnalyzer.objects.create(
            facility=self.facility_a,
            name="Automatic Analyzer A2",
            manufacturer="Test Manufacturer",
            model="Test Model A2",
            serial_number="AUTO-ANALYZER-SERIAL-A2",
            interface_type="manual",
            status="active",
            active=True,
            configuration_status="approved",
            created_by=self.doctor_a,
        )
        LabAnalyzerTestMapping.objects.create(
            analyzer=analyzer_extra,
            test=self.cbc_test,
            analyzer_test_code="AUTO-CBC-A2",
            active=True,
            configuration_status="approved",
        )

        serializer = LabOrderSerializer(
            data={
                "encounter": self.encounter_a.pk,
                "items": [{"test": self.cbc_test.pk}],
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        with self.assertRaises(ValidationError):
            serializer.save(
                patient=self.encounter_a.patient,
                ordered_by=self.doctor_a,
            )

        self.assertFalse(
            LabOrder.objects.filter(encounter=self.encounter_a).exists()
        )

    def test_explicit_valid_mapping_is_preserved(self):
        order = self.create_order(
            self.encounter_a,
            mapping=self.mapping_a,
        )

        item = order.items.get(test=self.cbc_test)
        self.assertEqual(
            item.analyzer_test_mapping_id,
            self.mapping_a.id,
        )

    def test_explicit_mapping_from_another_facility_is_rejected(self):
        from apps.laboratory.serializers import LabOrderSerializer

        serializer = LabOrderSerializer(
            data={
                "encounter": self.encounter_a.pk,
                "items": [{
                    "test": self.cbc_test.pk,
                    "analyzer_test_mapping": self.mapping_other.pk,
                }],
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("items", serializer.errors)

    def test_existing_unmapped_order_is_not_backfilled(self):
        old_order = LabOrder.objects.create(
            patient=self.patient_a,
            encounter=self.encounter_a,
            ordered_by=self.doctor_a,
        )
        old_item = LabOrderItem.objects.create(
            order=old_order,
            test=self.cbc_test,
        )

        new_order = self.create_order(self.encounter_b)

        old_item.refresh_from_db()
        new_item = new_order.items.get(test=self.cbc_test)

        self.assertIsNone(old_item.analyzer_test_mapping_id)
        self.assertEqual(
            new_item.analyzer_test_mapping_id,
            self.mapping_a.id,
        )
