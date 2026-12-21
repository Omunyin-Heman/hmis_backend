from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import AuditLog, Facility
from apps.hr.models import Department
from apps.clinical.models import (
    HealthcareServiceCategory,
    HealthcareService,
    FacilityHealthcareService,
)


class HealthcareServiceCatalogueAPITests(TestCase):
    def setUp(self):
        User = get_user_model()

        self.facility_a = Facility.objects.create(
            name="Catalogue Test Facility A",
            facility_code="CAT-TEST-A",
            type="CLINIC",
        )
        self.facility_b = Facility.objects.create(
            name="Catalogue Test Facility B",
            facility_code="CAT-TEST-B",
            type="CLINIC",
        )

        self.admin_a = User.objects.create_user(
            email="staff-test-7@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.doctor_a = User.objects.create_user(
            email="staff-test-8@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.admin_b = User.objects.create_user(
            email="staff-test-9@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_b,
        )
        self.no_facility_user = User.objects.create_user(
            email="staff-test-10@example.com",
            password="test-password",
            role="doctor",
            facility=None,
        )
        self.superuser = User.objects.create_superuser(
            email="staff-test-11@example.com",
            password="test-password",
        )

        self.category = HealthcareServiceCategory.objects.create(
            code="clinical-services",
            name="Clinical Services",
        )
        self.service = HealthcareService.objects.create(
            category=self.category,
            code="general-outpatient",
            name="General Outpatient",
            care_settings=["OUTPATIENT"],
            applicable_facility_levels=["L1", "L2", "L3"],
            is_referral_destination=True,
        )
        self.department_a = Department.objects.create(
            facility=self.facility_a,
            name="Outpatient Department",
        )
        self.department_b = Department.objects.create(
            facility=self.facility_b,
            name="Outpatient Department",
        )

        self.client = APIClient()

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_global_catalogue_write_is_superuser_only(self):
        self.authenticate(self.admin_a)

        response = self.client.post(
            "/api/v1/clinical/service-categories/",
            {
                "code": "restricted-category",
                "name": "Restricted Category",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403, response.data)

    def test_superuser_can_create_category_and_change_is_logged(self):
        self.authenticate(self.superuser)

        response = self.client.post(
            "/api/v1/clinical/service-categories/",
            {
                "code": "specialist-services",
                "name": "Specialist Services",
                "description": "Specialist care catalogue",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        self.assertTrue(
            LogEntry.objects.filter(
                object_id=str(response.data["id"]),
                object_repr="Specialist Services",
            ).exists()
        )

    def test_service_rejects_invalid_care_setting_and_facility_level(self):
        self.authenticate(self.superuser)

        invalid_setting = self.client.post(
            "/api/v1/clinical/healthcare-services/",
            {
                "category": self.category.pk,
                "code": "invalid-setting-service",
                "name": "Invalid Setting Service",
                "care_settings": ["INVALID"],
                "applicable_facility_levels": ["L1"],
            },
            format="json",
        )
        self.assertEqual(invalid_setting.status_code, 400)

        invalid_level = self.client.post(
            "/api/v1/clinical/healthcare-services/",
            {
                "category": self.category.pk,
                "code": "invalid-level-service",
                "name": "Invalid Level Service",
                "care_settings": ["OUTPATIENT"],
                "applicable_facility_levels": ["L7"],
            },
            format="json",
        )
        self.assertEqual(invalid_level.status_code, 400)

    def test_service_rejects_non_string_json_list_items(self):
        self.authenticate(self.superuser)

        response = self.client.post(
            "/api/v1/clinical/healthcare-services/",
            {
                "category": self.category.pk,
                "code": "malformed-settings-service",
                "name": "Malformed Settings Service",
                "care_settings": [{"unexpected": "object"}],
                "applicable_facility_levels": ["L1"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_service_rejects_parent_from_another_category(self):
        other_category = HealthcareServiceCategory.objects.create(
            code="other-services",
            name="Other Services",
        )
        other_parent = HealthcareService.objects.create(
            category=other_category,
            code="other-parent-service",
            name="Other Parent Service",
        )
        self.authenticate(self.superuser)

        response = self.client.post(
            "/api/v1/clinical/healthcare-services/",
            {
                "category": self.category.pk,
                "parent": other_parent.pk,
                "code": "cross-category-child",
                "name": "Cross Category Child",
                "care_settings": ["OUTPATIENT"],
                "applicable_facility_levels": ["L1"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("parent", response.data)

    def test_facility_admin_can_configure_own_facility_and_audit_is_written(self):
        self.authenticate(self.admin_a)

        response = self.client.post(
            "/api/v1/clinical/facility-services/",
            {
                "service": self.service.pk,
                "department": self.department_a.pk,
                "is_available": True,
                "accepts_referrals": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)

        configuration = FacilityHealthcareService.objects.get(
            pk=response.data["id"]
        )
        self.assertEqual(configuration.facility_id, self.facility_a.pk)

        audit = AuditLog.objects.get(
            facility=self.facility_a,
            user=self.admin_a,
            model="FacilityHealthcareService",
            object_id=str(configuration.pk),
        )
        self.assertEqual(
            audit.action,
            "Created facility healthcare service configuration.",
        )
        self.assertEqual(audit.metadata["service_id"], self.service.pk)

    def test_facility_admin_cannot_assign_other_facility_department(self):
        self.authenticate(self.admin_a)

        response = self.client.post(
            "/api/v1/clinical/facility-services/",
            {
                "service": self.service.pk,
                "department": self.department_b.pk,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("department", response.data)

    def test_duplicate_facility_service_returns_validation_error(self):
        FacilityHealthcareService.objects.create(
            facility=self.facility_a,
            service=self.service,
        )
        self.authenticate(self.admin_a)

        response = self.client.post(
            "/api/v1/clinical/facility-services/",
            {"service": self.service.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("service", response.data)

    def test_non_admin_cannot_create_facility_configuration(self):
        self.authenticate(self.doctor_a)

        response = self.client.post(
            "/api/v1/clinical/facility-services/",
            {"service": self.service.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_facility_configuration_list_is_scoped_to_own_facility(self):
        own_configuration = FacilityHealthcareService.objects.create(
            facility=self.facility_a,
            service=self.service,
        )
        other_service = HealthcareService.objects.create(
            category=self.category,
            code="facility-b-only-service",
            name="Facility B Only Service",
        )
        FacilityHealthcareService.objects.create(
            facility=self.facility_b,
            service=other_service,
        )

        self.authenticate(self.admin_a)
        response = self.client.get("/api/v1/clinical/facility-services/")

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertEqual(returned_ids, {own_configuration.pk})

    def test_facility_admin_cannot_update_another_facility_configuration(self):
        other_configuration = FacilityHealthcareService.objects.create(
            facility=self.facility_b,
            service=self.service,
        )
        self.authenticate(self.admin_a)

        response = self.client.patch(
            f"/api/v1/clinical/facility-services/{other_configuration.pk}/",
            {"is_available": False},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_referral_destinations_only_include_eligible_local_services(self):
        eligible = FacilityHealthcareService.objects.create(
            facility=self.facility_a,
            service=self.service,
            is_available=True,
            accepts_referrals=True,
        )

        unavailable_service = HealthcareService.objects.create(
            category=self.category,
            code="unavailable-service",
            name="Unavailable Service",
        )
        FacilityHealthcareService.objects.create(
            facility=self.facility_a,
            service=unavailable_service,
            is_available=False,
            accepts_referrals=True,
        )

        referrals_disabled_service = HealthcareService.objects.create(
            category=self.category,
            code="referrals-disabled-service",
            name="Referrals Disabled Service",
        )
        FacilityHealthcareService.objects.create(
            facility=self.facility_a,
            service=referrals_disabled_service,
            is_available=True,
            accepts_referrals=False,
        )

        self.authenticate(self.doctor_a)
        response = self.client.get(
            "/api/v1/clinical/referral-destinations/"
        )

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertEqual(returned_ids, {eligible.service_id})

    def test_referral_destinations_do_not_leak_across_facilities(self):
        FacilityHealthcareService.objects.create(
            facility=self.facility_b,
            service=self.service,
            is_available=True,
            accepts_referrals=True,
        )
        self.authenticate(self.doctor_a)

        response = self.client.get(
            "/api/v1/clinical/referral-destinations/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_user_without_facility_gets_empty_facility_lists(self):
        self.authenticate(self.no_facility_user)

        configurations = self.client.get(
            "/api/v1/clinical/facility-services/"
        )
        destinations = self.client.get(
            "/api/v1/clinical/referral-destinations/"
        )

        self.assertEqual(configurations.status_code, 200)
        self.assertEqual(configurations.data, [])
        self.assertEqual(destinations.status_code, 200)
        self.assertEqual(destinations.data, [])

    def test_inactive_category_service_cannot_be_configured(self):
        self.category.is_active = False
        self.category.save(update_fields=["is_active"])

        self.authenticate(self.admin_a)
        response = self.client.post(
            "/api/v1/clinical/facility-services/",
            {"service": self.service.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("service", response.data)
