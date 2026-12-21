from asgiref.sync import async_to_sync

from channels.layers import get_channel_layer


def broadcast_queue_update(event, appointment):

    channel_layer = get_channel_layer()

    async_to_sync(channel_layer.group_send)(
        "appointments_queue",
        {
            "type": "queue_update",
            "message": {
                "event": event,
                "appointment_id": appointment.id,
                "patient": str(appointment.patient),
                "provider": (
                    appointment.provider.get_full_name()
                    if appointment.provider
                    else None
                ),
                "status": appointment.status,
                "queue_number": appointment.queue_number,
                "appointment_date": str(appointment.appointment_date),
                "appointment_time": str(appointment.appointment_time),
            },
        },
    )