from pydantic_settings import BaseSettings, SettingsConfigDict
from hashlib import sha256
from typing import ClassVar


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    # A class variable keeps the chat model fixed even when .env contains CHAT_MODEL.
    CHAT_MODEL: ClassVar[str] = "nvidia/nemotron-3.5-lightning:free"

    @property
    def cache_namespace(self) -> str:
        # Both cache layers use this namespace to isolate responses by model.
        return "openrouter_v1_" + sha256(self.CHAT_MODEL.encode()).hexdigest()[:24]
    REDIS_URL: str = "redis://redis:6379/0"
    QDRANT_URL: str = "http://qdrant:6333"
    AGENT_MODEL: str = ""
    AGENT_DATABASE_URL: str = ""
    AGENT_CARRIER_URL: str = ""
    AGENT_CARRIER_TOKEN: str = ""
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://127.0.0.1:5173/api/v1/auth/google/callback"


settings = Settings()
