"""Environment configuration; credentials never leave the server."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    api_key: str = os.getenv("OPENAI_API_KEY", "")
    model: str = os.getenv("OPENAI_MODEL", "gpt-realtime")
    voice: str = os.getenv("OPENAI_VOICE", "marin")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025")
    gemini_voice: str = os.getenv("GEMINI_VOICE", "Aoede")
    live_provider: str = os.getenv("LIVE_PROVIDER", "auto").lower()
    allowed_origins: tuple[str, ...] = tuple(os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"
    ).split(","))
    max_sessions: int = int(os.getenv("MAX_SESSIONS", "8"))
    session_seconds: int = int(os.getenv("SESSION_SECONDS", "1800"))

    @property
    def active_live_provider(self) -> str | None:
        if self.live_provider == "gemini" and self.gemini_api_key:
            return "gemini"
        if self.live_provider == "openai" and self.api_key:
            return "openai"
        if self.live_provider == "auto":
            if self.gemini_api_key:
                return "gemini"
            if self.api_key:
                return "openai"
        return None

    @property
    def active_live_model(self) -> str:
        return self.gemini_model if self.active_live_provider == "gemini" else self.model


settings = Settings()
