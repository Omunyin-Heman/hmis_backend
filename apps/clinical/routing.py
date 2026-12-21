from django.urls import re_path

from .consumers import (
    VitalConsumer,
    ICUVitalsConsumer,
    ICUAlertConsumer,
    ICUMonitorConsumer,
)

websocket_urlpatterns = [
    # General patient vitals
    re_path(
        r"^ws/vitals/(?P<encounter_id>\d+)/$",
        VitalConsumer.as_asgi(),
    ),

    # ICU patient vitals
    re_path(
        r"^ws/icu/vitals/(?P<encounter_id>\d+)/$",
        ICUVitalsConsumer.as_asgi(),
    ),

    # Global ICU alerts
    re_path(
        r"^ws/alerts/$",
        ICUAlertConsumer.as_asgi(),
    ),

    # ICU monitor
    re_path(
        r"^ws/icu/(?P<encounter_id>\d+)/$",
        ICUMonitorConsumer.as_asgi(),
    ),
]