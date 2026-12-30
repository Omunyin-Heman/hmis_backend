from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.core.models import Facility, UserAccessGrant, AuditLog, UserSession
from .models import Department, Staff


User = get_user_model()


class DepartmentManagementAPITests(APITestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Department Test Facility A",
            facility_code="DEPT-TEST-A",
            type="level 3",
        )
        self.facility_b = Facility.objects.create(
            name="Department Test Facility B",
            facility_code="DEPT-TEST-B",
            type="level 3",
        )

        self.admin = User.objects.create_user(
            email="staff-test-71@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.doctor = User.objects.create_user(
            email="staff-test-72@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.other_admin = User.objects.create_user(
            email="staff-test-73@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_b,
        )
        self.unassigned_admin = User.objects.create_user(
            email="staff-test-74@example.com",
            password="test-password",
            role="admin",
            facility=None,
        )

        self.list_url = reverse("department-list")

    def detail_url(self, department):
        return reverse("department-detail", kwargs={"pk": department.pk})

    def test_authenticated_user_only_lists_own_facility_departments(self):
        own = Department.objects.create(
            facility=self.facility_a,
            name="Own Facility Department",
        )
        Department.objects.create(
            facility=self.facility_b,
            name="Other Facility Department",
        )

        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.doctor,
            module="hr_departments",
            action="view",
            granted_by=self.admin,
        )
        self.client.force_authenticate(user=self.doctor)
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.data}
        self.assertEqual(returned_ids, {own.pk})

    def test_non_admin_cannot_create_department(self):
        self.client.force_authenticate(user=self.doctor)

        response = self.client.post(
            self.list_url,
            {"name": "Unauthorized Department"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            Department.objects.filter(
                facility=self.facility_a,
                name="Unauthorized Department",
            ).exists()
        )

    def test_non_admin_cannot_update_or_delete_department(self):
        department = Department.objects.create(
            facility=self.facility_a,
            name="Protected Department",
        )
        self.client.force_authenticate(user=self.doctor)

        update_response = self.client.patch(
            self.detail_url(department),
            {"name": "Changed Department"},
            format="json",
        )
        delete_response = self.client.delete(self.detail_url(department))

        self.assertEqual(update_response.status_code, 403)
        self.assertEqual(delete_response.status_code, 403)
        department.refresh_from_db()
        self.assertEqual(department.name, "Protected Department")

    def test_admin_create_uses_authenticated_users_facility(self):
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="hr_departments",
            action="create",
            granted_by=self.admin,
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.list_url,
            {
                "name": "Manually Created Department",
                "description": "Created through the department API.",
                "facility": self.facility_b.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        department = Department.objects.get(
            name="Manually Created Department"
        )
        self.assertEqual(department.facility_id, self.facility_a.pk)

    def test_admin_can_update_and_delete_own_department(self):
        department = Department.objects.create(
            facility=self.facility_a,
            name="Department Before Update",
        )
        for action in ("update", "delete"):
            UserAccessGrant.objects.create(
                facility=self.facility_a,
                user=self.admin,
                module="hr_departments",
                action=action,
                granted_by=self.admin,
            )
        self.client.force_authenticate(user=self.admin)

        update_response = self.client.patch(
            self.detail_url(department),
            {"name": "Department After Update"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)

        department.refresh_from_db()
        self.assertEqual(department.name, "Department After Update")

        delete_response = self.client.delete(self.detail_url(department))
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(
            Department.objects.filter(pk=department.pk).exists()
        )

    def test_admin_cannot_access_another_facility_department(self):
        foreign_department = Department.objects.create(
            facility=self.facility_b,
            name="Foreign Department",
        )
        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.admin,
            module="hr_departments",
            action="update",
            granted_by=self.admin,
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.detail_url(foreign_department),
            {"name": "Attempted Cross Facility Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        foreign_department.refresh_from_db()
        self.assertEqual(foreign_department.name, "Foreign Department")

    def test_user_without_facility_sees_no_departments_and_cannot_create(self):
        self.client.force_authenticate(user=self.unassigned_admin)

        list_response = self.client.get(self.list_url)
        create_response = self.client.post(
            self.list_url,
            {"name": "Unassigned Department"},
            format="json",
        )

        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(create_response.status_code, 403)

    def test_superuser_can_manage_departments_within_assigned_facility(self):
        superuser = User.objects.create_superuser(
            email="staff-test-75@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=superuser)

        response = self.client.post(
            self.list_url,
            {"name": "Superuser Created Department"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        department = Department.objects.get(
            name="Superuser Created Department"
        )
        self.assertEqual(department.facility_id, self.facility_a.pk)


class StaffAccessGrantAPITests(APITestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Staff Grant Test Facility A",
            facility_code="STAFF-GRANT-A",
            type="level 3",
        )
        self.facility_b = Facility.objects.create(
            name="Staff Grant Test Facility B",
            facility_code="STAFF-GRANT-B",
            type="level 3",
        )

        self.admin = User.objects.create_user(
            email="staff-test-76@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.doctor = User.objects.create_user(
            email="staff-test-77@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )

        self.list_url = reverse("staff-list")
        self.onboard_url = reverse("staff-onboard")

    def grant(self, user, facility, action):
        return UserAccessGrant.objects.create(
            facility=facility,
            user=user,
            module="hr_staff",
            action=action,
            granted_by=self.admin,
        )

    def test_staff_list_denied_without_view_grant(self):
        self.client.force_authenticate(user=self.doctor)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 403)

    def test_staff_list_allowed_with_own_facility_view_grant(self):
        self.grant(self.doctor, self.facility_a, "view")
        self.client.force_authenticate(user=self.doctor)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)

    def test_staff_list_denied_when_grant_belongs_to_another_facility(self):
        self.grant(self.doctor, self.facility_b, "view")
        self.client.force_authenticate(user=self.doctor)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_onboard_without_onboard_grant(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.onboard_url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_non_admin_with_onboard_grant_still_cannot_onboard(self):
        self.grant(self.doctor, self.facility_a, "onboard")
        self.client.force_authenticate(user=self.doctor)

        response = self.client.post(
            self.onboard_url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

class HRResourceAccessGrantAPITests(APITestCase):
    """Explicit grants are required across facility-scoped HR resources."""

    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="HR Access Facility A",
            facility_code="HR-ACCESS-A",
            type="level 3",
        )
        self.facility_b = Facility.objects.create(
            name="HR Access Facility B",
            facility_code="HR-ACCESS-B",
            type="level 3",
        )
        self.admin = User.objects.create_user(
            email="staff-test-78@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.doctor = User.objects.create_user(
            email="staff-test-79@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )

        self.resources = {
            "hr_departments": "department-list",
            "hr_attendance": "attendance-list",
            "hr_leave": "leave-list",
            "hr_salary": "salarystructure-list",
            "hr_deductions": "deduction-list",
            "hr_payslips": "payslip-list",
            "hr_payroll": "payrollrun-list",
            "hr_payroll_items": "payrollitem-list",
        }

    def grant(self, user, facility, module, action):
        return UserAccessGrant.objects.create(
            facility=facility,
            user=user,
            module=module,
            action=action,
            granted_by=self.admin,
        )

    def test_all_hr_resource_lists_require_explicit_view_grants(self):
        self.client.force_authenticate(user=self.doctor)

        for module, route_name in self.resources.items():
            with self.subTest(module=module):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 403)

    def test_all_hr_resource_lists_allow_matching_facility_view_grants(self):
        self.client.force_authenticate(user=self.doctor)

        for module, route_name in self.resources.items():
            with self.subTest(module=module):
                self.grant(
                    self.doctor,
                    self.facility_a,
                    module,
                    "view",
                )
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)

    def test_all_hr_resource_lists_reject_grants_from_another_facility(self):
        self.client.force_authenticate(user=self.doctor)

        for module, route_name in self.resources.items():
            with self.subTest(module=module):
                self.grant(
                    self.doctor,
                    self.facility_b,
                    module,
                    "view",
                )
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 403)

    def test_payroll_generate_requires_admin_finance_and_explicit_grant(self):
        url = reverse("payrollrun-generate")
        payload = {"month": 12, "year": 2026}

        self.client.force_authenticate(user=self.admin)
        without_grant = self.client.post(url, payload, format="json")
        self.assertEqual(without_grant.status_code, 403)

        self.grant(
            self.doctor,
            self.facility_a,
            "hr_payroll",
            "generate",
        )
        self.client.force_authenticate(user=self.doctor)
        non_finance = self.client.post(url, payload, format="json")
        self.assertEqual(non_finance.status_code, 403)

        self.grant(
            self.admin,
            self.facility_a,
            "hr_payroll",
            "generate",
        )
        self.client.force_authenticate(user=self.admin)
        authorized = self.client.post(url, payload, format="json")

        # Authorization passes; with no staff/salary fixtures the workflow
        # should stop safely at its existing business validation.
        self.assertEqual(authorized.status_code, 400)
        self.assertIn("No active staff", authorized.data["detail"])

    def test_payroll_approve_mark_paid_and_cancel_require_grants(self):
        self.client.force_authenticate(user=self.admin)

        actions = {
            "approve": "approve",
            "mark-paid": "mark_paid",
            "cancel": "cancel",
        }

        for url_action, grant_action in actions.items():
            with self.subTest(action=url_action):
                url = reverse(
                    f"payrollrun-{url_action}",
                    kwargs={"pk": 99999999},
                )

                denied = self.client.post(url, {}, format="json")
                self.assertEqual(denied.status_code, 403)

                self.grant(
                    self.admin,
                    self.facility_a,
                    "hr_payroll",
                    grant_action,
                )
                authorized_but_missing_object = self.client.post(
                    url,
                    {},
                    format="json",
                )
                self.assertEqual(
                    authorized_but_missing_object.status_code,
                    404,
                )

class StaffSerializerLifecycleAPITests(APITestCase):
    def setUp(self):
        self.facility_a = Facility.objects.create(
            name="Staff Lifecycle Facility A",
            facility_code="STAFF-LIFE-A",
            type="level 3",
        )
        self.facility_b = Facility.objects.create(
            name="Staff Lifecycle Facility B",
            facility_code="STAFF-LIFE-B",
            type="level 3",
        )

        self.admin = User.objects.create_user(
            email="staff-life-admin@example.com",
            password="test-password",
            role="admin",
            facility=self.facility_a,
        )
        self.actor = User.objects.create_user(
            email="staff-life-actor@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.staff_user = User.objects.create_user(
            email="staff-life-target@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )
        self.other_user = User.objects.create_user(
            email="staff-life-other@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_a,
        )

        self.department_a = Department.objects.create(
            facility=self.facility_a,
            name="Lifecycle Department A",
        )
        self.department_b = Department.objects.create(
            facility=self.facility_b,
            name="Lifecycle Department B",
        )

        self.staff = Staff.objects.create(
            facility=self.facility_a,
            user=self.staff_user,
            staff_id="LIFE-001",
            role="NURSE",
            department=self.department_a,
            phone="0700000001",
            is_active=True,
        )

        self.detail_url = reverse(
            "staff-detail",
            kwargs={"pk": self.staff.pk},
        )

        UserAccessGrant.objects.create(
            facility=self.facility_a,
            user=self.actor,
            module="hr_staff",
            action="update",
            granted_by=self.admin,
        )

        self.client.force_authenticate(user=self.actor)

    def test_authorized_user_can_update_ordinary_staff_fields(self):
        response = self.client.patch(
            self.detail_url,
            {"phone": "0712345678", "specialty": "General Nursing"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()
        self.assertEqual(self.staff.phone, "0712345678")
        self.assertEqual(self.staff.specialty, "General Nursing")

    def test_ordinary_update_cannot_change_protected_fields(self):
        response = self.client.patch(
            self.detail_url,
            {
                "user": self.other_user.pk,
                "facility": self.facility_b.pk,
                "is_active": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()
        self.assertEqual(self.staff.user_id, self.staff_user.pk)
        self.assertEqual(self.staff.facility_id, self.facility_a.pk)
        self.assertTrue(self.staff.is_active)

    def test_staff_cannot_be_assigned_to_foreign_facility_department(self):
        response = self.client.patch(
            self.detail_url,
            {"department": self.department_b.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.department_id, self.department_a.pk)

    def test_duplicate_staff_id_in_same_facility_is_rejected(self):
        Staff.objects.create(
            facility=self.facility_a,
            user=self.other_user,
            staff_id="LIFE-002",
            role="NURSE",
        )

        response = self.client.patch(
            self.detail_url,
            {"staff_id": "LIFE-002"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.staff_id, "LIFE-001")

    def test_deactivate_staff_revokes_sessions_and_creates_audit_log(self):
        session_one = UserSession.objects.create(
            user=self.staff_user,
            device_id="lifecycle-device-001",
            ip_address="127.0.0.1",
            user_agent="HR lifecycle test browser",
        )
        session_two = UserSession.objects.create(
            user=self.staff_user,
            device_id="lifecycle-device-002",
            ip_address="127.0.0.2",
            user_agent="HR lifecycle test mobile",
        )

        response = self.client.post(
            reverse("staff-deactivate", kwargs={"pk": self.staff.pk}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["staff"]["is_active"])
        self.assertEqual(response.data["revoked_sessions"], 2)
        self.assertTrue(response.data["status_changed"])

        self.staff.refresh_from_db()
        self.staff_user.refresh_from_db()
        session_one.refresh_from_db()
        session_two.refresh_from_db()

        self.assertFalse(self.staff.is_active)
        self.assertTrue(self.staff_user.is_active)
        self.assertFalse(session_one.is_active)
        self.assertFalse(session_two.is_active)

        audit = AuditLog.objects.get(
            action="STAFF_DEACTIVATED",
            model="Staff",
            object_id=str(self.staff.pk),
        )
        self.assertEqual(audit.user_id, self.actor.pk)
        self.assertEqual(audit.facility_id, self.facility_a.pk)
        self.assertEqual(audit.metadata["staff_id"], self.staff.staff_id)
        self.assertTrue(audit.metadata["previous_status"])
        self.assertFalse(audit.metadata["new_status"])
        self.assertEqual(audit.metadata["revoked_sessions"], 2)

    def test_repeated_deactivation_does_not_duplicate_audit_log(self):
        url = reverse(
            "staff-deactivate",
            kwargs={"pk": self.staff.pk},
        )

        first_response = self.client.post(url, {}, format="json")
        second_response = self.client.post(url, {}, format="json")

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertTrue(first_response.data["status_changed"])
        self.assertFalse(second_response.data["status_changed"])

        self.assertEqual(
            AuditLog.objects.filter(
                action="STAFF_DEACTIVATED",
                model="Staff",
                object_id=str(self.staff.pk),
            ).count(),
            1,
        )

    def test_activate_staff_does_not_reactivate_old_sessions(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])

        old_session = UserSession.objects.create(
            user=self.staff_user,
            device_id="lifecycle-old-device",
            ip_address="127.0.0.1",
            user_agent="Previously revoked test session",
            is_active=False,
        )

        response = self.client.post(
            reverse("staff-activate", kwargs={"pk": self.staff.pk}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["staff"]["is_active"])
        self.assertTrue(response.data["status_changed"])

        self.staff.refresh_from_db()
        self.staff_user.refresh_from_db()
        old_session.refresh_from_db()

        self.assertTrue(self.staff.is_active)
        self.assertTrue(self.staff_user.is_active)
        self.assertFalse(old_session.is_active)

        self.assertTrue(
            AuditLog.objects.filter(
                action="STAFF_ACTIVATED",
                model="Staff",
                object_id=str(self.staff.pk),
                user=self.actor,
            ).exists()
        )

    def test_staff_lifecycle_actions_require_update_grant(self):
        ungranted_user = User.objects.create_user(
            email="staff-life-ungranted@example.com",
            password="test-password",
            role="doctor",
            facility=self.facility_a,
        )
        self.client.force_authenticate(user=ungranted_user)

        response = self.client.post(
            reverse("staff-deactivate", kwargs={"pk": self.staff.pk}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

        self.assertFalse(
            AuditLog.objects.filter(
                action="STAFF_DEACTIVATED",
                model="Staff",
                object_id=str(self.staff.pk),
            ).exists()
        )

    def test_staff_lifecycle_actions_cannot_access_foreign_facility_staff(self):
        foreign_user = User.objects.create_user(
            email="staff-life-foreign@example.com",
            password="test-password",
            role="nurse",
            facility=self.facility_b,
        )
        foreign_staff = Staff.objects.create(
            facility=self.facility_b,
            user=foreign_user,
            staff_id="FOREIGN-001",
            role="NURSE",
        )

        response = self.client.post(
            reverse(
                "staff-deactivate",
                kwargs={"pk": foreign_staff.pk},
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        foreign_staff.refresh_from_db()
        self.assertTrue(foreign_staff.is_active)

        self.assertFalse(
            AuditLog.objects.filter(
                action="STAFF_DEACTIVATED",
                model="Staff",
                object_id=str(foreign_staff.pk),
            ).exists()
        )

