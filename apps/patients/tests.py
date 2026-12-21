from datetime import date
from unittest.mock import patch
from django.utils import timezone

from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import AuditLog, Facility, User, UserAccessGrant
from apps.patients.models import Patient, PatientFacilityRegistration


class PatientApiSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.facility = Facility.objects.create(
            name="Patients Security Test Facility",
            facility_code="PAT-SEC-TEST",
            type="hospital",
        )

        self.user = User.objects.create_user(
            email="patient-staff-test-54@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility,
        )
        self.other_user = User.objects.create_user(
            email="other-staff-test-54@example.com",
            password="Strong-Test-Password-123!",
            role="nurse",
            facility=self.facility,
        )

        for grant_user in (self.user, self.other_user):
            for action in ("view", "create", "update"):
                UserAccessGrant.objects.create(
                    facility=self.facility,
                    user=grant_user,
                    module="patients",
                    action=action,
                    granted_by=self.user,
                )

        self.client.force_authenticate(user=self.user)

    def valid_patient_payload(self, national_id="PATIENT-SECURITY-001"):
        return {
            "first_name": "Test",
            "middle_name": "",
            "last_name": "Patient",
            "date_of_birth": "1990-05-15",
            "gender": "F",
            "phone": "0000000001",
            "address": "Test address",
            "national_id": national_id,
        }

    def test_registration_sets_creator_from_authenticated_user(self):
        payload = self.valid_patient_payload()
        payload["created_by"] = self.other_user.id

        response = self.client.post(
            "/api/v1/patients/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        patient = Patient.objects.get(pk=response.data["id"])
        self.assertEqual(patient.created_by_id, self.user.id)
        registration = PatientFacilityRegistration.objects.get(patient=patient)
        self.assertEqual(registration.facility_id, self.facility.id)
        self.assertEqual(registration.registered_by_id, self.user.id)

    def test_registration_does_not_accept_forged_patient_number(self):
        payload = self.valid_patient_payload()
        payload["patient_number"] = "PT999999"

        response = self.client.post(
            "/api/v1/patients/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        patient = Patient.objects.get(pk=response.data["id"])
        self.assertRegex(
            patient.patient_number,
            r"^\d{3,}/\d{2}$",
        )
        self.assertNotEqual(patient.patient_number, "PT999999")

    def test_patient_numbers_increment_sequentially(self):
        year_suffix = str(timezone.localdate().year)[-2:]

        existing = Patient.objects.filter(
            patient_number__endswith=f"/{year_suffix}"
        ).values_list("patient_number", flat=True)

        highest = max(
            (
                int(number.partition("/")[0])
                for number in existing
                if number.partition("/")[0].isdigit()
            ),
            default=0,
        )

        first = Patient.objects.create(
            first_name="Sequence",
            last_name="First",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="PATIENT-SEQUENCE-FIRST",
            created_by=self.user,
        )

        second = Patient.objects.create(
            first_name="Sequence",
            last_name="Second",
            date_of_birth=date(1990, 1, 1),
            gender="F",
            national_id="PATIENT-SEQUENCE-SECOND",
            created_by=self.user,
        )

        self.assertEqual(
            first.patient_number,
            f"{highest + 1:03d}/{year_suffix}",
        )
        self.assertEqual(
            second.patient_number,
            f"{highest + 2:03d}/{year_suffix}",
        )

    def test_new_year_has_an_independent_sequence(self):
        with patch(
            "apps.patients.models.timezone.localdate",
            return_value=date(2099, 1, 2),
        ):
            patient = Patient.objects.create(
                first_name="New",
                last_name="Year",
                date_of_birth=date(1990, 1, 1),
                gender="M",
                national_id="PATIENT-NEW-YEAR-2099",
                created_by=self.user,
            )

        existing = Patient.objects.filter(
            patient_number__endswith="/99"
        ).exclude(pk=patient.pk).values_list(
            "patient_number", flat=True
        )

        highest = max(
            (
                int(number.partition("/")[0])
                for number in existing
                if number.partition("/")[0].isdigit()
            ),
            default=0,
        )

        self.assertEqual(
            patient.patient_number,
            f"{highest + 1:03d}/99",
        )

    def test_patient_number_and_audit_fields_are_read_only_on_update(self):
        patient = Patient.objects.create(
            first_name="Original",
            last_name="Patient",
            date_of_birth=date(1990, 5, 15),
            gender="F",
            national_id="PATIENT-SECURITY-002",
            created_by=self.user,
        )
        PatientFacilityRegistration.objects.create(
            patient=patient,
            facility=self.facility,
            registered_by=self.user,
        )
        original_number = patient.patient_number
        original_creator_id = patient.created_by_id
        original_created_at = patient.created_at

        response = self.client.patch(
            f"/api/v1/patients/{patient.id}/",
            {
                "first_name": "Corrected",
                "patient_number": "PT888888",
                "created_by": self.other_user.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        patient.refresh_from_db()
        self.assertEqual(patient.first_name, "Corrected")
        self.assertEqual(patient.patient_number, original_number)
        self.assertEqual(patient.created_by_id, original_creator_id)
        self.assertEqual(patient.created_at, original_created_at)


    def test_patient_list_only_includes_active_registrations_at_user_facility(self):
        registered_patient = Patient.objects.create(
            first_name="Registered",
            last_name="Here",
            date_of_birth=date(1990, 1, 1),
            gender="F",
            national_id="PATIENT-REGISTERED-HERE",
            created_by=self.user,
        )
        PatientFacilityRegistration.objects.create(
            patient=registered_patient,
            facility=self.facility,
            registered_by=self.user,
        )

        unregistered_patient = Patient.objects.create(
            first_name="Unregistered",
            last_name="Here",
            date_of_birth=date(1991, 1, 1),
            gender="M",
            national_id="PATIENT-UNREGISTERED-HERE",
            created_by=self.user,
        )

        other_facility = Facility.objects.create(
            name="Other Patient Test Facility",
            facility_code="PAT-OTHER-TEST",
            type="hospital",
        )
        other_facility_patient = Patient.objects.create(
            first_name="Registered",
            last_name="Elsewhere",
            date_of_birth=date(1992, 1, 1),
            gender="F",
            national_id="PATIENT-OTHER-FACILITY",
            created_by=self.other_user,
        )
        PatientFacilityRegistration.objects.create(
            patient=other_facility_patient,
            facility=other_facility,
            registered_by=self.other_user,
        )

        response = self.client.get("/api/v1/patients/")

        self.assertEqual(response.status_code, 200, response.data)
        rows = (
            response.data["results"]
            if isinstance(response.data, dict) and "results" in response.data
            else response.data
        )
        returned_ids = {row["id"] for row in rows}

        self.assertIn(registered_patient.id, returned_ids)
        self.assertNotIn(unregistered_patient.id, returned_ids)
        self.assertNotIn(other_facility_patient.id, returned_ids)

    def test_patient_detail_from_another_facility_is_not_accessible(self):
        other_facility = Facility.objects.create(
            name="Patient Detail Other Facility",
            facility_code="PAT-DETAIL-OTHER",
            type="hospital",
        )
        patient = Patient.objects.create(
            first_name="Other",
            last_name="Facility",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="PATIENT-DETAIL-OTHER",
            created_by=self.other_user,
        )
        PatientFacilityRegistration.objects.create(
            patient=patient,
            facility=other_facility,
            registered_by=self.other_user,
        )

        response = self.client.get(f"/api/v1/patients/{patient.id}/")

        self.assertEqual(response.status_code, 404, response.data)

    def test_patient_access_requires_explicit_view_grant(self):
        UserAccessGrant.objects.filter(
            user=self.user,
            facility=self.facility,
            module="patients",
            action="view",
        ).delete()

        response = self.client.get("/api/v1/patients/")

        self.assertEqual(response.status_code, 403, response.data)
    def test_unauthenticated_requests_are_denied(self):
        self.client.force_authenticate(user=None)

        list_response = self.client.get("/api/v1/patients/")
        self.assertIn(list_response.status_code, (401, 403))

        create_response = self.client.post(
            "/api/v1/patients/",
            self.valid_patient_payload(
                national_id="PATIENT-UNAUTH-001"
            ),
            format="json",
        )
        self.assertIn(create_response.status_code, (401, 403))

        self.assertFalse(
            Patient.objects.filter(
                national_id="PATIENT-UNAUTH-001"
            ).exists()
        )
    def test_permanent_patient_deletion_is_blocked(self):
        patient = Patient.objects.create(
            first_name="Protected",
            last_name="Patient",
            date_of_birth=date(1985, 3, 20),
            gender="M",
            national_id="PATIENT-SECURITY-003",
            created_by=self.user,
        )

        response = self.client.delete(
            f"/api/v1/patients/{patient.id}/"
        )

        self.assertEqual(response.status_code, 405, response.data)
        self.assertTrue(Patient.objects.filter(pk=patient.id).exists())
    def test_registration_without_facility_is_rejected_without_creating_patient(self):
        user_without_facility = User.objects.create_user(
            email="staff-test-117@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=None,
        )
        self.client.force_authenticate(user=user_without_facility)

        response = self.client.post(
            "/api/v1/patients/",
            self.valid_patient_payload(
                national_id="PATIENT-NO-FACILITY-001"
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            Patient.objects.filter(
                national_id="PATIENT-NO-FACILITY-001"
            ).exists()
        )
        self.assertFalse(
            PatientFacilityRegistration.objects.filter(
                registered_by=user_without_facility
            ).exists()
        )

    def grant_discovery_access(self, user=None):
        user = user or self.user
        return UserAccessGrant.objects.create(
            facility=self.facility,
            user=user,
            module="patients",
            action="discover",
            granted_by=self.user,
        )

    def create_patient_registered_elsewhere(self):
        other_facility = Facility.objects.create(
            name="Network Discovery Other Facility",
            facility_code="PAT-DISC-OTHER",
            type="hospital",
        )
        patient = Patient.objects.create(
            first_name="Network",
            middle_name="Identity",
            last_name="Patient",
            date_of_birth=date(1988, 7, 9),
            gender="F",
            phone="0000000002",
            address="Private address",
            national_id="PAT-DISCOVERY-NATIONAL-001",
            created_by=self.user,
        )
        PatientFacilityRegistration.objects.create(
            patient=patient,
            facility=other_facility,
            registered_by=self.user,
        )
        return patient, other_facility

    def test_discovery_requires_separate_discover_grant(self):
        response = self.client.get(
            "/api/v1/patients/discover/",
            {
                "patient_number": "NONMATCHING-001",
                "purpose": "continuity_of_care",
            },
        )

        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            AuditLog.objects.filter(
                action="patient_identity_discovery"
            ).exists()
        )

    def test_discovery_finds_exact_cross_facility_identity(self):
        patient, _ = self.create_patient_registered_elsewhere()
        self.grant_discovery_access()

        registration_count_before = PatientFacilityRegistration.objects.filter(
            patient=patient
        ).count()

        response = self.client.get(
            "/api/v1/patients/discover/",
            {
                "patient_number": patient.patient_number,
                "purpose": "continuity_of_care",
            },
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["results"]), 1)

        result = response.data["results"][0]
        self.assertEqual(result["id"], patient.id)
        self.assertEqual(result["patient_number"], patient.patient_number)
        self.assertEqual(result["first_name"], "Network")
        self.assertEqual(result["middle_name"], "Identity")
        self.assertEqual(result["last_name"], "Patient")
        self.assertEqual(result["gender"], "F")
        self.assertEqual(
            set(result.keys()),
            {
                "id", "patient_number", "first_name", "middle_name",
                "last_name", "date_of_birth", "gender",
            },
        )

        self.assertNotIn("national_id", result)
        self.assertNotIn("phone", result)
        self.assertNotIn("address", result)

        registration_count_after = PatientFacilityRegistration.objects.filter(
            patient=patient
        ).count()
        self.assertEqual(registration_count_after, registration_count_before)
        self.assertFalse(
            PatientFacilityRegistration.objects.filter(
                patient=patient,
                facility=self.facility,
            ).exists()
        )

        audit = AuditLog.objects.get(
            facility=self.facility,
            user=self.user,
            action="patient_identity_discovery",
            model="Patient",
        )
        self.assertIsNone(audit.object_id)
        self.assertEqual(
            audit.metadata,
            {
                "purpose": "continuity_of_care",
                "search_type": "patient_number",
                "result_count": 1,
            },
        )
        self.assertNotIn(patient.patient_number, str(audit.metadata))
        self.assertNotIn(patient.national_id, str(audit.metadata))

    def test_discovery_supports_exact_national_id_without_returning_it(self):
        patient, _ = self.create_patient_registered_elsewhere()
        self.grant_discovery_access()

        response = self.client.get(
            "/api/v1/patients/discover/",
            {
                "national_id": patient.national_id,
                "purpose": "referral",
            },
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"][0]["id"], patient.id)
        self.assertNotIn(
            "national_id",
            response.data["results"][0],
        )

        audit = AuditLog.objects.get(
            action="patient_identity_discovery",
            user=self.user,
        )
        self.assertEqual(audit.metadata["search_type"], "national_id")
        self.assertNotIn(patient.national_id, str(audit.metadata))

    def test_discovery_rejects_missing_or_multiple_identifiers(self):
        self.grant_discovery_access()

        missing = self.client.get(
            "/api/v1/patients/discover/",
            {"purpose": "continuity_of_care"},
        )
        both = self.client.get(
            "/api/v1/patients/discover/",
            {
                "patient_number": "PAT-001",
                "national_id": "NATIONAL-001",
                "purpose": "continuity_of_care",
            },
        )

        self.assertEqual(missing.status_code, 400, missing.data)
        self.assertEqual(both.status_code, 400, both.data)

    def test_discovery_requires_valid_purpose_and_other_explanation(self):
        self.grant_discovery_access()
        base = {"patient_number": "NO-MATCH-001"}

        missing_purpose = self.client.get(
            "/api/v1/patients/discover/",
            base,
        )
        invalid_purpose = self.client.get(
            "/api/v1/patients/discover/",
            {**base, "purpose": "unspecified"},
        )
        missing_explanation = self.client.get(
            "/api/v1/patients/discover/",
            {**base, "purpose": "other"},
        )
        valid_other = self.client.get(
            "/api/v1/patients/discover/",
            {
                **base,
                "purpose": "other",
                "purpose_explanation": "Patient requested identity verification.",
            },
        )

        self.assertEqual(missing_purpose.status_code, 400, missing_purpose.data)
        self.assertEqual(invalid_purpose.status_code, 400, invalid_purpose.data)
        self.assertEqual(
            missing_explanation.status_code,
            400,
            missing_explanation.data,
        )
        self.assertEqual(valid_other.status_code, 200, valid_other.data)
        self.assertEqual(valid_other.data, {"results": []})

        audit = AuditLog.objects.get(
            action="patient_identity_discovery",
            user=self.user,
        )
        self.assertEqual(audit.metadata["purpose"], "other")
        self.assertEqual(
            audit.metadata["purpose_explanation"],
            "Patient requested identity verification.",
        )
        self.assertEqual(audit.metadata["result_count"], 0)

    def test_discovery_does_not_make_identity_visible_in_local_patient_list(self):
        patient, _ = self.create_patient_registered_elsewhere()
        self.grant_discovery_access()

        discovery = self.client.get(
            "/api/v1/patients/discover/",
            {
                "patient_number": patient.patient_number,
                "purpose": "patient_requested",
            },
        )
        patient_list = self.client.get("/api/v1/patients/")

        self.assertEqual(discovery.status_code, 200, discovery.data)
        self.assertEqual(patient_list.status_code, 200, patient_list.data)

        rows = (
            patient_list.data["results"]
            if isinstance(patient_list.data, dict) and "results" in patient_list.data
            else patient_list.data
        )
        self.assertNotIn(
            patient.id,
            {row["id"] for row in rows},
        )

