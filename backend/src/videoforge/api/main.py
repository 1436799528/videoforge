"""FastAPI application factory.

Run with::

    uvicorn videoforge.api.main:app --host 127.0.0.1 --port 8765

The app binds to localhost by default: the platform is local-first and the
UI is served separately by Vite in development, or from the same process in
production builds. All endpoints sit under ``/api``.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from videoforge.api.routes import agents, media, projects, scripts, skills, system, studio
from videoforge.core.config import get_config
from videoforge.core.exceptions import VideoForgeError
from videoforge.core.logging import configure_logging, get_logger
from videoforge.services.context import get_services

logger = get_logger("videoforge.api")


def create_app() -> FastAPI:
    config = get_config()
    configure_logging(level=config.log_level, fmt=config.log_format)

    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    # Local-first: only the Vite dev server and local installs may call us.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173", "http://localhost:5173",
            "http://127.0.0.1:4173", "http://localhost:4173",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(VideoForgeError)
    async def videoforge_error_handler(_: Request, exc: VideoForgeError) -> JSONResponse:
        logger.error("request failed", code=exc.code, message=exc.message)
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": "Invalid request",
                               "details": exc.errors()}},
        )

    # Warm the service container (schema check + catalogue sync) at startup.
    @app.on_event("startup")
    def _startup() -> None:
        get_services()
        logger.info("api started", version=config.app_version)

    for module in (system, projects, scripts, agents, skills, media, studio):
        app.include_router(module.router, prefix="/api")

    return app


app = create_app()
