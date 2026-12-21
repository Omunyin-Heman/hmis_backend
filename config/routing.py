# config/routing.py

from django.urls import re_path
from apps.core.consumers import SecurityConsumer

websocket_urlpatterns = [
    re_path(r"ws/security/$", SecurityConsumer.as_asgi()),
]

# ===================================
# AI SETTINGS
# ===================================

AI_PROVIDER = "openai"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

OLLAMA_BASE_URL = "http://localhost:11434"