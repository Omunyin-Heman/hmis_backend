from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.core.models import (
    AuditLog,
    Facility,
    FacilityLetterhead,
    SecurityEvent,
    User,
    UserAccessGrant,
    UserSession,
)
from apps.core.backend import EmailBackend
from apps.hr.models import Staff
from django.core.exceptions import PermissionDenied


class UserManagerTests(TestCase):
    def test_create_user_normalizes_email_domain(self):
        user = User.objects.create_user(
            email="staff-test-49@example.com",
            password="Strong-Test-Password-123!",
        )
        self.assertEqual(user.email, "staff-test-49@example.com")

    def test_create_user_hashes_password(self):
        password = "Strong-Test-Password-123!"
        user = User.objects.create_user(
            email="staff-test-50@example.com",
            password=password,
        )
        self.assertNotEqual(user.password, password)
        self.assertTrue(user.check_password(password))

    def test_create_user_rejects_missing_email(self):
        with self.assertRaisesMessage(ValueError, "Email is required"):
            User.objects.create_user(email="", password="test-password")

    def test_create_superuser_sets_required_privileges(self):
        user = User.objects.create_superuser(
            email="staff-test-51@example.com",
            password="Strong-Test-Password-123!",
        )
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password("Strong-Test-Password-123!"))

    def test_create_superuser_rejects_is_staff_false(self):
        with self.assertRaisesMessage(
            ValueError, "Superuser must have is_staff=True"
        ):
            User.objects.create_superuser(
                email="staff-test-52@example.com",
                password="test-password",
                is_staff=False,
            )

    def test_create_superuser_rejects_is_superuser_false(self):
        with self.assertRaisesMessage(
            ValueError, "Superuser must have is_superuser=True"
        ):
            User.objects.create_superuser(
                email="staff-test-53@example.com",
                password="test-password",
                is_superuser=False,
            )

class EmailBackendTests(TestCase):
    def setUp(self):
        self.backend = EmailBackend()
        self.password = "Strong-Test-Password-123!"

    def create_user(self, email, is_active=True):
        return User.objects.create_user(
            email=email,
            password=self.password,
            is_active=is_active,
        )

    def test_active_user_without_staff_can_authenticate(self):
        user = self.create_user("backend-test-1@example.com")

        authenticated = self.backend.authenticate(
            None,
            username=user.email,
            password=self.password,
        )

        self.assertEqual(authenticated, user)

    def test_active_user_with_active_staff_can_authenticate(self):
        user = self.create_user("backend-test-2@example.com")

        Staff.objects.create(
            user=user,
            staff_id="BACKEND-002",
            role="NURSE",
            is_active=True,
        )

        authenticated = self.backend.authenticate(
            None,
            username=user.email,
            password=self.password,
        )

        self.assertEqual(authenticated, user)

    def test_inactive_user_cannot_authenticate(self):
        user = self.create_user(
            "backend-test-3@example.com",
            is_active=False,
        )

        with self.assertRaises(PermissionDenied):
            self.backend.authenticate(
                None,
                username=user.email,
                password=self.password,
            )

    def test_user_with_inactive_staff_cannot_authenticate(self):
        user = self.create_user("backend-test-4@example.com")

        Staff.objects.create(
            user=user,
            staff_id="BACKEND-004",
            role="NURSE",
            is_active=False,
        )

        with self.assertRaises(PermissionDenied):
            self.backend.authenticate(
                None,
                username=user.email,
                password=self.password,
            )

class LoginAuditTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = "Strong-Test-Password-123!"

        self.facility = Facility.objects.create(
            name="Login Audit Facility",
            facility_code="LOGIN-AUDIT-001",
            type="Hospital",
        )

        self.user = User.objects.create_user(
            email="login-audit@example.com",
            password=self.password,
            facility=self.facility,
        )

    def test_successful_login_creates_security_event_and_session(self):
        response = self.client.post(
            "/api/v1/core/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
            REMOTE_ADDR="192.0.2.10",
            HTTP_USER_AGENT="Login Audit Test Browser",
            HTTP_X_DEVICE_ID="login-audit-device-001",
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            SecurityEvent.objects.filter(
                user=self.user,
                event_type="LOGIN_SUCCESS",
                severity="INFO",
                ip_address="192.0.2.10",
            ).exists()
        )

        self.assertTrue(
            UserSession.objects.filter(
                user=self.user,
                device_id="login-audit-device-001",
                ip_address="192.0.2.10",
                user_agent="Login Audit Test Browser",
                is_active=True,
            ).exists()
        )

    def test_failed_login_for_existing_user_creates_security_event(self):
        response = self.client.post(
            "/api/v1/core/auth/login/",
            {
                "email": self.user.email,
                "password": "Incorrect-Password-123!",
            },
            format="json",
            REMOTE_ADDR="192.0.2.11",
        )

        self.assertEqual(response.status_code, 401)

        self.assertTrue(
            SecurityEvent.objects.filter(
                user=self.user,
                event_type="LOGIN_FAILED",
                severity="WARNING",
                ip_address="192.0.2.11",
            ).exists()
        )

    def test_failed_login_for_unknown_email_returns_generic_error(self):
        response = self.client.post(
            "/api/v1/core/auth/login/",
            {
                "email": "unknown-login@example.com",
                "password": "Incorrect-Password-123!",
            },
            format="json",
            REMOTE_ADDR="192.0.2.12",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.data["detail"],
            "Invalid email or password.",
        )

        self.assertEqual(SecurityEvent.objects.count(), 0)
        self.assertEqual(UserSession.objects.count(), 0)

    def test_user_with_inactive_staff_cannot_login(self):
        Staff.objects.create(
            user=self.user,
            staff_id="LOGIN-AUDIT-001",
            role="NURSE",
            is_active=False,
        )

        response = self.client.post(
            "/api/v1/core/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
            REMOTE_ADDR="192.0.2.13",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.data["detail"],
            "Invalid email or password.",
        )

        self.assertFalse(
            SecurityEvent.objects.filter(
                user=self.user,
                event_type="LOGIN_SUCCESS",
            ).exists()
        )

        self.assertEqual(UserSession.objects.count(), 0)


    def login_and_get_tokens(self):
        response = self.client.post(
            "/api/v1/core/auth/login/",
            {
                "email": self.user.email,
                "password": self.password,
            },
            format="json",
            REMOTE_ADDR="192.0.2.20",
            HTTP_USER_AGENT="JWT Security Test",
        )

        self.assertEqual(response.status_code, 200)
        return response.data

    def test_valid_access_token_can_access_me_endpoint(self):
        tokens = self.login_and_get_tokens()

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens['access']}"
        )

        response = self.client.get("/api/v1/core/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["email"], self.user.email)

    def test_revoked_session_invalidates_existing_access_token(self):
        tokens = self.login_and_get_tokens()

        session = UserSession.objects.get(
            user=self.user,
            is_active=True,
        )

        access = AccessToken(tokens["access"])
        self.assertEqual(
            str(access["session_id"]),
            str(session.pk),
        )

        session.is_active = False
        session.save(update_fields=["is_active"])

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {tokens['access']}"
        )

        response = self.client.get("/api/v1/core/auth/me/")

        self.assertEqual(response.status_code, 401)

    def test_revoked_session_rejects_refresh_token(self):
        tokens = self.login_and_get_tokens()

        session = UserSession.objects.get(
            user=self.user,
            is_active=True,
        )

        refresh = RefreshToken(tokens["refresh"])
        self.assertEqual(
            str(refresh["session_id"]),
            str(session.pk),
        )

        session.is_active = False
        session.save(update_fields=["is_active"])

        response = self.client.post(
            "/api/v1/core/auth/refresh/",
            {"refresh": tokens["refresh"]},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_refresh_rotation_preserves_session_claim(self):
        tokens = self.login_and_get_tokens()

        session = UserSession.objects.get(
            user=self.user,
            is_active=True,
        )

        response = self.client.post(
            "/api/v1/core/auth/refresh/",
            {"refresh": tokens["refresh"]},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        rotated_access = AccessToken(response.data["access"])
        rotated_refresh = RefreshToken(response.data["refresh"])

        self.assertEqual(
            str(rotated_access["session_id"]),
            str(session.pk),
        )
        self.assertEqual(
            str(rotated_refresh["session_id"]),
            str(session.pk),
        )

        # The previous refresh token must be blacklisted after rotation.
        old_token_response = self.client.post(
            "/api/v1/core/auth/refresh/",
            {"refresh": tokens["refresh"]},
            format="json",
        )

        self.assertEqual(old_token_response.status_code, 401)

class CoreRelationshipTests(TestCase):
    def setUp(self):
        self.facility = Facility.objects.create(
            name="Test Health Facility",
            facility_code="TEST-CORE-001",
            type="Hospital",
        )
        self.user = User.objects.create_user(
            email="staff-test-54@example.com",
            password="Strong-Test-Password-123!",
            facility=self.facility,
        )

    def test_user_is_linked_to_facility(self):
        self.user.refresh_from_db()
        self.assertEqual(self.user.facility, self.facility)

    def test_audit_log_records_user_and_facility(self):
        audit_log = AuditLog.objects.create(
            facility=self.facility,
            user=self.user,
            action="test_action",
            model="User",
            object_id=str(self.user.pk),
            metadata={"source": "unit_test"},
        )
        self.assertEqual(audit_log.facility, self.facility)
        self.assertEqual(audit_log.user, self.user)
        self.assertEqual(audit_log.metadata["source"], "unit_test")

    def test_facility_letterhead_is_linked_to_facility(self):
        FacilityLetterhead.objects.create(
            facility=self.facility,
            report_heading="Test Facility Report",
            tagline="Care and quality",
            report_footer="Confidential",
        )
        self.assertEqual(
            self.facility.letterhead.report_heading,
            "Test Facility Report",
        )


class CoreApiIsolationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.facility_a = Facility.objects.create(
            name="Facility A",
            facility_code="CORE-API-A",
            type="Hospital",
        )
        self.facility_b = Facility.objects.create(
            name="Facility B",
            facility_code="CORE-API-B",
            type="Hospital",
        )

        self.admin_a = User.objects.create_user(
            email="staff-test-55@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
            facility=self.facility_a,
        )
        self.doctor_a = User.objects.create_user(
            email="staff-test-56@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility_a,
        )
        self.doctor_b = User.objects.create_user(
            email="staff-test-57@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility_b,
        )

    def test_non_admin_cannot_list_users(self):
        self.client.force_authenticate(user=self.doctor_a)

        response = self.client.get("/api/v1/core/users/")

        self.assertEqual(response.status_code, 403)

    def test_admin_only_sees_users_in_own_facility(self):
        self.client.force_authenticate(user=self.admin_a)

        response = self.client.get("/api/v1/core/users/")

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(self.admin_a.id, returned_ids)
        self.assertIn(self.doctor_a.id, returned_ids)
        self.assertNotIn(self.doctor_b.id, returned_ids)

    def test_admin_cannot_retrieve_another_facility_user(self):
        self.client.force_authenticate(user=self.admin_a)

        response = self.client.get(
            f"/api/v1/core/users/{self.doctor_b.id}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_created_user_is_assigned_to_admin_facility(self):
        self.client.force_authenticate(user=self.admin_a)

        response = self.client.post(
            "/api/v1/core/users/",
            {
                "email": "staff-test-58@example.com",
                "first_name": "New",
                "last_name": "User",
                "role": "nurse",
                "facility": self.facility_b.id,
                "is_active": True,
                "password": "Strong-Test-Password-123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        created_user = User.objects.get(email="staff-test-58@example.com")
        self.assertEqual(created_user.facility, self.facility_a)

    def test_user_cannot_be_moved_to_another_facility_by_update(self):
        self.client.force_authenticate(user=self.admin_a)

        response = self.client.patch(
            f"/api/v1/core/users/{self.doctor_a.id}/",
            {"facility": self.facility_b.id},
            format="json",
        )

        self.assertIn(response.status_code, [200, 400])
        self.doctor_a.refresh_from_db()
        self.assertEqual(self.doctor_a.facility, self.facility_a)

    def test_non_admin_cannot_access_audit_logs(self):
        self.client.force_authenticate(user=self.doctor_a)

        response = self.client.get("/api/v1/core/audit-logs/")

        self.assertEqual(response.status_code, 403)

    def test_audit_logs_are_scoped_to_admin_facility(self):
        log_a = AuditLog.objects.create(
            facility=self.facility_a,
            user=self.admin_a,
            action="facility_a_action",
            model="User",
            object_id=str(self.admin_a.id),
            metadata={"facility": "A"},
        )
        AuditLog.objects.create(
            facility=self.facility_b,
            user=self.doctor_b,
            action="facility_b_action",
            model="User",
            object_id=str(self.doctor_b.id),
            metadata={"facility": "B"},
        )

        self.client.force_authenticate(user=self.admin_a)
        response = self.client.get("/api/v1/core/audit-logs/")

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertIn(log_a.id, returned_ids)
        self.assertEqual(len(returned_ids), 1)


class FacilityApiPermissionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.facility = Facility.objects.create(
            name="Existing Facility",
            facility_code="FAC-EXIST-001",
            type="Hospital",
        )
        self.admin = User.objects.create_user(
            email="staff-test-59@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
            facility=self.facility,
        )
        self.doctor = User.objects.create_user(
            email="staff-test-60@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility,
        )

        self.superuser = User.objects.create_superuser(
            email="platform-admin-test@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
        )

    def test_authenticated_doctor_can_read_facilities(self):
        self.client.force_authenticate(user=self.doctor)
        response = self.client.get("/api/v1/core/facilities/")
        self.assertEqual(response.status_code, 200)

    def test_doctor_cannot_create_facility(self):
        self.client.force_authenticate(user=self.doctor)
        response = self.client.post(
            "/api/v1/core/facilities/",
            {
                "name": "Unauthorized Facility",
                "facility_code": "FAC-UNAUTH-001",
                "type": "Hospital",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Facility.objects.filter(
                facility_code="FAC-UNAUTH-001"
            ).exists()
        )

    def test_doctor_cannot_modify_facility(self):
        self.client.force_authenticate(user=self.doctor)
        response = self.client.patch(
            f"/api/v1/core/facilities/{self.facility.id}/",
            {"name": "Changed by Doctor"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.facility.refresh_from_db()
        self.assertEqual(self.facility.name, "Existing Facility")

    def test_facility_admin_cannot_create_facility(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            "/api/v1/core/facilities/",
            {
                "name": "Unauthorized Facility",
                "facility_code": "FAC-ADMIN-001",
                "type": "Hospital",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Facility.objects.filter(
                facility_code="FAC-ADMIN-001"
            ).exists()
        )


    def test_facility_admin_cannot_modify_facility(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            f"/api/v1/core/facilities/{self.facility.id}/",
            {"name": "Changed by Facility Admin"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.facility.refresh_from_db()
        self.assertEqual(self.facility.name, "Existing Facility")


    def test_facility_admin_cannot_delete_facility(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(
            f"/api/v1/core/facilities/{self.facility.id}/"
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Facility.objects.filter(id=self.facility.id).exists()
        )


    def test_superuser_can_create_facility(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.post(
            "/api/v1/core/facilities/",
            {
                "name": "Platform Created Facility",
                "facility_code": "FAC-PLATFORM-001",
                "type": "Hospital",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)


    def test_superuser_can_modify_facility(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.patch(
            f"/api/v1/core/facilities/{self.facility.id}/",
            {"name": "Updated by Platform Admin"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

    def test_superuser_can_delete_facility(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.delete(
            f"/api/v1/core/facilities/{self.facility.id}/"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            Facility.objects.filter(id=self.facility.id).exists()
        )


class UserAccessGrantApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.facility_a = Facility.objects.create(
            name="Grant Facility A",
            facility_code="GRANT-TEST-A",
            type="Hospital",
        )
        self.facility_b = Facility.objects.create(
            name="Grant Facility B",
            facility_code="GRANT-TEST-B",
            type="Hospital",
        )

        self.superuser = User.objects.create_user(
            email="staff-test-61@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
            facility=self.facility_a,
            is_staff=True,
            is_superuser=True,
        )

        self.admin = User.objects.create_user(
            email="staff-test-62@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
            facility=self.facility_a,
        )

        self.target = User.objects.create_user(
            email="staff-test-63@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility_a,
        )

        self.other_facility_user = User.objects.create_user(
            email="staff-test-64@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility_b,
        )

        self.collection_url = (
            f"/api/v1/core/users/{self.target.id}/access-grants/"
        )

    def test_unauthenticated_user_cannot_list_grants(self):
        response = self.client.get(self.collection_url)
        self.assertEqual(response.status_code, 401)

    def test_admin_without_manage_grant_is_denied(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.collection_url)

        self.assertEqual(response.status_code, 403)

    def test_superuser_can_list_grants(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get(self.collection_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_superuser_can_create_grant_and_audit_it(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.post(
            self.collection_url,
            {"module": "patients", "action": "view"},
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        grant = UserAccessGrant.objects.get(
            facility=self.facility_a,
            user=self.target,
            module="patients",
            action="view",
        )

        self.assertEqual(grant.granted_by, self.superuser)

        self.assertTrue(
            AuditLog.objects.filter(
                facility=self.facility_a,
                user=self.superuser,
                action="access_grant_created",
                model="UserAccessGrant",
                object_id=str(grant.id),
            ).exists()
        )

    def test_duplicate_grant_is_idempotent(self):
        self.client.force_authenticate(user=self.superuser)

        payload = {"module": "patients", "action": "view"}

        first = self.client.post(
            self.collection_url, payload, format="json"
        )
        second = self.client.post(
            self.collection_url, payload, format="json"
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data["id"], second.data["id"])

        self.assertEqual(
            UserAccessGrant.objects.filter(
                facility=self.facility_a,
                user=self.target,
                module="patients",
                action="view",
            ).count(),
            1,
        )

        self.assertEqual(
            AuditLog.objects.filter(
                action="access_grant_created",
                model="UserAccessGrant",
            ).count(),
            1,
        )

    def test_superuser_can_revoke_grant_and_audit_it(self):
        grant = UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.target,
            module="patients",
            action="view",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.superuser)

        response = self.client.delete(
            f"{self.collection_url}{grant.id}/"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            UserAccessGrant.objects.filter(pk=grant.id).exists()
        )

        self.assertTrue(
            AuditLog.objects.filter(
                facility=self.facility_a,
                user=self.superuser,
                action="access_grant_revoked",
                model="UserAccessGrant",
                object_id=str(grant.id),
            ).exists()
        )

    def test_cross_facility_target_is_not_found(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get(
            f"/api/v1/core/users/"
            f"{self.other_facility_user.id}/access-grants/"
        )

        self.assertEqual(response.status_code, 404)

    def test_normal_admin_cannot_delegate_manage_authority(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.collection_url,
            {
                "module": "access_control",
                "action": "manage",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_grant_manager_can_create_ordinary_grant(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.collection_url,
            {"module": "patients", "action": "view"},
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

    def test_grant_manager_can_revoke_ordinary_grant(self):
        manager_grant = UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        target_grant = UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.target,
            module="patients",
            action="view",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(
            f"{self.collection_url}{target_grant.id}/"
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            UserAccessGrant.objects.filter(
                pk=target_grant.id
            ).exists()
        )
        self.assertTrue(
            UserAccessGrant.objects.filter(
                pk=manager_grant.id
            ).exists()
        )

    def test_grant_manager_cannot_revoke_manage_authority(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        protected_grant = UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.target,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(
            f"{self.collection_url}{protected_grant.id}/"
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            UserAccessGrant.objects.filter(
                pk=protected_grant.id
            ).exists()
        )

    def test_grant_manager_cannot_revoke_cross_facility_grant(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="access_control",
            action="manage",
            granted_by=self.superuser,
        )

        other_grant = UserAccessGrant.objects.create(
            facility=self.facility_b,
            user=self.other_facility_user,
            module="patients",
            action="view",
            granted_by=self.other_facility_user,
        )

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(
            f"/api/v1/core/users/"
            f"{self.other_facility_user.id}/access-grants/"
            f"{other_grant.id}/"
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(
            UserAccessGrant.objects.filter(
                pk=other_grant.id
            ).exists()
        )

    def test_detail_endpoint_rejects_get_and_post(self):
        grant = UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.target,
            module="patients",
            action="view",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.superuser)

        detail_url = f"{self.collection_url}{grant.id}/"

        get_response = self.client.get(detail_url)
        post_response = self.client.post(
            detail_url,
            {"module": "patients", "action": "create"},
            format="json",
        )

        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(post_response.status_code, 405)

    def test_invalid_catalogue_permission_is_rejected(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.post(
            self.collection_url,
            {"module": "patients", "action": "delete"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            UserAccessGrant.objects.filter(
                user=self.target,
                module="patients",
                action="delete",
            ).exists()
        )

    def test_access_catalogue_is_available_to_superuser(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get(
            "/api/v1/core/access-catalogue/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            any(
                module["module"] == "patients"
                and any(
                    action["action"] == "view"
                    for action in module["actions"]
                )
                for module in response.data
            )
        )

    def test_access_catalogue_denies_user_without_manage_grant(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(
            "/api/v1/core/access-catalogue/"
        )

        self.assertEqual(response.status_code, 403)

    def test_me_returns_only_the_authenticated_users_facility_grants(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.target,
            module="patients",
            action="view",
            granted_by=self.superuser,
        )

        self.client.force_authenticate(user=self.target)

        response = self.client.get(
            "/api/v1/core/auth/me/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["user"]["access_grants"],
            [{"module": "patients", "action": "view"}],
        )

class UserAccessGrantBulkApiTests(UserAccessGrantApiTests):
    def test_bulk_grants_multiple_actions_for_one_module(self):
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.collection_url + "bulk/",
            {"module": "patients", "actions": ["view", "create", "update"]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["created_count"], 3)
        self.assertEqual(response.data["existing_count"], 0)
        self.assertEqual(
            UserAccessGrant.objects.filter(
                facility=self.facility_a, user=self.target, module="patients"
            ).count(), 3
        )

    def test_bulk_grant_is_idempotent_for_existing_actions(self):
        self.client.force_authenticate(user=self.superuser)
        UserAccessGrant.objects.create(
            facility=self.facility_a, user=self.target,
            module="patients", action="view", granted_by=self.superuser
        )
        response = self.client.post(
            self.collection_url + "bulk/",
            {"module": "patients", "actions": ["view", "create"]},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["created_count"], 1)
        self.assertEqual(response.data["existing_count"], 1)

    def test_bulk_invalid_action_creates_no_grants(self):
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.collection_url + "bulk/",
            {"module": "patients", "actions": ["view", "not_a_real_action"]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            UserAccessGrant.objects.filter(
                facility=self.facility_a, user=self.target, module="patients"
            ).exists()
        )

    def test_bulk_rejects_empty_actions(self):
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            self.collection_url + "bulk/",
            {"module": "patients", "actions": []},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_bulk_grant_cannot_delegate_manage_authority(self):
        self.client.force_authenticate(user=self.admin)
        UserAccessGrant.objects.create(
            facility=self.facility_a, user=self.admin,
            module="access_control", action="manage", granted_by=self.superuser
        )
        response = self.client.post(
            self.collection_url + "bulk/",
            {"module": "access_control", "actions": ["manage"]},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_bulk_grant_cannot_target_another_facility(self):
        self.client.force_authenticate(user=self.superuser)
        response = self.client.post(
            f"/api/v1/core/users/{self.other_facility_user.id}/access-grants/bulk/",
            {"module": "patients", "actions": ["view", "create"]},
            format="json",
        )
        self.assertEqual(response.status_code, 404)


class SOCMetricsPermissionTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.facility1 = Facility.objects.create(
            name="SOC Facility One",
            facility_code="SOC-FAC-001",
            type="Hospital",
        )

        self.facility2 = Facility.objects.create(
            name="SOC Facility Two",
            facility_code="SOC-FAC-002",
            type="Hospital",
        )

        self.admin = User.objects.create_user(
            email="soc-admin@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
            facility=self.facility1,
        )

        self.doctor = User.objects.create_user(
            email="soc-doctor@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
            facility=self.facility1,
        )

        self.other_user = User.objects.create_user(
            email="soc-other@example.com",
            password="Strong-Test-Password-123!",
            role="nurse",
            facility=self.facility2,
        )

        self.superuser = User.objects.create_superuser(
            email="soc-platform@example.com",
            password="Strong-Test-Password-123!",
        )

        SecurityEvent.objects.create(
            user=self.admin,
            event_type="LOGIN_SUCCESS",
            severity="INFO",
            ip_address="127.0.0.1",
        )

        SecurityEvent.objects.create(
            user=self.other_user,
            event_type="LOGIN_FAILED",
            severity="WARNING",
            ip_address="127.0.0.2",
        )

        UserSession.objects.create(
            user=self.admin,
            device_id="device-one",
            ip_address="127.0.0.1",
            user_agent="Test Browser",
            is_active=True,
        )

        UserSession.objects.create(
            user=self.other_user,
            device_id="device-two",
            ip_address="127.0.0.2",
            user_agent="Test Browser",
            is_active=True,
        )

    def test_facility_admin_sees_only_own_facility_metrics(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get("/api/v1/core/soc/metrics/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["logins_today"], 1)
        self.assertEqual(response.data["failed_logins"], 0)
        self.assertEqual(response.data["active_users"], 1)

    def test_platform_superuser_sees_system_wide_metrics(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.get("/api/v1/core/soc/metrics/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["logins_today"], 1)
        self.assertEqual(response.data["failed_logins"], 1)
        self.assertEqual(response.data["active_users"], 2)

    def test_doctor_cannot_access_soc_metrics(self):
        self.client.force_authenticate(user=self.doctor)

        response = self.client.get("/api/v1/core/soc/metrics/")

        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_user_cannot_access_soc_metrics(self):
        response = self.client.get("/api/v1/core/soc/metrics/")

        self.assertEqual(response.status_code, 401)