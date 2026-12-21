from rest_framework.routers import DefaultRouter

from .views import (
    AppointmentViewSet,
    AppointmentNoteViewSet,
    AppointmentReminderViewSet,
    DoctorScheduleViewSet,
)

router = DefaultRouter()

router.register(
    r"appointments",
    AppointmentViewSet,
    basename="appointments",
)

router.register(
    r"schedules",
    DoctorScheduleViewSet,
    basename="doctor-schedules",
)

router.register(
    r"notes",
    AppointmentNoteViewSet,
    basename="appointment-notes",
)

router.register(
    r"reminders",
    AppointmentReminderViewSet,
    basename="appointment-reminders",
)

urlpatterns = router.urls