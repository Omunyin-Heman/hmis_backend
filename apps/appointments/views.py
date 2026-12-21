from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.db import transaction

from django_filters.rest_framework import DjangoFilterBackend

from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied
from apps.core.permissions import IsAdmin
from rest_framework.response import Response

from apps.clinical.models import Encounter
from apps.core.models import Facility

from .models import (
    Appointment,
    AppointmentNote,
    AppointmentReminder,
    DoctorSchedule,
)

from .serializers import (
    AppointmentSerializer,
    AppointmentNoteSerializer,
    AppointmentReminderSerializer,
    DoctorScheduleSerializer,
)

from .services import broadcast_queue_update


# ==========================================================
# APPOINTMENTS
# ==========================================================

class AppointmentViewSet(viewsets.ModelViewSet):

    queryset = Appointment.objects.select_related(
        "patient",
        "provider",
        "department",
        "encounter",
    )

    serializer_class = AppointmentSerializer

    permission_classes = [IsAuthenticated]

    # Preserve appointment history; block permanent deletion.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        queryset = super().get_queryset()

        # Superusers retain global oversight.
        if user.is_superuser:
            return queryset

        facility_id = getattr(user, "facility_id", None)
        if not facility_id:
            return queryset.none()

        queryset = queryset.filter(facility_id=facility_id)
        role = getattr(user, "role", None)

        if role == "doctor":
            return queryset.filter(provider=user)

        if role in ("admin", "nurse"):
            return queryset

        return queryset.none()

    def get_permissions(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return [IsAuthenticated()]

        action_name = getattr(self, "action", None)

        if action_name == "destroy":
            return [IsAuthenticated()]

        if user.role == "admin":
            return [IsAuthenticated()]

        if user.role == "doctor" and action_name in {
            "list", "retrieve", "create", "update", "partial_update",
            "check_in", "start_consultation", "complete",
        }:
            return [IsAuthenticated()]

        if user.role == "nurse" and action_name in {
            "list", "retrieve", "check_in",
        }:
            return [IsAuthenticated()]

        return [IsAdmin()]

    def _get_locked_appointment(self, pk):
        queryset = Appointment.objects.select_for_update()
        user = self.request.user

        if not user.is_superuser:
            facility_id = getattr(user, "facility_id", None)
            if not facility_id:
                queryset = queryset.none()
            else:
                queryset = queryset.filter(facility_id=facility_id)

        # Keep doctor ownership inside the locked query as well.
        if getattr(user, "role", None) == "doctor":
            queryset = queryset.filter(provider=user)

        return get_object_or_404(queryset, pk=pk)

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]

    filterset_fields = [
        "status",
        "provider",
        "appointment_date",
        "department",
        "priority",
    ]

    search_fields = [
        "patient__first_name",
        "patient__last_name",
        "reason",
        "clinic_room",
    ]

    ordering_fields = [
        "appointment_date",
        "appointment_time",
        "status",
        "priority",
    ]

    ordering = [
        "appointment_date",
        "appointment_time",
    ]

    # ==========================================================
    # CREATE APPOINTMENT
    # ==========================================================

    def perform_create(self, serializer):

        patient = serializer.validated_data["patient"]
        facility_id = getattr(self.request.user, "facility_id", None)

        if not facility_id:
            raise PermissionDenied(
                "Your user account must be assigned to a facility before registering appointments."
            )

        # ------------------------------------------------------
        # GET NEXT VISIT NUMBER
        # ------------------------------------------------------

        last_visit = (
            Appointment.objects
            .filter(patient=patient)
            .order_by("-visit_number")
            .first()
        )

        visit_number = (
            last_visit.visit_number + 1
            if last_visit
            else 1
        )

        # ------------------------------------------------------
        # CREATE APPOINTMENT
        # ------------------------------------------------------

        provider = serializer.validated_data.get("provider")

        if self.request.user.role == "doctor":
            if provider is not None and provider != self.request.user:
                raise PermissionDenied(
                    "Doctors can create appointments only for themselves."
                )
            provider = self.request.user

        if provider is not None and provider.facility_id != facility_id:
            raise PermissionDenied(
                "The assigned provider must belong to your facility."
            )

        appointment = serializer.save(
            facility_id=facility_id,
            created_by=self.request.user,
            visit_number=visit_number,
            status="scheduled",
            provider=provider,
        )

        # ------------------------------------------------------
        # REAL-TIME UPDATE
        # ------------------------------------------------------

        broadcast_queue_update(
            "created",
            appointment,
        )

    def perform_update(self, serializer):
        if self.request.user.role == "doctor":
            provider = serializer.validated_data.get(
                "provider", serializer.instance.provider
            )
            if provider != self.request.user:
                raise PermissionDenied(
                    "Doctors cannot reassign appointments to another provider."
                )
        provider = serializer.validated_data.get(
            "provider", serializer.instance.provider
        )
        if provider is not None and provider.facility_id != serializer.instance.facility_id:
            raise PermissionDenied(
                "The assigned provider must belong to the appointment facility."
            )

        serializer.save()

    # ==========================================================
    # CHECK IN APPOINTMENT
    # ==========================================================

    @action(detail=True, methods=["post"])
    def check_in(self, request, pk=None):

        # ------------------------------------------------------
        # IMPORTANT
        #
        # Do NOT use select_for_update() + select_related()
        # here because encounter is nullable.
        # ------------------------------------------------------

        with transaction.atomic():

            appointment = self._get_locked_appointment(pk)

            # --------------------------------------------------
            # VALIDATE STATUS
            # --------------------------------------------------

            if appointment.status != "scheduled":

                return Response(
                    {
                        "detail": (
                            "Appointment cannot be checked in."
                        ),
                        "current_status": appointment.status,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # --------------------------------------------------
            # FACILITY VALIDATION AND QUEUE ALLOCATION LOCK
            # --------------------------------------------------

            if appointment.facility_id is None:
                return Response(
                    {
                        "detail": (
                            "Appointment has no facility and "
                            "cannot be checked in."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Serialize queue allocation within this facility.
            Facility.objects.select_for_update().get(
                pk=appointment.facility_id
            )

            # GENERATE QUEUE NUMBER
            #
            # Queue number is unique per provider per day.
            # --------------------------------------------------

            if appointment.queue_number is None:

                last_queue = (
                    Appointment.objects
                    .filter(
                        facility_id=appointment.facility_id,
                        appointment_date=appointment.appointment_date,
                        provider=appointment.provider,
                        queue_number__isnull=False,
                    )
                    .exclude(id=appointment.id)
                    .order_by("-queue_number")
                    .first()
                )

                if last_queue and last_queue.queue_number:

                    appointment.queue_number = (
                        last_queue.queue_number + 1
                    )

                else:

                    appointment.queue_number = 1

            # --------------------------------------------------
            # UPDATE CHECK-IN
            # --------------------------------------------------

            appointment.status = "checked_in"

            appointment.checked_in_at = timezone.now()

            appointment.save(
                update_fields=[
                    "status",
                    "checked_in_at",
                    "queue_number",
                    "updated_at",
                ]
            )

        # ------------------------------------------------------
        # REAL-TIME UPDATE
        # ------------------------------------------------------

        broadcast_queue_update(
            "checked_in",
            appointment,
        )

        # ------------------------------------------------------
        # REFRESH
        # ------------------------------------------------------

        appointment.refresh_from_db()

        # ------------------------------------------------------
        # RETURN UPDATED APPOINTMENT
        # ------------------------------------------------------

        return Response(
            AppointmentSerializer(appointment).data,
            status=status.HTTP_200_OK,
        )

    # ==========================================================
    # START CONSULTATION
    # ==========================================================

    @action(detail=True, methods=["post"])
    def start_consultation(self, request, pk=None):

        # ------------------------------------------------------
        # TRANSACTION
        # ------------------------------------------------------

        with transaction.atomic():

            # --------------------------------------------------
            # IMPORTANT
            #
            # Lock ONLY the Appointment row.
            #
            # Do NOT use select_related() here.
            #
            # PostgreSQL does not allow FOR UPDATE on the
            # nullable side of the Encounter LEFT JOIN.
            # --------------------------------------------------

            appointment = self._get_locked_appointment(pk)

            # --------------------------------------------------
            # VALIDATE STATUS
            # --------------------------------------------------

            if appointment.status != "checked_in":

                return Response(
                    {
                        "detail": (
                            "Patient must be checked in "
                            "before consultation can start."
                        ),
                        "current_status": appointment.status,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not appointment.facility_id:
                return Response(
                    {"detail": "This appointment has no facility assigned. Reconcile it before consultation."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # --------------------------------------------------
            # GET ENCOUNTER
            #
            # Do this separately from the locked appointment.
            # --------------------------------------------------

            encounter = None

            if appointment.encounter_id:

                encounter = (
                    Encounter.objects
                    .get(id=appointment.encounter_id)
                )

                # ----------------------------------------------
                # VERIFY EXISTING ENCOUNTER FACILITY
                # ----------------------------------------------

                if encounter.facility_id != appointment.facility_id:
                    return Response(
                        {"detail": "The existing encounter belongs to a different facility."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # ----------------------------------------------
                # REACTIVATE EXISTING ENCOUNTER
                # ----------------------------------------------

                encounter.status = "CONSULTATION"

                encounter.save(
                    update_fields=[
                        "status",
                        "updated_at",
                    ]
                )

            else:

                # ----------------------------------------------
                # CREATE NEW ENCOUNTER
                # ----------------------------------------------

                doctor = appointment.provider or request.user

                encounter = Encounter.objects.create(
                    patient=appointment.patient,
                    doctor=doctor,
                    facility_id=appointment.facility_id,
                    encounter_type="OPD",
                    visit_number=str(
                        appointment.visit_number
                    ),
                    status="CONSULTATION",
                    created_by=request.user,
                )

                # ----------------------------------------------
                # CONNECT APPOINTMENT TO ENCOUNTER
                # ----------------------------------------------

                appointment.encounter = encounter

            # --------------------------------------------------
            # UPDATE APPOINTMENT
            # --------------------------------------------------

            appointment.status = "consulting"

            appointment.consultation_started_at = timezone.now()

            appointment.save(
                update_fields=[
                    "encounter",
                    "status",
                    "consultation_started_at",
                    "updated_at",
                ]
            )

        # ======================================================
        # REAL-TIME UPDATE
        # ======================================================

        broadcast_queue_update(
            "consultation_started",
            appointment,
        )

        # ------------------------------------------------------
        # REFRESH APPOINTMENT
        # ------------------------------------------------------

        appointment.refresh_from_db()

        # ------------------------------------------------------
        # SERIALIZE
        # ------------------------------------------------------

        data = AppointmentSerializer(
            appointment
        ).data

        data["encounter_id"] = encounter.id

        return Response(
            data,
            status=status.HTTP_200_OK,
        )

    # ==========================================================
    # COMPLETE CONSULTATION
    # ==========================================================

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):

        with transaction.atomic():

            # --------------------------------------------------
            # LOCK ONLY APPOINTMENT
            #
            # Do NOT select_related("encounter") here.
            # --------------------------------------------------

            appointment = self._get_locked_appointment(pk)

            # --------------------------------------------------
            # VALIDATE STATUS
            # --------------------------------------------------

            if appointment.status != "consulting":

                return Response(
                    {
                        "detail": (
                            "Consultation has not started."
                        ),
                        "current_status": appointment.status,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # --------------------------------------------------
            # CLOSE ENCOUNTER
            # --------------------------------------------------

            if appointment.encounter_id:

                encounter = (
                    Encounter.objects
                    .get(id=appointment.encounter_id)
                )

                encounter.status = "COMPLETED"

                encounter.end_time = timezone.now()

                encounter.save(
                    update_fields=[
                        "status",
                        "end_time",
                        "updated_at",
                    ]
                )

            # --------------------------------------------------
            # COMPLETE APPOINTMENT
            # --------------------------------------------------

            appointment.status = "completed"

            appointment.completed_at = timezone.now()

            appointment.save(
                update_fields=[
                    "status",
                    "completed_at",
                    "updated_at",
                ]
            )

        # ======================================================
        # REAL-TIME UPDATE
        # ======================================================

        broadcast_queue_update(
            "completed",
            appointment,
        )

        # ------------------------------------------------------
        # REFRESH
        # ------------------------------------------------------

        appointment.refresh_from_db()

        # ------------------------------------------------------
        # RETURN
        # ------------------------------------------------------

        return Response(
            AppointmentSerializer(
                appointment
            ).data,
            status=status.HTTP_200_OK,
        )


# ==========================================================
# DOCTOR SCHEDULES
# ==========================================================

class DoctorScheduleViewSet(viewsets.ModelViewSet):

    queryset = DoctorSchedule.objects.select_related(
        "doctor",
    )

    serializer_class = DoctorScheduleSerializer

    permission_classes = [IsAdmin]


# ==========================================================
# APPOINTMENT NOTES
# ==========================================================

class AppointmentNoteViewSet(viewsets.ModelViewSet):

    queryset = AppointmentNote.objects.select_related(
        "appointment",
        "author",
    )

    serializer_class = AppointmentNoteSerializer

    permission_classes = [IsAdmin]


# ==========================================================
# APPOINTMENT REMINDERS
# ==========================================================

class AppointmentReminderViewSet(viewsets.ModelViewSet):

    queryset = AppointmentReminder.objects.select_related(
        "appointment",
    )

    serializer_class = AppointmentReminderSerializer

    permission_classes = [IsAdmin]
