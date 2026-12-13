"""Providers emit audio/text/done events with a generation epoch."""
from app.config import settings
from app.providers.gemini_live import GeminiLiveProvider
from app.providers.mock import MockProvider
from app.providers.realtime import RealtimeProvider


def create_provider(mode: str, emit):
    if mode == "mock":
        return MockProvider(emit)
    if settings.active_live_provider == "gemini":
        return GeminiLiveProvider(emit)
    if settings.active_live_provider == "openai":
        return RealtimeProvider(emit)
    raise ValueError("Live mode requires GEMINI_API_KEY or OPENAI_API_KEY in the server environment")
