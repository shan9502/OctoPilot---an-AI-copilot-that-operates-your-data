"""Application entry point — FastAPI application factory + uvicorn runner."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.connections import create_connection_routes
from app.api.routes.conversations import create_conversation_routes
from app.api.routes.interactions import create_interaction_routes
from app.config import get_settings
from app.exceptions import AppError
from app.logging import get_logger, setup_logging
from app.services import create_services

logger = get_logger(__name__)

# ── Global services reference (set during lifespan) ────────────────────────
_services = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    global _services
    settings = get_settings()
    setup_logging(level="DEBUG" if settings.api_debug else "INFO")
    logger.info("Starting Agentic Database Interface v0.1.0")

    _services = create_services(settings)

    # Attach routes with injected services
    app.include_router(create_connection_routes(_services))
    app.include_router(create_interaction_routes(_services))
    app.include_router(create_conversation_routes(_services))

    yield

    # Shutdown — disconnect all active connectors
    if _services:
        for cid in list(_services._connectors.keys()):
            _services.remove_connector(cid)
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Agentic Database Interface",
        description="Natural language CRUD operations on SQL databases",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS — allow all for MVP
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Global exception handler
    @app.exception_handler(AppError)
    async def app_error_handler(request, exc: AppError):
        from fastapi.responses import JSONResponse

        status_map = {
            "ConnectionNotFoundError": 404,
            "SchemaNotFoundError": 404,
            "ExecutionNotFoundError": 404,
            "SQLValidationError": 422,
            "DangerousQueryError": 403,
            "LLMError": 502,
            "LLMTimeoutError": 504,
            "QueryTimeoutError": 504,
        }
        status = status_map.get(type(exc).__name__, 500)
        return JSONResponse(
            status_code=status,
            content={"error": exc.message, "detail": exc.detail},
        )

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "0.1.0"}

    return app


# ── Runner ─────────────────────────────────────────────────────────────────

app = create_app()


def start():
    """CLI entry point for `uv run start`."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_debug,
    )


if __name__ == "__main__":
    start()
