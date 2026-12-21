import logging

from apps.ai.models import AIRequest

logger = logging.getLogger(__name__)


class AuditService:
    """
    Records every AI interaction.

    This becomes the permanent audit trail
    for legal compliance and analytics.
    """

    @staticmethod
    def log(
        *,
        user=None,
        module="clinical",
        model=None,
        prompt="",
        response=None,
        tokens=0,
        processing_time=0,
        status="completed",
    ):

        try:

            return AIRequest.objects.create(
                user=user,
                module=module,
                model=model,
                prompt=prompt,
                response=response or {},
                tokens_used=tokens,
                processing_time=processing_time,
                status=status,
            )

        except Exception as exc:

            logger.exception(
                "Failed to write AI audit log: %s",
                exc,
            )

            return None