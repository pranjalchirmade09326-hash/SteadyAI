from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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
from app.services.nutrition import MAX_UPLOAD_IMAGE_BYTES

_NUTRITION_UPLOAD_PATH_RE = re.compile(r"^/api/nutrition/[^/]+/images$")
# Allow small framing overhead for multipart boundaries/headers while bounding bodies pre-parser.
MAX_NUTRITION_MULTIPART_BYTES = MAX_UPLOAD_IMAGE_BYTES + 64 * 1024
_UPLOAD_TOO_LARGE_ERROR = "Image exceeds maximum allowed size of 10 MB"


class _UploadTooLargeError(Exception):
    """Internal sentinel raised when a streamed nutrition image upload exceeds the byte cap."""


class NutritionUploadSizeLimitMiddleware:
    """Reject oversized nutrition image uploads before Starlette parses/spools multipart parts."""

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_NUTRITION_MULTIPART_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "POST"
            or not _NUTRITION_UPLOAD_PATH_RE.match(scope.get("path", ""))
        ):
            await self.app(scope, receive, send)
            return

        for key, raw_val in scope.get("headers") or ():
            if key.lower() == b"content-length":
                try:
                    content_length = int(raw_val.decode("ascii").strip())
                except (UnicodeDecodeError, ValueError):
                    break
                if content_length > self.max_bytes:
                    response = JSONResponse(status_code=400, content={"error": _UPLOAD_TOO_LARGE_ERROR})
                    await response(scope, receive, send)
                    return
                break

        bytes_seen = 0
        too_large = False
        response_started = False

        async def limited_receive() -> Message:
            nonlocal bytes_seen, too_large
            message = await receive()
            if message["type"] == "http.request":
                bytes_seen += len(message.get("body", b""))
                if bytes_seen > self.max_bytes:
                    too_large = True
                    raise _UploadTooLargeError
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            if too_large and not response_started:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not too_large:
                raise

        if too_large and not response_started:
            response = JSONResponse(status_code=400, content={"error": _UPLOAD_TOO_LARGE_ERROR})
            await response(scope, receive, send)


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

    application.add_middleware(NutritionUploadSizeLimitMiddleware)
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
