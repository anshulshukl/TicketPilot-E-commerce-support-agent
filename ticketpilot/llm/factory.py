"""Provider factory reading configuration from environment variables."""

from __future__ import annotations

from pathlib import Path

from ticketpilot.config import Settings, get_settings
from ticketpilot.llm.anthropic_client import AnthropicProvider
from ticketpilot.llm.base import LLMProvider
from ticketpilot.llm.gemini import GeminiProvider
from ticketpilot.llm.openai_client import OpenAIProvider
from ticketpilot.llm.replay import ReplayLLMProvider


def build_llm_provider(
    settings: Settings | None = None,
    *,
    replay_path: Path | None = None,
) -> LLMProvider:
    """Instantiate the configured LLMProvider from settings/env vars."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider.strip().lower()

    if provider == "gemini":
        return GeminiProvider(api_key=cfg.gemini_api_key or "", model_name=cfg.llm_model)
    if provider == "anthropic":
        return AnthropicProvider(api_key=cfg.anthropic_api_key or "", model_name=cfg.llm_model)
    if provider == "openai":
        return OpenAIProvider(api_key=cfg.openai_api_key or "", model_name=cfg.llm_model)
    if provider == "replay":
        path = replay_path or Path("evals/replay_recordings.jsonl")
        return ReplayLLMProvider(recordings_path=path)

    raise ValueError(
        f"Unsupported LLM_PROVIDER='{cfg.llm_provider}'. Choose gemini, anthropic, openai, or replay."
    )
