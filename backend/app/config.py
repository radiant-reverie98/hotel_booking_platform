from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    cors_origins: list[str] = ["http://localhost:5173"]
    allow_demo_bookings: bool = False
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    clerk_issuer: str = ""
    clerk_authorized_parties: list[str] = ["http://localhost:5173"]
    ai_api_key: str = ""
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_embedding_api_key: str = ""
    ai_embedding_base_url: str = ""
    ai_embedding_model: str = "text-embedding-3-small"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
