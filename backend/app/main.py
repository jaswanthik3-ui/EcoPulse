
"""FastAPI application entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import close_mongo_connection, connect_to_mongo, ping_database
from app.api.routes.analytics import router as analytics_router
from app.api.routes.auth import router as auth_router
from app.api.routes.carbon import router as carbon_router
from app.api.routes.chat import router as chat_router
from app.api.routes.dual_mode import router as dual_mode_router
from app.api.routes.goals import router as goals_router
from app.api.routes.platform import router as platform_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.reports import router as reports_router
from app.api.routes.usage import router as usage_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Manage application startup and shutdown resources."""
    await connect_to_mongo()
    try:
        yield
    finally:
        await close_mongo_connection()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend API for the AI-Powered Sustainability Action Planner. "
            "Provides authentication, daily resource tracking, documented Python "
            "carbon footprint calculations, FAISS + Hugging Face RAG, Groq LLM "
            "recommendations, and PDF reporting."
        ),
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Report-Filename"],
    )

    @app.get(f"{settings.api_v1_prefix}/health", tags=["Health"])
    async def health_check() -> dict:
        """Return service health and configuration status (no secrets)."""
        db_connected = await ping_database()
        return {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "database": "connected" if db_connected else "disconnected",
        }

    # Register Authentication API
    app.include_router(
        auth_router,
        prefix=settings.api_v1_prefix
    )

    # Register Carbon Footprint API
    app.include_router(
        carbon_router,
        prefix=settings.api_v1_prefix
    )

    # Register Usage Tracking & History API
    app.include_router(
        usage_router,
        prefix=settings.api_v1_prefix
    )

    # Register AI Recommendations API
    app.include_router(
        recommendations_router,
        prefix=settings.api_v1_prefix
    )

    # Register Sustainability Goals API
    app.include_router(
        goals_router,
        prefix=settings.api_v1_prefix
    )

    # Register Sustainability Analytics API
    app.include_router(
        analytics_router,
        prefix=settings.api_v1_prefix
    )

    # Register PDF Sustainability Reports API
    app.include_router(
        reports_router,
        prefix=settings.api_v1_prefix
    )

    # Register RAG Sustainability Chatbot API
    app.include_router(
        chat_router,
        prefix=settings.api_v1_prefix
    )

    # Register Unified SaaS Platform APIs (score, predictions, anomalies, datasets, notifications, etc.)
    app.include_router(
        platform_router,
        prefix=settings.api_v1_prefix
    )

    # Register Dual-Mode Organization & Household Intelligence APIs
    app.include_router(
        dual_mode_router,
        prefix=settings.api_v1_prefix
    )

    # Register Prometheus metrics endpoint (/metrics)
    try:
        from prometheus_fastapi_instrumentator import Instrumentator

        Instrumentator(
            should_group_status_codes=True,
            should_ignore_untemplated=True,
            excluded_handlers=["/metrics"],
        ).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
    except Exception:
        pass

    return app


app = create_app()
