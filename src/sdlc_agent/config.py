from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"

    # GitHub App (later)
    github_app_id: str | None = None
    github_installation_id: str | None = None
    github_private_key_pem: str | None = None

    # LLM (OpenAI-compatible)
    llm_provider: str = "mock"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_temperature: float = 0.2
