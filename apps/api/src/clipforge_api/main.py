"""FastAPI application factory."""

from __future__ import annotations

import logging

import structlog
from fastapi import FastAPI

from clipforge_api.routes import clips, system, videos


def create_app() -> FastAPI:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    )
    app = FastAPI(
        title="ClipForge API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json"
    )
    app.include_router(system.public)
    app.include_router(system.router)
    app.include_router(videos.router)
    app.include_router(clips.router)
    return app


app = create_app()
