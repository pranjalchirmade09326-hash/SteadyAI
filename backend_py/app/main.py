from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine
from app.core.errors import register_exception_handlers
from app.core.rate_limit import configure_rate_limiter
from app.mcp.oauth_store import build_oauth_store
from app.routers.admin import router as admin_router
from app.routers.agents import router as agents_router
from app.routers.apps_mcp import router as apps_mcp_router
from app.routers.assistant import router as assistant_router
from app.routers.auth import router as auth_router
from app.routers.challenges import router as challenges_router
from app.routers.check_ins import router as check_ins_router
from app.routers.coach import router as coach_router
from app.routers.community import router as community_router
from app.routers.educator import router as educator_router
from app.routers.health import router as health_router
from app.routers.mcp import router as mcp_router
from app.routers.member import router as member_router
from app.routers.notifications import router as notifications_router
from app.routers.nutrition import router as nutrition_router
from app.routers.onboarding import router as onboarding_router
from app.routers.platform import router as platform_router
from app.routers.reports import router as reports_router
from app.routers.store import router as store_router
from app.routers.user import router as user_router
from app.routers.user_api_keys import router as user_api_keys_router
from app.routers.workouts import router as workouts_router
from app.schemas.common import RootStatusResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    active_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.http_client = httpx.AsyncClient(timeout=None)
        try:
            yield
        finally:
            await application.state.oauth_store.close()
            await application.state.http_client.aclose()
            await dispose_engine()

    application = FastAPI(
        title="SteadyAI Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = active_settings
    application.state.oauth_store = build_oauth_store(active_settings)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    configure_rate_limiter(application, active_settings)

    @application.get("/", response_model=RootStatusResponse, response_model_by_alias=True)
    async def root_status() -> RootStatusResponse:
        return RootStatusResponse(status="ok", message="SteadyAI Backend is running")

    @application.get("/.well-known/openai-apps-challenge")
    async def openai_apps_challenge() -> PlainTextResponse:
        token = active_settings.openai_apps_challenge_token.strip()
        if not token:
            raise HTTPException(status_code=404, detail={"error": "Challenge token not configured"})
        return PlainTextResponse(content=token, status_code=200, media_type="text/plain; charset=utf-8")

    @application.get("/media/exercises/{asset}")
    async def get_exercise_media(asset: str) -> FileResponse:
        asset_name = os.path.basename(asset)
        if not asset_name or asset_name in {".", ".."}:
            raise HTTPException(status_code=404, detail={"error": "Exercise media not found"})

        media_path = Path.cwd() / "exercise-media" / asset_name
        if not media_path.is_file():
            raise HTTPException(status_code=404, detail={"error": "Exercise media not found"})

        if asset_name.endswith(".gif"):
            media_type = "image/gif"
        elif asset_name.endswith(".mp4"):
            media_type = "video/mp4"
        else:
            media_type = "application/octet-stream"

        return FileResponse(path=media_path, media_type=media_type)

    application.include_router(apps_mcp_router)
    application.include_router(apps_mcp_router, prefix="/api")
    application.include_router(health_router, prefix="/api")
    application.include_router(auth_router, prefix="/api")
    application.include_router(platform_router, prefix="/api")
    application.include_router(onboarding_router, prefix="/api")
    application.include_router(user_api_keys_router, prefix="/api")
    application.include_router(admin_router, prefix="/api")
    application.include_router(challenges_router, prefix="/api")
    application.include_router(check_ins_router, prefix="/api")
    application.include_router(community_router, prefix="/api")
    application.include_router(nutrition_router, prefix="/api")
    application.include_router(workouts_router, prefix="/api")
    application.include_router(member_router, prefix="/api")
    application.include_router(notifications_router, prefix="/api")
    application.include_router(reports_router, prefix="/api")
    application.include_router(coach_router, prefix="/api")
    application.include_router(store_router, prefix="/api")
    application.include_router(user_router, prefix="/api")
    application.include_router(agents_router, prefix="/api")
    application.include_router(assistant_router, prefix="/api")
    application.include_router(educator_router, prefix="/api")
    application.include_router(mcp_router, prefix="/api")

    return application


app = create_app()
