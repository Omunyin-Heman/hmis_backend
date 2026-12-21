import requests

from django.conf import settings

from apps.ai.services.base import BaseAIProvider


class LocalProvider(BaseAIProvider):

    def generate(self, prompt):

        response = requests.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json={
                "model": "llama3",
                "prompt": prompt,
                "stream": False,
            },
            timeout=120,
        )

        response.raise_for_status()

        return response.json()["response"]

    def chat(self, messages):

        return self.generate(messages)

    def embeddings(self, text):

        raise NotImplementedError