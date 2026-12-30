from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase

from apps.radiology.permissions import (
    IsRadiologyStaff,
    CanCreateRadiologyOrders,
    CanUploadRadiologyImages,
    CanReportRadiology,
)


class RadiologyPermissionTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def make_request(self, method, role=None, authenticated=True, superuser=False):
        request = getattr(self.factory, method.lower())("/radiology/test/")
        request.user = SimpleNamespace(
            is_authenticated=authenticated,
            is_superuser=superuser,
            role=role,
        )
        return request

    def test_unauthenticated_users_are_denied(self):
        permissions = [
            IsRadiologyStaff(),
            CanCreateRadiologyOrders(),
            CanUploadRadiologyImages(),
            CanReportRadiology(),
        ]

        for permission in permissions:
            with self.subTest(permission=permission.__class__.__name__):
                request = self.make_request("get", authenticated=False)
                self.assertFalse(permission.has_permission(request, None))

    def test_all_authenticated_roles_can_read(self):
        roles = [
            "admin", "doctor", "nurse", "lab",
            "pharmacy", "finance", "claims", "radiology",
        ]
        permissions = [
            IsRadiologyStaff(),
            CanCreateRadiologyOrders(),
            CanUploadRadiologyImages(),
            CanReportRadiology(),
        ]

        for role in roles:
            for permission in permissions:
                with self.subTest(role=role, permission=permission.__class__.__name__):
                    request = self.make_request("get", role=role)
                    self.assertTrue(permission.has_permission(request, None))

    def test_study_type_catalogue_write_access(self):
        permission = IsRadiologyStaff()

        for role in ("admin", "radiology"):
            request = self.make_request("post", role=role)
            self.assertTrue(permission.has_permission(request, None))

        for role in ("doctor", "nurse", "lab", "pharmacy", "finance", "claims"):
            request = self.make_request("post", role=role)
            self.assertFalse(permission.has_permission(request, None))

    def test_order_creation_access(self):
        permission = CanCreateRadiologyOrders()

        for role in ("doctor", "radiology", "admin"):
            request = self.make_request("post", role=role)
            self.assertTrue(permission.has_permission(request, None))

        for role in ("nurse", "lab", "pharmacy", "finance", "claims"):
            request = self.make_request("post", role=role)
            self.assertFalse(permission.has_permission(request, None))

    def test_order_updates_are_restricted(self):
        permission = CanCreateRadiologyOrders()

        for role in ("radiology", "admin"):
            request = self.make_request("patch", role=role)
            self.assertTrue(permission.has_permission(request, None))

        for role in ("doctor", "nurse", "lab", "pharmacy", "finance", "claims"):
            request = self.make_request("patch", role=role)
            self.assertFalse(permission.has_permission(request, None))

    def test_image_upload_is_restricted(self):
        permission = CanUploadRadiologyImages()

        for role in ("radiology", "admin"):
            request = self.make_request("post", role=role)
            self.assertTrue(permission.has_permission(request, None))

        for role in ("doctor", "nurse", "lab", "pharmacy", "finance", "claims"):
            request = self.make_request("post", role=role)
            self.assertFalse(permission.has_permission(request, None))

    def test_report_management_is_restricted(self):
        permission = CanReportRadiology()

        for role in ("radiology", "admin"):
            request = self.make_request("post", role=role)
            self.assertTrue(permission.has_permission(request, None))

        for role in ("doctor", "nurse", "lab", "pharmacy", "finance", "claims"):
            request = self.make_request("post", role=role)
            self.assertFalse(permission.has_permission(request, None))

    def test_superuser_has_full_permission_access(self):
        permissions = [
            IsRadiologyStaff(),
            CanCreateRadiologyOrders(),
            CanUploadRadiologyImages(),
            CanReportRadiology(),
        ]

        for permission in permissions:
            for method in ("get", "post", "patch", "delete"):
                with self.subTest(
                    permission=permission.__class__.__name__,
                    method=method,
                ):
                    request = self.make_request(
                        method,
                        role=None,
                        superuser=True,
                    )
                    self.assertTrue(permission.has_permission(request, None))

from unittest.mock import patch
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.radiology.views import RadiologyOrderViewSet


class RadiologyOrthancAccessTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def make_user(self, superuser=False):
        return SimpleNamespace(
            is_authenticated=True,
            is_superuser=superuser,
            role="admin" if superuser else "radiology",
        )

    def test_radiology_user_cannot_browse_orthanc(self):
        request = self.factory.get("/api/v1/radiology/orders/orthanc-studies/")
        force_authenticate(request, user=self.make_user())

        with patch("apps.radiology.views.list_orthanc_studies") as mocked:
            response = RadiologyOrderViewSet.as_view(
                {"get": "orthanc_studies"}
            )(request)

        self.assertEqual(response.status_code, 403)
        mocked.assert_not_called()

    def test_radiology_user_cannot_associate_orthanc_study(self):
        request = self.factory.post(
            "/api/v1/radiology/orders/123/associate-dicom/",
            {"study_instance_uid": "1.2.3.4"},
            format="json",
        )
        force_authenticate(request, user=self.make_user())

        with patch("apps.radiology.views.find_study_by_instance_uid") as mocked:
            response = RadiologyOrderViewSet.as_view(
                {"post": "associate_dicom"}
            )(request, pk=123)

        self.assertEqual(response.status_code, 403)
        mocked.assert_not_called()

    def test_superuser_can_reach_orthanc_browse_operation(self):
        request = self.factory.get("/api/v1/radiology/orders/orthanc-studies/")
        force_authenticate(request, user=self.make_user(superuser=True))

        with patch(
            "apps.radiology.views.list_orthanc_studies",
            return_value=[],
        ) as mocked:
            response = RadiologyOrderViewSet.as_view(
                {"get": "orthanc_studies"}
            )(request)

        self.assertEqual(response.status_code, 200)
        mocked.assert_called_once()

    def test_superuser_can_reach_orthanc_association_operation(self):
        request = self.factory.post(
            "/api/v1/radiology/orders/123/associate-dicom/",
            {"study_instance_uid": "1.2.3.4"},
            format="json",
        )
        force_authenticate(request, user=self.make_user(superuser=True))

        with (
            patch.object(
                RadiologyOrderViewSet,
                "get_object",
                return_value=SimpleNamespace(),
            ),
            patch(
                "apps.radiology.views.find_study_by_instance_uid",
                return_value=None,
            ) as mocked,
        ):
            response = RadiologyOrderViewSet.as_view(
                {"post": "associate_dicom"}
            )(request, pk=123)

        self.assertEqual(response.status_code, 404)
        mocked.assert_called_once_with("1.2.3.4")
from datetime import date
from django.test import TestCase
from apps.core.models import Facility, User
from apps.patients.models import Patient
from apps.clinical.models import Encounter
from apps.radiology.models import (
    RadiologyStudyType,
    RadiologyOrder,
    RadiologyReport,
    RadiologyImage,
)
from apps.radiology.serializers import (
    RadiologyOrderSerializer,
    RadiologyImageSerializer,
    RadiologyReportSerializer,
)
from rest_framework.exceptions import ValidationError
from apps.radiology.views import RadiologyReportViewSet, RadiologyImageViewSet
from rest_framework.test import APIRequestFactory


class RadiologyOrderFacilityQuerysetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility_a = Facility.objects.create(
            name="Radiology Test Facility A",
            facility_code="RAD-TEST-A",
            type="Hospital",
        )
        cls.facility_b = Facility.objects.create(
            name="Radiology Test Facility B",
            facility_code="RAD-TEST-B",
            type="Hospital",
        )

        cls.user_a = User.objects.create_user(
            email="staff-test-134@example.com",
            password="test-password",
            role="radiology",
            facility=cls.facility_a,
        )
        cls.user_b = User.objects.create_user(
            email="staff-test-135@example.com",
            password="test-password",
            role="radiology",
            facility=cls.facility_b,
        )
        cls.user_without_facility = User.objects.create_user(
            email="staff-test-136@example.com",
            password="test-password",
            role="radiology",
        )
        cls.superuser = User.objects.create_superuser(
            email="staff-test-137@example.com",
            password="test-password",
        )

        cls.patient_a = Patient.objects.create(
            first_name="Test",
            last_name="Patient A",
            date_of_birth=date(1990, 1, 1),
            gender="M",
            national_id="RAD-TEST-NID-A",
        )
        cls.patient_b = Patient.objects.create(
            first_name="Test",
            last_name="Patient B",
            date_of_birth=date(1991, 1, 1),
            gender="F",
            national_id="RAD-TEST-NID-B",
        )

        cls.encounter_a = Encounter.objects.create(
            patient=cls.patient_a,
            facility=cls.facility_a,
            visit_number="RAD-TEST-VISIT-A",
        )
        cls.encounter_b = Encounter.objects.create(
            patient=cls.patient_b,
            facility=cls.facility_b,
            visit_number="RAD-TEST-VISIT-B",
        )

        cls.study_type = RadiologyStudyType.objects.create(
            name="Facility Isolation Test X-Ray",
            modality="X-Ray",
        )

        cls.order_a = RadiologyOrder.objects.create(
            patient=cls.patient_a,
            encounter=cls.encounter_a,
            study_type=cls.study_type,
            clinical_indication="Facility A isolation test",
            ordered_by=cls.user_a,
        )
        cls.order_b = RadiologyOrder.objects.create(
            patient=cls.patient_b,
            encounter=cls.encounter_b,
            study_type=cls.study_type,
            clinical_indication="Facility B isolation test",
            ordered_by=cls.user_b,
        )

        cls.report_a = RadiologyReport.objects.create(
            order=cls.order_a,
            findings="Facility A findings",
            impression="Facility A impression",
        )
        cls.report_b = RadiologyReport.objects.create(
            order=cls.order_b,
            findings="Facility B findings",
            impression="Facility B impression",
        )
        cls.image_a = RadiologyImage.objects.create(
            order=cls.order_a,
            image="radiology/test-facility-a.png",
            description="Facility A image",
            uploaded_by=cls.user_a,
        )
        cls.image_b = RadiologyImage.objects.create(
            order=cls.order_b,
            image="radiology/test-facility-b.png",
            description="Facility B image",
            uploaded_by=cls.user_b,
        )

    def get_order_ids_for(self, user):
        request = APIRequestFactory().get("/api/v1/radiology/orders/")
        request.user = user

        view = RadiologyOrderViewSet()
        view.request = request

        return set(view.get_queryset().values_list("pk", flat=True))

    def get_related_ids_for(self, view_class, user, path):
        request = APIRequestFactory().get(path)
        request.user = user
        view = view_class()
        view.request = request
        return set(view.get_queryset().values_list("pk", flat=True))

    def test_report_queryset_is_facility_scoped(self):
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyReportViewSet, self.user_a, "/api/v1/radiology/reports/"
            ),
            {self.report_a.pk},
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyReportViewSet, self.user_b, "/api/v1/radiology/reports/"
            ),
            {self.report_b.pk},
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyReportViewSet, self.user_without_facility, "/api/v1/radiology/reports/"
            ),
            set(),
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyReportViewSet, self.superuser, "/api/v1/radiology/reports/"
            ),
            {self.report_a.pk, self.report_b.pk},
        )

    def test_image_queryset_is_facility_scoped(self):
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyImageViewSet, self.user_a, "/api/v1/radiology/images/"
            ),
            {self.image_a.pk},
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyImageViewSet, self.user_b, "/api/v1/radiology/images/"
            ),
            {self.image_b.pk},
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyImageViewSet, self.user_without_facility, "/api/v1/radiology/images/"
            ),
            set(),
        )
        self.assertEqual(
            self.get_related_ids_for(
                RadiologyImageViewSet, self.superuser, "/api/v1/radiology/images/"
            ),
            {self.image_a.pk, self.image_b.pk},
        )

    def test_facility_a_user_only_sees_facility_a_orders(self):
        self.assertEqual(
            self.get_order_ids_for(self.user_a),
            {self.order_a.pk},
        )

    def test_facility_b_user_only_sees_facility_b_orders(self):
        self.assertEqual(
            self.get_order_ids_for(self.user_b),
            {self.order_b.pk},
        )

    def test_user_without_facility_sees_no_orders(self):
        self.assertEqual(
            self.get_order_ids_for(self.user_without_facility),
            set(),
        )

    def test_superuser_sees_orders_from_both_facilities(self):
        self.assertEqual(
            self.get_order_ids_for(self.superuser),
            {self.order_a.pk, self.order_b.pk},
        )

    def make_order_serializer(self, user, patient, encounter_marker=True):
        data = {
            "patient": patient.pk,
            "study_type": self.study_type.pk,
            "clinical_indication": "Serializer facility validation test",
        }
        if encounter_marker:
            data["encounter"] = encounter_marker.pk
        request = SimpleNamespace(user=user)
        return RadiologyOrderSerializer(data=data, context={"request": request})

    def test_same_facility_encounter_is_accepted(self):
        serializer = self.make_order_serializer(self.user_a, self.patient_a, self.encounter_a)
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_cross_facility_encounter_is_rejected(self):
        serializer = self.make_order_serializer(self.user_a, self.patient_b, self.encounter_b)
        self.assertFalse(serializer.is_valid())
        self.assertIn("encounter", serializer.errors)

    def test_patient_must_match_encounter(self):
        serializer = self.make_order_serializer(self.user_a, self.patient_b, self.encounter_a)
        self.assertFalse(serializer.is_valid())
        self.assertIn("patient", serializer.errors)

    def test_missing_encounter_is_rejected(self):
        serializer = self.make_order_serializer(self.user_a, self.patient_a, encounter_marker=False)
        self.assertFalse(serializer.is_valid())
        self.assertIn("encounter", serializer.errors)

    def test_superuser_can_use_another_facility_encounter(self):
        serializer = self.make_order_serializer(self.superuser, self.patient_b, self.encounter_b)
        self.assertTrue(serializer.is_valid(), serializer.errors)


    def test_image_serializer_accepts_same_facility_order(self):
        serializer = RadiologyImageSerializer(context={"request": SimpleNamespace(user=self.user_a)})
        self.assertEqual(serializer.validate({"order": self.order_a}), {"order": self.order_a})

    def test_image_serializer_rejects_cross_facility_order(self):
        serializer = RadiologyImageSerializer(context={"request": SimpleNamespace(user=self.user_a)})
        with self.assertRaises(ValidationError):
            serializer.validate({"order": self.order_b})

    def test_image_serializer_allows_superuser_cross_facility_order(self):
        serializer = RadiologyImageSerializer(context={"request": SimpleNamespace(user=self.superuser)})
        self.assertEqual(serializer.validate({"order": self.order_b}), {"order": self.order_b})

    def test_report_serializer_accepts_same_facility_order(self):
        serializer = RadiologyReportSerializer(context={"request": SimpleNamespace(user=self.user_a)})
        self.assertEqual(serializer.validate({"order": self.order_a}), {"order": self.order_a})

    def test_report_serializer_rejects_cross_facility_order(self):
        serializer = RadiologyReportSerializer(context={"request": SimpleNamespace(user=self.user_a)})
        with self.assertRaises(ValidationError):
            serializer.validate({"order": self.order_b})

    def test_report_serializer_allows_superuser_cross_facility_order(self):
        serializer = RadiologyReportSerializer(context={"request": SimpleNamespace(user=self.superuser)})
        self.assertEqual(serializer.validate({"order": self.order_b}), {"order": self.order_b})

    def get_api_order_ids(self, user, params=None):
        request = APIRequestFactory().get(
            "/api/v1/radiology/orders/",
            data=params or {},
        )
        force_authenticate(request, user=user)
        response = RadiologyOrderViewSet.as_view({"get": "list"})(request)
        self.assertEqual(response.status_code, 200)
        payload = response.data
        results = payload.get("results", []) if isinstance(payload, dict) else payload
        return [item["id"] for item in results]

    def test_api_filters_by_status_priority_study_type_and_patient(self):
        self.order_a.status = "Scheduled"
        self.order_a.priority = "Urgent"
        self.order_a.save(update_fields=["status", "priority"])

        other_study = RadiologyStudyType.objects.create(
            name="Radiology API Filter Other Study",
            modality="CT",
        )
        other_encounter = Encounter.objects.create(
            patient=self.patient_b,
            facility=self.facility_a,
            visit_number="RAD-API-FILTER-VISIT",
        )
        other_order = RadiologyOrder.objects.create(
            patient=self.patient_b,
            encounter=other_encounter,
            study_type=other_study,
            clinical_indication="API filter comparison",
            ordered_by=self.user_a,
        )

        self.assertEqual(
            self.get_api_order_ids(self.user_a, {"status": "Scheduled"}),
            [self.order_a.pk],
        )
        self.assertEqual(
            self.get_api_order_ids(self.user_a, {"priority": "Urgent"}),
            [self.order_a.pk],
        )
        self.assertEqual(
            self.get_api_order_ids(
                self.user_a,
                {"study_type": self.study_type.pk},
            ),
            [self.order_a.pk],
        )
        self.assertEqual(
            self.get_api_order_ids(
                self.user_a,
                {"patient": self.patient_a.pk},
            ),
            [self.order_a.pk],
        )
        self.assertEqual(
            self.get_api_order_ids(
                self.user_a,
                {"encounter": self.encounter_a.pk},
            ),
            [self.order_a.pk],
        )
        self.assertEqual(
            self.get_api_order_ids(
                self.user_a,
                {"encounter": other_encounter.pk},
            ),
            [other_order.pk],
        )
        facility_results = self.get_api_order_ids(self.user_a)
        study_results = self.get_api_order_ids(
            self.user_a,
            {"study_type": self.study_type.pk},
        )
        self.assertIn(other_order.pk, facility_results)
        self.assertNotIn(other_order.pk, study_results)

    def test_api_searches_patient_and_study_fields(self):
        patient_results = self.get_api_order_ids(
            self.user_a,
            {"search": self.patient_a.patient_number},
        )
        study_results = self.get_api_order_ids(
            self.user_a,
            {"search": "Facility Isolation Test X-Ray"},
        )

        self.assertEqual(patient_results, [self.order_a.pk])
        self.assertEqual(study_results, [self.order_a.pk])

    def test_api_ordering_by_scheduled_date(self):
        from django.utils import timezone
        from datetime import timedelta

        now = timezone.now()
        self.order_a.scheduled_date = now + timedelta(days=2)
        self.order_a.save(update_fields=["scheduled_date"])

        earlier_order = RadiologyOrder.objects.create(
            patient=self.patient_a,
            encounter=self.encounter_a,
            study_type=self.study_type,
            clinical_indication="Earlier scheduled API test",
            ordered_by=self.user_a,
            scheduled_date=now + timedelta(days=1),
        )

        results = self.get_api_order_ids(
            self.user_a,
            {"ordering": "scheduled_date"},
        )
        self.assertEqual(results, [earlier_order.pk, self.order_a.pk])

    def test_api_filters_remain_facility_scoped(self):
        self.order_a.status = "Scheduled"
        self.order_a.save(update_fields=["status"])
        self.order_b.status = "Scheduled"
        self.order_b.save(update_fields=["status"])

        self.assertEqual(
            self.get_api_order_ids(self.user_a, {"status": "Scheduled"}),
            [self.order_a.pk],
        )

