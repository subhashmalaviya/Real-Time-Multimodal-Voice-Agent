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
    allowed_origins: tuple[str, ...] = tuple(os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"
    ).split(","))
    max_sessions: int = int(os.getenv("MAX_SESSIONS", "8"))
    session_seconds: int = int(os.getenv("SESSION_SECONDS", "1800"))


settings = Settings()
