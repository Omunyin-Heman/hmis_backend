from unittest.mock import MagicMock, patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from apps.ai.providers.gemini_provider import GeminiProvider


@override_settings(GEMINI_API_KEY="test-gemini-key")
class GeminiProviderTests(SimpleTestCase):

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_initializes_client_with_configured_api_key(self, client_class):
        provider = GeminiProvider()

        client_class.assert_called_once_with(
            api_key="test-gemini-key"
        )
        self.assertEqual(provider.model_name, "gemini-2.5-pro")

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_generate_returns_response_text(self, client_class):
        client = client_class.return_value
        client.models.generate_content.return_value.text = "Generated answer"

        provider = GeminiProvider()
        result = provider.generate("Test prompt")

        self.assertEqual(result, "Generated answer")
        client.models.generate_content.assert_called_once_with(
            model="gemini-2.5-pro",
            contents="Test prompt",
        )

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_chat_accepts_plain_string(self, client_class):
        client = client_class.return_value
        chat = MagicMock()
        chat.send_message.return_value.text = "Chat answer"
        client.chats.create.return_value = chat

        provider = GeminiProvider()
        result = provider.chat("Hello Gemini")

        self.assertEqual(result, "Chat answer")
        client.chats.create.assert_called_once_with(
            model="gemini-2.5-pro",
        )
        chat.send_message.assert_called_once_with(
            message="Hello Gemini",
        )

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_chat_converts_role_history(self, client_class):
        client = client_class.return_value
        chat = MagicMock()
        chat.send_message.return_value.text = "Follow-up answer"
        client.chats.create.return_value = chat

        provider = GeminiProvider()

        messages = [
            {"role": "user", "content": "My first question"},
            {"role": "assistant", "content": "First answer"},
            {"role": "user", "content": "My follow-up"},
        ]

        result = provider.chat(messages)

        self.assertEqual(result, "Follow-up answer")
        client.chats.create.assert_called_once_with(
            model="gemini-2.5-pro",
            history=[
                {
                    "role": "user",
                    "parts": [{"text": "My first question"}],
                },
                {
                    "role": "model",
                    "parts": [{"text": "First answer"}],
                },
            ],
        )
        chat.send_message.assert_called_once_with(
            message="My follow-up",
        )

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_generate_rejects_empty_prompt(self, client_class):
        provider = GeminiProvider()

        with self.assertRaises(ValueError):
            provider.generate(" ")

        client_class.return_value.models.generate_content.assert_not_called()

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_chat_rejects_unsupported_role(self, client_class):
        provider = GeminiProvider()

        with self.assertRaises(ValueError):
            provider.chat([
                {"role": "system", "content": "System instruction"},
                {"role": "user", "content": "Hello"},
            ])

    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_embeddings_remain_unimplemented(self, client_class):
        provider = GeminiProvider()

        with self.assertRaises(NotImplementedError):
            provider.embeddings("sample text")


class GeminiProviderConfigurationTests(SimpleTestCase):

    @override_settings(GEMINI_API_KEY="")
    @patch("apps.ai.providers.gemini_provider.genai.Client")
    def test_missing_api_key_raises_configuration_error(self, client_class):
        with self.assertRaises(ImproperlyConfigured):
            GeminiProvider()

        client_class.assert_not_called()
