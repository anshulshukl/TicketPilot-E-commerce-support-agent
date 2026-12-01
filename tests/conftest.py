"""Shared pytest fixtures for TicketPilot."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from scripts.seed_db import seed_database
from ticketpilot.db.engine import create_db_engine, get_session_factory, init_db


@pytest.fixture()
def db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Create an isolated temporary SQLite database per test."""
    db_path = tmp_path / "test_ticketpilot.db"
    engine = create_db_engine(f"sqlite:///{db_path}")
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def session_factory(db_engine: Engine) -> sessionmaker[Session]:
    """Return a sessionmaker bound to the test SQLite engine."""
    return get_session_factory(db_engine)


@pytest.fixture()
def seeded_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Provide a session pre-seeded with deterministic commerce data."""
    with session_factory() as session:
        seed_database(session, reset=True)
        yield session
