from django.urls import re_path

from .consumers import AppointmentQueueConsumer

websocket_urlpatterns = [
    re_path(
        r"ws/appointments/$",
        AppointmentQueueConsumer.as_asgi(),
    ),
]
