"""Application configuration loaded from environment variables / `.env`.

Everything that can change between machines (API key, model name, DB path)
lives here, never hardcoded in the code. The model name is configurable
because free model lists on Groq/OpenRouter change often.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM provider — any OpenAI-compatible Chat Completions API (Groq, OpenRouter, ...)
    llm_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-20b"
    # "low" keeps gpt-oss fast; empty string = do not send the parameter at all
    llm_reasoning_effort: str = "low"
    llm_timeout_seconds: float = 20.0

    # How many times the model may fix an invalid answer (kept at 1-2 to avoid loops)
    max_repair_attempts: int = Field(default=2, ge=0, le=2)
    app_timezone: str = "Europe/Warsaw"

    database_path: str = "expenses.db"
    # Comma-separated list of allowed frontend origins
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
