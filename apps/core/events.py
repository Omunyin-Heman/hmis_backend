import logging

logger = logging.getLogger(__name__)


def send_dashboard_event(event_type: str, payload: dict):
    """
    Placeholder event dispatcher.

    This allows all HMIS modules to emit events without requiring
    Django Channels or Redis.

    Later this function can be upgraded to broadcast events via:
    - Django Channels
    - Redis Pub/Sub
    - WebSockets
    - Celery
    """

    logger.info(
        "[HMIS EVENT] %s | %s",
        event_type,
        payload,
    )

    return {
        "event": event_type,
        "payload": payload,
    }