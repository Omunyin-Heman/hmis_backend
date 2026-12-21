from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from google import genai

from apps.ai.services.base import BaseAIProvider


class GeminiProvider(BaseAIProvider):
    """
    Gemini implementation using Google's current google-genai SDK.
    """

    def __init__(self):
        api_key = getattr(settings, "GEMINI_API_KEY", None)

        if not api_key:
            raise ImproperlyConfigured(
                "GEMINI_API_KEY must be configured to use the Gemini provider."
            )

        self.model_name = getattr(
            settings,
            "GEMINI_MODEL",
            "gemini-2.5-pro",
        )

        self.client = genai.Client(api_key=api_key)

    def generate(self, prompt: str):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Gemini prompt must be a non-empty string.")

        response = self.client.models.generate_content(
            model=self.model_name,
            contents=prompt,
        )

        return response.text or ""

    def chat(self, messages):
        """
        Accept either:
        - A plain string.
        - A list of dictionaries containing role and content.

        Supported roles are user and assistant/model.
        The final message must be from the user.
        """

        if isinstance(messages, str):
            if not messages.strip():
                raise ValueError("Gemini chat message cannot be empty.")

            chat = self.client.chats.create(
                model=self.model_name,
            )

            response = chat.send_message(message=messages)
            return response.text or ""

        if not isinstance(messages, list) or not messages:
            raise ValueError(
                "Gemini chat expects a non-empty string or message list."
            )

        history = []

        for index, item in enumerate(messages):
            if not isinstance(item, dict):
                raise ValueError(
                    "Each chat message must be a dictionary."
                )

            role = str(item.get("role", "")).strip().lower()
            content = item.get("content")

            if not isinstance(content, str) or not content.strip():
                raise ValueError(
                    "Every chat message must have non-empty string content."
                )

            if role == "user":
                sdk_role = "user"
            elif role in ("assistant", "model"):
                sdk_role = "model"
            else:
                raise ValueError(
                    f"Unsupported Gemini chat role: {role or 'missing'}."
                )

            history.append({
                "role": sdk_role,
                "parts": [{"text": content}],
            })

        if history[-1]["role"] != "user":
            raise ValueError(
                "The final Gemini chat message must have the user role."
            )

        final_message = history.pop()

        chat = self.client.chats.create(
            model=self.model_name,
            history=history,
        )

        response = chat.send_message(
            message=final_message["parts"][0]["text"],
        )

        return response.text or ""

    def embeddings(self, text):
        raise NotImplementedError(
            "Gemini embeddings are not implemented."
        )
