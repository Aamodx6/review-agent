"""Application settings loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    tiger_database_url: str = "postgres://postgres:postgres@localhost:5432/review_agent?sslmode=disable"
    redis_url: str = "redis://localhost:6379/0"
    openai_api_key: str = ""
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "openai/gpt-4o-mini"
    github_app_id: str = ""
    github_webhook_secret: str = "dev-webhook-secret"
    github_token: str = ""
    daily_budget_usd: float = 10.0
    confidence_threshold: float = 0.75
