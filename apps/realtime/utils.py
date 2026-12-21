from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def send_dashboard_event(event_type: str, payload=None):
    """
    Broadcast dashboard events to all connected clients.
    """

    channel_layer = get_channel_layer()

    async_to_sync(channel_layer.group_send)(
        "dashboard",
        {
            "type": "dashboard_message",
            "data": {
                "type": event_type,
                "payload": payload or {},
            },
        },
    )