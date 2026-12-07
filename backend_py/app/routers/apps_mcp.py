from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["mcp"])


def _jsonrpc_error(req_id: str | int | None, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": code,
                "message": message,
            },
        },
    )


def _jsonrpc_result(req_id: str | int | None, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "result": result,
        },
    )


def _extract_id(payload: object) -> str | int | None:
    if not isinstance(payload, dict):
        return None
    raw_id = payload.get("id")
    if isinstance(raw_id, bool):
        return None
    if isinstance(raw_id, (str, int)):
        return raw_id
    return None


async def mcp_post_handler(request: Request) -> JSONResponse:
    """Handle JSON-RPC 2.0 POST requests regardless of Content-Type (Phase 1 stub)."""
    raw = await request.body()
    if not raw.strip():
        return _jsonrpc_error(None, -32600, "Invalid Request")

    try:
        payload: object = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _jsonrpc_error(None, -32600, "Invalid Request")

    if not isinstance(payload, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request")

    req_id = _extract_id(payload)
    method = payload.get("method")
    if payload.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _jsonrpc_error(req_id, -32600, "Invalid Request")

    if method == "ping":
        return _jsonrpc_result(req_id, {"ok": True})

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


router.add_api_route("/mcp", mcp_post_handler, methods=["POST"])
router.add_api_route("/apps/mcp", mcp_post_handler, methods=["POST"])
