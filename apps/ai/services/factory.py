from django.conf import settings

from apps.ai.providers.openai_provider import OpenAIProvider
from apps.ai.providers.gemini_provider import GeminiProvider
from apps.ai.providers.local_provider import LocalProvider


class AIServiceFactory:

    @staticmethod
    def get_provider():
        provider = getattr(settings, "AI_PROVIDER", "openai")

        if provider == "openai":
            return OpenAIProvider()

        if provider == "gemini":
            return GeminiProvider()

        if provider == "local":
            return LocalProvider()

        raise ValueError(f"Unknown AI provider: {provider}")