"""FastAPI dependency providers for DB sessions, tools, LLM provider, and agent."""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ticketpilot.agent.loop import TicketPilotAgent
from ticketpilot.config import Settings, get_settings
from ticketpilot.llm.base import LLMProvider
from ticketpilot.llm.factory import build_llm_provider
from ticketpilot.tools.registry import ToolRegistry


def get_app_settings() -> Settings:
    """Return application settings."""
    return get_settings()


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session from app state."""
    factory = request.app.state.session_factory
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_tool_registry(request: Request) -> ToolRegistry:
    """Return the shared ToolRegistry attached to app state."""
    return request.app.state.tool_registry


def get_llm_provider(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LLMProvider:
    """Instantiate the configured LLM provider."""
    return build_llm_provider(settings)


def get_agent(
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TicketPilotAgent:
    """Construct a TicketPilotAgent instance for the current request."""
    return TicketPilotAgent(
        provider=provider,
        registry=registry,
        settings=settings,
        prompt_version=settings.prompt_version,
    )
