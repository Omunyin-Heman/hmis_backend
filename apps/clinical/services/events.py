from apps.realtime.utils import send_dashboard_event


def emit_event(event_type: str, payload: dict):
    """
    Emit a realtime clinical event.
    """

    try:
        send_dashboard_event(
            event_type=event_type,
            data=payload,
        )
    except Exception:
        # Never crash clinical workflow
        pass


def broadcast_event(event_type: str, payload: dict):
    """
    Broadcast system-wide clinical event.
    """

    emit_event(event_type, payload)