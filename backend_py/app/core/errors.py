from __future__ import annotations

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

MCP_EXEMPT_PATHS = frozenset({"/mcp", "/apps/mcp", "/api/mcp", "/api/apps/mcp"})


class AppError(Exception):
    """Application error producing Node-compatible JSON error responses."""

    def __init__(self, status: int, error: str, message: str | None = None) -> None:
        self.status = status
        self.error = error
        self.message = message
        super().__init__(message or error)

    def to_payload(self) -> dict[str, str]:
        if self.message is not None:
            return {"error": self.error, "message": self.message}
        return {"error": self.error}


def _mcp_invalid_request_response() -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request"},
        },
    )


def _format_validation_error(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Validation error"
    first = errors[0]
    loc = [str(part) for part in first.get("loc", ()) if part != "body"]
    msg = str(first.get("msg", "Invalid request"))
    if loc:
        return f"{'.'.join(loc)}: {msg}"
    return msg


def _normalize_http_exception_payload(exc: StarletteHTTPException) -> dict[str, Any]:
    detail = exc.detail
    if isinstance(detail, dict):
        return dict(detail)
    if isinstance(detail, str) and detail.strip():
        return {"error": detail}
    try:
        phrase = HTTPStatus(exc.status_code).phrase
    except ValueError:
        phrase = "Request failed"
    return {"error": phrase}


async def parse_json_body_strict(
    request: Request,
    *,
    invalid_json_error: str | None = None,
) -> Any:
    """Parse JSON when Content-Type is JSON or empty; keep text/plain payloads as raw text."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "text/plain":
        raw_bytes = await request.body()
        return raw_bytes.decode("utf-8", errors="replace")
    try:
        return await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        if invalid_json_error is not None:
            raise AppError(400, invalid_json_error) from exc
        return None


def register_exception_handlers(app: FastAPI) -> None:
    """Register global JSON error handlers preserving Node HTTP status codes and bodies."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        if request.url.path in MCP_EXEMPT_PATHS:
            return _mcp_invalid_request_response()
        return JSONResponse(status_code=400, content={"error": _format_validation_error(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_normalize_http_exception_payload(exc),
            headers=exc.headers,
        )
