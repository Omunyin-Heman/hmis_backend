from openai import OpenAI
from django.conf import settings

from apps.ai.services.base import BaseAIProvider


class OpenAIProvider(BaseAIProvider):

    def __init__(self):
        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY
        )

    def generate(self, prompt: str):

        response = self.client.responses.create(
            model="gpt-5",
            input=prompt,
        )

        return response.output_text

    def chat(self, messages):

        response = self.client.responses.create(
            model="gpt-5",
            input=messages,
        )

        return response.output_text

    def embeddings(self, text):

        response = self.client.embeddings.create(
            model="text-embedding-3-small",
            input=text,
        )

        return response.data[0].embedding