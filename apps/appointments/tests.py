
from datetime import date, time

from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Facility, User
from apps.patients.models import Patient
from apps.appointments.models import Appointment


class AppointmentSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.facility = Facility.objects.create(
            name="Appointment Security Test Facility",
            facility_code="APPT-SEC-TEST-001",
            type="hospital",
        )
        self.user = User.objects.create_user(
            email="staff-test-1@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
        )
        self.user.facility = self.facility
        self.user.save(update_fields=["facility"])
        self.client.force_authenticate(user=self.user)

        self.patient = Patient.objects.create(
            first_name="Appointment",
            last_name="Test",
            date_of_birth=date(1990, 5, 15),
            gender="F",
            national_id="APPT-SECURITY-001",
            created_by=self.user,
        )

    def valid_payload(self):
        return {
            "patient": self.patient.id,
            "appointment_date": date.today().isoformat(),
            "appointment_time": time(10, 0).isoformat(),
            "duration": 30,
            "reason": "Security regression test",
            "appointment_type": "consultation",
            "priority": "routine",
            "status": "completed",
            "visit_number": 999,
        }

    def test_create_ignores_forged_status_and_visit_number(self):
        response = self.client.post(
            "/api/v1/appointments/appointments/",
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        appointment = Appointment.objects.get(pk=response.data["id"])
        self.assertEqual(appointment.status, "scheduled")
        self.assertEqual(appointment.visit_number, 1)
        self.assertEqual(appointment.created_by_id, self.user.id)

    def test_patch_cannot_change_status_or_visit_number(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            provider=self.user,
            appointment_date=date.today(),
            appointment_time=time(11, 0),
            duration=30,
            reason="Existing appointment",
            facility=self.facility,
            created_by=self.user,
            status="scheduled",
            visit_number=1,
        )

        response = self.client.patch(
            f"/api/v1/appointments/appointments/{appointment.id}/",
            {
                "status": "completed",
                "visit_number": 500,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "scheduled")
        self.assertEqual(appointment.visit_number, 1)

    def test_permanent_appointment_deletion_is_blocked(self):
        appointment = Appointment.objects.create(
            patient=self.patient,
            provider=self.user,
            appointment_date=date.today(),
            appointment_time=time(12, 0),
            duration=30,
            reason="Keep this record",
            facility=self.facility,
            created_by=self.user,
        )

        response = self.client.delete(
            f"/api/v1/appointments/appointments/{appointment.id}/"
        )

        self.assertEqual(response.status_code, 405, response.data)
        self.assertTrue(
            Appointment.objects.filter(pk=appointment.id).exists()
        )

class AppointmentRoleAuthorizationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.facility = Facility.objects.create(
            name="Appointment RBAC Test Facility",
            facility_code="APPT-RBAC-FAC-001",
            type="hospital",
        )

        self.doctor = User.objects.create_user(
            email="staff-test-2@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
        )
        self.other_doctor = User.objects.create_user(
            email="staff-test-3@example.com",
            password="Strong-Test-Password-123!",
            role="doctor",
        )
        self.nurse = User.objects.create_user(
            email="staff-test-4@example.com",
            password="Strong-Test-Password-123!",
            role="nurse",
        )
        self.admin = User.objects.create_user(
            email="staff-test-5@example.com",
            password="Strong-Test-Password-123!",
            role="admin",
        )

        for user in (self.doctor, self.other_doctor, self.nurse, self.admin):
            user.facility = self.facility
            user.save(update_fields=["facility"])

        self.patient = Patient.objects.create(
            first_name="RBAC",
            last_name="Patient",
            date_of_birth=date(1985, 4, 10),
            gender="F",
            national_id="APPT-RBAC-001",
            created_by=self.admin,
        )

        self.own_appointment = self.make_appointment(
            provider=self.doctor,
            appointment_time=time(9, 0),
        )
        self.other_appointment = self.make_appointment(
            provider=self.other_doctor,
            appointment_time=time(10, 0),
        )

    def make_appointment(
        self,
        provider,
        appointment_time,
        status_value="scheduled",
    ):
        return Appointment.objects.create(
            patient=self.patient,
            provider=provider,
            facility=self.facility,
            appointment_date=date.today(),
            appointment_time=appointment_time,
            duration=30,
            reason="Role authorization regression test",
            created_by=self.admin,
            status=status_value,
        )

    def authenticate_as(self, user):
        self.client.force_authenticate(user=user)

    def test_doctor_list_contains_only_assigned_appointments(self):
        self.authenticate_as(self.doctor)

        response = self.client.get(
            "/api/v1/appointments/appointments/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        results = (
            response.data.get("results", response.data)
            if isinstance(response.data, dict)
            else response.data
        )
        appointment_ids = {item["id"] for item in results}

        self.assertIn(self.own_appointment.id, appointment_ids)
        self.assertNotIn(self.other_appointment.id, appointment_ids)

    def test_doctor_cannot_retrieve_or_edit_unassigned_appointment(self):
        self.authenticate_as(self.doctor)
        url = (
            f"/api/v1/appointments/appointments/"
            f"{self.other_appointment.id}/"
        )

        retrieve_response = self.client.get(url)
        self.assertEqual(retrieve_response.status_code, 404)

        update_response = self.client.patch(
            url,
            {"reason": "Unauthorized change"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 404)

        self.other_appointment.refresh_from_db()
        self.assertEqual(
            self.other_appointment.reason,
            "Role authorization regression test",
        )

    def test_doctor_cannot_check_in_unassigned_appointment(self):
        self.authenticate_as(self.doctor)

        response = self.client.post(
            f"/api/v1/appointments/appointments/"
            f"{self.other_appointment.id}/check_in/"
        )

        self.assertEqual(response.status_code, 404)
        self.other_appointment.refresh_from_db()
        self.assertEqual(self.other_appointment.status, "scheduled")

    def test_nurse_can_view_and_check_in_appointment(self):
        self.authenticate_as(self.nurse)

        list_response = self.client.get(
            "/api/v1/appointments/appointments/"
        )
        self.assertEqual(list_response.status_code, 200)

        response = self.client.post(
            f"/api/v1/appointments/appointments/"
            f"{self.other_appointment.id}/check_in/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.other_appointment.refresh_from_db()
        self.assertEqual(self.other_appointment.status, "checked_in")

    def test_queue_numbers_are_isolated_by_facility(self):
        second_facility = Facility.objects.create(
            name="Appointment Queue Facility B",
            facility_code="APPT-QUEUE-FAC-B",
            type="hospital",
        )

        second_nurse = User.objects.create_user(
            email="staff-test-6@example.com",
            password="Strong-Test-Password-123!",
            role="nurse",
        )
        second_nurse.facility = second_facility
        second_nurse.save(update_fields=["facility"])

        # Use the same provider partition (NULL provider) and date
        # to prove that facility is independently part of the queue.
        appointment_a1 = Appointment.objects.create(
            patient=self.patient,
            provider=None,
            facility=self.facility,
            appointment_date=date.today(),
            appointment_time=time(11, 0),
            duration=30,
            reason="Facility A queue test",
            created_by=self.admin,
            status="scheduled",
        )
        appointment_a2 = Appointment.objects.create(
            patient=self.patient,
            provider=None,
            facility=self.facility,
            appointment_date=date.today(),
            appointment_time=time(11, 30),
            duration=30,
            reason="Facility A queue test 2",
            created_by=self.admin,
            status="scheduled",
        )
        appointment_b = Appointment.objects.create(
            patient=self.patient,
            provider=None,
            facility=second_facility,
            appointment_date=date.today(),
            appointment_time=time(11, 0),
            duration=30,
            reason="Facility B queue test",
            created_by=second_nurse,
            status="scheduled",
        )

        self.authenticate_as(self.nurse)
        response_a1 = self.client.post(
            f"/api/v1/appointments/appointments/{appointment_a1.id}/check_in/"
        )
        self.assertEqual(response_a1.status_code, 200, response_a1.data)

        response_a2 = self.client.post(
            f"/api/v1/appointments/appointments/{appointment_a2.id}/check_in/"
        )
        self.assertEqual(response_a2.status_code, 200, response_a2.data)

        self.authenticate_as(second_nurse)
        response_b = self.client.post(
            f"/api/v1/appointments/appointments/{appointment_b.id}/check_in/"
        )
        self.assertEqual(response_b.status_code, 200, response_b.data)

        appointment_a1.refresh_from_db()
        appointment_a2.refresh_from_db()
        appointment_b.refresh_from_db()

        self.assertEqual(appointment_a1.queue_number, 1)
        self.assertEqual(appointment_a2.queue_number, 2)
        self.assertEqual(appointment_b.queue_number, 1)

    def test_nurse_cannot_check_in_another_facility_appointment(self):
        second_facility = Facility.objects.create(
            name="Appointment Isolation Facility B",
            facility_code="APPT-ISOLATION-FAC-B",
            type="hospital",
        )

        foreign_appointment = Appointment.objects.create(
            patient=self.patient,
            provider=None,
            facility=second_facility,
            appointment_date=date.today(),
            appointment_time=time(12, 0),
            duration=30,
            reason="Cross-facility check-in test",
            created_by=self.admin,
            status="scheduled",
        )

        self.authenticate_as(self.nurse)
        response = self.client.post(
            f"/api/v1/appointments/appointments/{foreign_appointment.id}/check_in/"
        )

        self.assertEqual(response.status_code, 404)
        foreign_appointment.refresh_from_db()
        self.assertEqual(foreign_appointment.status, "scheduled")
        self.assertIsNone(foreign_appointment.queue_number)

    def test_superuser_cannot_check_in_legacy_appointment_without_facility(self):
        legacy_appointment = Appointment.objects.create(
            patient=self.patient,
            provider=None,
            facility=None,
            appointment_date=date.today(),
            appointment_time=time(12, 30),
            duration=30,
            reason="Legacy appointment without facility",
            created_by=self.admin,
            status="scheduled",
        )

        self.admin.is_superuser = True
        self.admin.is_staff = True
        self.admin.save(update_fields=["is_superuser", "is_staff"])
        self.authenticate_as(self.admin)

        response = self.client.post(
            f"/api/v1/appointments/appointments/{legacy_appointment.id}/check_in/"
        )

        self.assertEqual(response.status_code, 400, response.data)
        legacy_appointment.refresh_from_db()
        self.assertEqual(legacy_appointment.status, "scheduled")
        self.assertIsNone(legacy_appointment.queue_number)
    def test_new_consultation_encounter_inherits_appointment_facility(self):
        appointment = self.make_appointment(
            provider=self.doctor,
            appointment_time=time(13, 0),
            status_value="checked_in",
        )

        self.authenticate_as(self.doctor)

        response = self.client.post(
            f"/api/v1/appointments/appointments/"
            f"{appointment.id}/start_consultation/"
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNotNone(response.data.get("encounter_id"))

        from apps.clinical.models import Encounter

        encounter = Encounter.objects.get(
            pk=response.data["encounter_id"]
        )
        self.assertEqual(encounter.doctor_id, self.doctor.id)
        self.assertEqual(encounter.facility_id, appointment.facility_id)
        self.assertEqual(encounter.facility_id, self.facility.id)

        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "consulting")
        self.assertEqual(appointment.encounter_id, encounter.id)

    def test_nurse_cannot_start_or_complete_consultation(self):
        self.authenticate_as(self.nurse)

        checked_in = self.make_appointment(
            provider=self.doctor,
            appointment_time=time(11, 0),
            status_value="checked_in",
        )
        consulting = self.make_appointment(
            provider=self.doctor,
            appointment_time=time(12, 0),
            status_value="consulting",
        )

        start_response = self.client.post(
            f"/api/v1/appointments/appointments/"
            f"{checked_in.id}/start_consultation/"
        )
        complete_response = self.client.post(
            f"/api/v1/appointments/appointments/"
            f"{consulting.id}/complete/"
        )

        self.assertEqual(start_response.status_code, 403)
        self.assertEqual(complete_response.status_code, 403)

        checked_in.refresh_from_db()
        consulting.refresh_from_db()
        self.assertEqual(checked_in.status, "checked_in")
        self.assertEqual(consulting.status, "consulting")

    def test_non_admin_cannot_manage_schedules_notes_or_reminders(self):
        self.authenticate_as(self.doctor)

        schedule_response = self.client.post(
            "/api/v1/appointments/schedules/",
            {
                "doctor": self.doctor.id,
                "day": "monday",
                "start_time": "09:00:00",
                "end_time": "17:00:00",
                "is_available": True,
            },
            format="json",
        )
        self.assertIn(schedule_response.status_code, (403, 404))

        note_response = self.client.post(
            "/api/v1/appointments/notes/",
            {
                "appointment": self.own_appointment.id,
                "author": self.doctor.id,
                "note": "Unauthorized note",
            },
            format="json",
        )
        self.assertIn(note_response.status_code, (403, 404))

        reminder_response = self.client.post(
            "/api/v1/appointments/reminders/",
            {
                "appointment": self.own_appointment.id,
                "sent": False,
                "reminder_time": "2030-01-01T09:00:00Z",
            },
            format="json",
        )
        self.assertIn(reminder_response.status_code, (403, 404))

    def test_admin_can_manage_schedules_notes_and_reminders(self):
        self.authenticate_as(self.admin)

        schedule_response = self.client.post(
            "/api/v1/appointments/schedules/",
            {
                "doctor": self.doctor.id,
                "day": "monday",
                "start_time": "09:00:00",
                "end_time": "17:00:00",
                "is_available": True,
            },
            format="json",
        )
        self.assertEqual(
            schedule_response.status_code, 201, schedule_response.data
        )

        note_response = self.client.post(
            "/api/v1/appointments/notes/",
            {
                "appointment": self.own_appointment.id,
                "author": self.admin.id,
                "note": "Administrative appointment note",
            },
            format="json",
        )
        self.assertEqual(
            note_response.status_code, 201, note_response.data
        )

        reminder_response = self.client.post(
            "/api/v1/appointments/reminders/",
            {
                "appointment": self.own_appointment.id,
                "sent": False,
                "reminder_time": "2030-01-01T09:00:00Z",
            },
            format="json",
        )
        self.assertEqual(
            reminder_response.status_code, 201, reminder_response.data
        )

    def test_doctor_cannot_create_appointment_for_another_provider(self):
        self.authenticate_as(self.doctor)
        payload = {
            "patient": self.patient.id,
            "appointment_date": date.today().isoformat(),
            "appointment_time": time(14, 0).isoformat(),
            "duration": 30,
            "reason": "Forged provider regression test",
            "appointment_type": "consultation",
            "priority": "routine",
            "provider": self.other_doctor.id,
        }

        response = self.client.post(
            "/api/v1/appointments/appointments/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(
            Appointment.objects.filter(
                patient=self.patient,
                provider=self.other_doctor,
                reason="Forged provider regression test",
            ).exists()
        )

    def test_doctor_cannot_change_payment_or_reminder_fields(self):
        self.authenticate_as(self.doctor)

        response = self.client.patch(
            f"/api/v1/appointments/appointments/{self.own_appointment.id}/",
            {
                "payment_status": "paid",
                "reminder_sent": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        self.own_appointment.refresh_from_db()
        self.assertEqual(self.own_appointment.payment_status, "pending")
        self.assertFalse(self.own_appointment.reminder_sent)
