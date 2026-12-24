"""FastAPI application entry point for BrandSight AI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.routes import analytics, audits, health, queries, recommendations, reports, responses
from app.config import get_settings
from app.db.init_db import init_db


def _configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and baseline platforms safely on startup."""
    _configure_logging()
    init_db(seed_platforms=True)
    yield


def create_app() -> FastAPI:
    """Create and configure the BrandSight AI FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        version="0.1.0",
        description=(
            "AI Search Intelligence & Brand Visibility Platform API. "
            "Audits collected AI responses, benchmarks competitors, analyzes citations, "
            "and generates evidence-linked GEO/AEO recommendations."
        ),
        lifespan=lifespan,
    )

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(audits.router)
    app.include_router(queries.router)
    app.include_router(responses.router)
    app.include_router(analytics.router)
    app.include_router(recommendations.router)
    app.include_router(reports.router)

    return app


app = create_app()
