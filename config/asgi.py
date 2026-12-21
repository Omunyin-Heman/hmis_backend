"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.
"""

import os

from django.core.asgi import get_asgi_application

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack

import apps.clinical.routing
import apps.realtime.routing

import apps.appointments.routing

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Django ASGI application
django_asgi_app = get_asgi_application()

application = ProtocolTypeRouter({

    "http": django_asgi_app,

    "websocket": AuthMiddlewareStack(

        URLRouter(

            apps.clinical.routing.websocket_urlpatterns
            + apps.realtime.routing.websocket_urlpatterns
            + apps.appointments.routing.websocket_urlpatterns

        )

    ),

})