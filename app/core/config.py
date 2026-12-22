from pydantic_settings import BaseSettings, SettingsConfigDict
from hashlib import sha256
from os import getenv
from typing import ClassVar, Literal

from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    # A class variable keeps the chat model fixed even when .env contains CHAT_MODEL.
    CHAT_MODEL: ClassVar[str] = "nvidia/nemotron-3.5-lightning:free"
    ROUTING_MODE: Literal["off", "shadow", "live"] = "shadow"
    ROUTING_METHOD: Literal["rules", "mf"] = "rules"
    ROUTING_THRESHOLD: float = Field(default=0.5, ge=0, le=1)
    ROUTING_LIGHT_MODEL: ClassVar[str] = "liquid/lfm-3-1.7b:free"
    ROUTING_EVAL_MODEL: ClassVar[str] = "recursive/flint-v1.1:free"

    @property
    def cache_namespace(self) -> str:
        return self.model_cache_namespace(self.CHAT_MODEL)

    @staticmethod
    def model_cache_namespace(model: str) -> str:
        # Both cache layers use this namespace to isolate responses by model.
        return "openrouter_v1_" + sha256(model.encode()).hexdigest()[:24]
    REDIS_URL: str = "redis://redis:6379/0"
    QDRANT_URL: str = "http://qdrant:6333"
    QDRANT_API_KEY: str = ""
    AGENT_MODEL: str = ""
    AGENT_DATABASE_URL: str = ""
    AGENT_CARRIER_URL: str = ""
    AGENT_CARRIER_TOKEN: str = ""
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = (
        f"{getenv('RENDER_EXTERNAL_URL', 'http://127.0.0.1:5173').rstrip('/')}"
        "/api/v1/auth/google/callback"
    )


settings = Settings()
