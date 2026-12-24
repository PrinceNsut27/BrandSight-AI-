"""Shared pytest fixtures for isolated SQLite database tests."""

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.init_db import init_db
from app.db.session import create_db_engine, create_session_factory


@pytest.fixture()
def db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Provide a fresh, isolated file-backed SQLite engine per test."""
    db_file = tmp_path / "test_brandsight.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}", echo=False)
    init_db(engine=engine, seed_platforms=False)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    """Provide a SQLAlchemy session bound to the isolated test engine."""
    factory = create_session_factory(db_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()
