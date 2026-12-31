"""
FastAPI Admin Panel & REST API application factory.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from admin.routes import router as admin_router
from api_routes import router as api_router
from config.settings import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=f"{get_settings().bot_name} Admin & API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        if request.url.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        return response

    @app.get("/", include_in_schema=False)
    async def root_redirect():
        return RedirectResponse(url="/admin", status_code=302)

    @app.get("/health", include_in_schema=False)
    async def health_check():
        from database.sqlite_db import check_health
        from services.runtime import runtime

        db_status = check_health()
        return {
            "status": "ok" if db_status.get("connected") else "degraded",
            "bot_connected": runtime.bot_connected,
            "db_connected": db_status.get("connected", False),
            "uptime_sec": round(runtime.uptime_seconds(), 1),
        }

    app.include_router(admin_router)
    app.include_router(api_router)

    try:
        from database.sqlite_db import init_database
        from services.command_manager import seed_default_commands
        from services.templates import seed_default_templates
        from services.bot_operations import seed_payment_providers_from_env

        init_database()
        seed_default_commands()
        seed_default_templates()
        seed_payment_providers_from_env()
    except Exception:
        pass

    return app
