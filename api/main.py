"""FastAPI application entrypoint for TicketPilot."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.routes.commerce import router as commerce_router
from api.routes.review import router as review_router
from api.routes.tickets import router as tickets_router
from api.routes.traces import router as traces_router
from scripts.seed_db import seed_database
from ticketpilot.config import Settings, get_settings
from ticketpilot.db.engine import create_db_engine, get_session_factory, init_db
from ticketpilot.tools.registry import ToolRegistry


def create_app(
    settings: Settings | None = None,
    *,
    auto_seed: bool = True,
) -> FastAPI:
    """Build and configure the FastAPI application."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine = create_db_engine(cfg.database_url)
        init_db(engine)
        factory = get_session_factory(engine)
        if auto_seed:
            with factory() as session:
                seed_database(session, reset=False)

        application.state.db_engine = engine
        application.state.session_factory = factory
        application.state.tool_registry = ToolRegistry(cfg.policies_dir)
        yield
        engine.dispose()

    application = FastAPI(
        title="TicketPilot API",
        description="E-commerce support ticket triage agent with guarded tools and human review.",
        version="0.1.0",
        lifespan=lifespan,
    )

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "prompt_version": cfg.prompt_version}

    application.include_router(tickets_router)
    application.include_router(review_router)
    application.include_router(traces_router)
    application.include_router(commerce_router)
    return application


app = create_app()
