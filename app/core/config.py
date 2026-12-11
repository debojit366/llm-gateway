from pydantic_settings import BaseSettings, SettingsConfigDict
from hashlib import sha256
from typing import ClassVar


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "development"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    CHAT_MODEL: ClassVar[str] = "meta/muse-ember-1.1:free"

    @property
    def cache_namespace(self) -> str:
        return "openrouter_v1_" + sha256(self.CHAT_MODEL.encode()).hexdigest()[:24]
    REDIS_URL: str = "redis://redis:6379/0"
    QDRANT_URL: str = "http://qdrant:6333"


settings = Settings()
