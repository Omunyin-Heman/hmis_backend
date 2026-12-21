# apps/core/services.py
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

def broadcast_security_event(event):
    pass

def detect_threats(user, request):
    return None