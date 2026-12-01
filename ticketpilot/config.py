"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for TicketPilot."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(default="sqlite:///./ticketpilot.db")
    policies_dir: Path = Field(default=Path("policies"))

    # LLM configuration
    llm_provider: str = Field(default="replay")
    llm_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)
    openai_api_key: str | None = Field(default=None)

    # Agent & guardrail parameters
    prompt_version: str = Field(default="v1.1.0")
    agent_max_steps: int = Field(default=6, ge=1, le=20)
    agent_step_timeout_seconds: float = Field(default=30.0, gt=0.0)
    confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    refund_approval_threshold_inr: float = Field(default=5000.0, gt=0.0)
    standard_return_window_days: int = Field(default=10, ge=1)
    electronics_return_window_days: int = Field(default=7, ge=1)

    # Service endpoints
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000)
    ui_port: int = Field(default=8501)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
