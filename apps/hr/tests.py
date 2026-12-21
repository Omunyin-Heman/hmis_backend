from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.core.models import Facility, UserAccessGrant
from .models import Department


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

