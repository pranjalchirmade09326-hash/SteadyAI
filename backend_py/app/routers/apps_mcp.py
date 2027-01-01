from __future__ import annotations

import hmac
import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import ip_rate_limit_key, limiter
from app.mcp.oauth import (
    CSRF_TTL_SECONDS,
    MCP_SESSION_COOKIE,
    MCP_SESSION_TTL_SECONDS,
    OAUTH_CSRF_COOKIE,
    SUPABASE_FLOW_COOKIE,
    SUPABASE_FLOW_TTL_SECONDS,
    SupabaseAuthError,
    append_query_params,
    build_authorize_return_to,
    clear_oauth_cookie,
    create_authorization_code,
    create_mcp_oauth_session,
    create_pending_supabase_flow,
    exchange_supabase_pkce_code,
    get_active_user,
    get_oauth_authorize_url,
    get_oauth_issuer,
    get_oauth_protected_resource_url,
    get_oauth_token_url,
    get_public_mcp_url,
    get_supabase_auth_base_url,
    has_supabase_oauth_support,
    is_valid_return_to,
    now_ms,
    refresh_supabase_access_token,
    render_oauth_login_page,
    resolve_user_from_supabase_access_token,
    set_oauth_cookie,
    sha256_base64url,
    sign_in_supabase_with_password,
    validate_authorize_query,
    validate_csrf_token,
    verify_pkce_s256,
)
from app.mcp.oauth_store import OAuthStateStore, build_oauth_store
from app.mcp.tools import (
    SERVER_INFO,
    TOOLS,
    WIDGET_DESCRIPTION_BY_URI,
    WIDGET_HTML_BY_URI,
    WIDGET_RESOURCES,
    McpAuthContext,
    McpToolError,
    handle_tool_call,
)

router = APIRouter(tags=["mcp"])

_MANIFEST_DESCRIPTION = (
    "SteadyAI coaching tools. For habit reset, meal, and community guidance use steadyai.ask_agent. "
    "For creating or modifying workout plans and showing the workout card with demo links, "
    "use steadyai.workout_coach."
)
_UNCONFIGURED_MSG = "Supabase OAuth is not configured for MCP."


def _get_settings(request: Request) -> Settings:
    settings_obj = getattr(request.app.state, "settings", None)
    return settings_obj if isinstance(settings_obj, Settings) else get_settings()


def _get_http_client(request: Request) -> httpx.AsyncClient | None:
    client = getattr(request.app.state, "http_client", None)
    return client if isinstance(client, httpx.AsyncClient) else None


def _get_oauth_store(request: Request, settings: Settings) -> OAuthStateStore:
    store = getattr(request.app.state, "oauth_store", None)
    if store is None:
        store = build_oauth_store(settings)
        request.app.state.oauth_store = store
    return store


def _get_bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth or not auth.startswith("Bearer "):
        return None
    token = auth[len("Bearer ") :].strip()
    return token or None


def _oauth_challenge_response(settings: Settings) -> JSONResponse:
    resource_meta = get_oauth_protected_resource_url(settings)
    return JSONResponse(
        status_code=401,
        content={"error": "Authentication required"},
        headers={
            "WWW-Authenticate": f'Bearer realm="steadyai-mcp", resource_metadata="{resource_meta}"',
        },
    )


def _jsonrpc_error(req_id: str | int | None, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        },
    )


def _jsonrpc_result(req_id: str | int | None, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"jsonrpc": "2.0", "id": req_id, "result": result},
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


def _no_store_json(status_code: int, content: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


async def _parse_form_or_json(request: Request) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        return {str(k): str(v) for k, v in form.items()}
    raw = await request.body()
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def _resolve_mcp_auth_context(
    request: Request,
    *,
    db: AsyncSession,
    settings: Settings,
    token: str,
) -> McpAuthContext:
    service_key = settings.apps_mcp_api_key.strip()
    if service_key and hmac.compare_digest(token.encode("utf-8"), service_key.encode("utf-8")):
        hint = request.headers.get("x-steadyai-user-id", "").strip()
        if hint:
            active_hint = await get_active_user(db, hint)
            if active_hint is None:
                raise SupabaseAuthError("User account is deactivated or not found")
            return McpAuthContext(mode="service-key", user_id=str(active_hint.id), user_email=None)
        return McpAuthContext(mode="service-key", user_id=None, user_email=None)

    supa_uid, supa_email = await resolve_user_from_supabase_access_token(
        _get_http_client(request),
        settings,
        token,
    )
    active_user = await get_active_user(db, supa_uid)
    if active_user is None:
        raise SupabaseAuthError("User account is deactivated or not found")
    return McpAuthContext(mode="user-token", user_id=str(active_user.id), user_email=supa_email)


@router.get("/apps/manifest")
async def apps_manifest(request: Request) -> JSONResponse:
    settings = _get_settings(request)
    return JSONResponse(
        status_code=200,
        content={
            "name": "SteadyAI",
            "description": _MANIFEST_DESCRIPTION,
            "mcpServer": {"transport": "http", "url": get_public_mcp_url(settings)},
            "tools": TOOLS,
        },
    )


@router.get("/mcp")
async def mcp_info(request: Request) -> JSONResponse:
    settings = _get_settings(request)
    return JSONResponse(
        status_code=200,
        content={
            "name": "SteadyAI MCP",
            "transport": "http",
            "url": get_public_mcp_url(settings),
            "capabilities": {"tools": True, "resources": True},
        },
    )


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def oauth_protected_resource(request: Request) -> JSONResponse:
    settings = _get_settings(request)
    return JSONResponse(
        status_code=200,
        content={
            "resource": get_public_mcp_url(settings),
            "authorization_servers": [get_oauth_issuer(settings)],
            "bearer_methods_supported": ["header"],
            "scopes_supported": ["openid", "profile", "email"],
        },
    )


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
async def oauth_authorization_server(request: Request) -> JSONResponse:
    settings = _get_settings(request)
    return JSONResponse(
        status_code=200,
        content={
            "issuer": get_oauth_issuer(settings),
            "authorization_endpoint": get_oauth_authorize_url(settings),
            "token_endpoint": get_oauth_token_url(settings),
            "registration_endpoint": None,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": ["openid", "profile", "email"],
            "code_challenge_methods_supported": ["S256"],
        },
    )


@router.get("/.well-known/openid-configuration")
@router.get("/mcp/.well-known/openid-configuration")
async def openid_configuration(request: Request) -> JSONResponse:
    settings = _get_settings(request)
    issuer = get_oauth_issuer(settings)
    return JSONResponse(
        status_code=200,
        content={
            "issuer": issuer,
            "authorization_endpoint": get_oauth_authorize_url(settings),
            "token_endpoint": get_oauth_token_url(settings),
            "jwks_uri": f"{issuer}/.well-known/jwks.json",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "scopes_supported": ["openid", "profile", "email"],
            "code_challenge_methods_supported": ["S256"],
        },
    )


@router.get("/oauth/authorize")
async def oauth_authorize(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    settings = _get_settings(request)
    if not has_supabase_oauth_support(settings):
        return JSONResponse(status_code=503, content={"error": _UNCONFIGURED_MSG})

    store = _get_oauth_store(request, settings)
    query_dict = {k: v for k, v in request.query_params.items()}
    authorize_return_to = build_authorize_return_to(list(request.query_params.multi_items()), settings)
    csrf_token = secrets.token_urlsafe(32)

    try:
        client_id, redirect_uri, state, scope, code_challenge = validate_authorize_query(query_dict, settings)
    except ValueError as exc:
        resp = HTMLResponse(
            content=render_oauth_login_page(
                authorize_url=authorize_return_to,
                csrf_token=csrf_token,
                error=str(exc),
            ),
            status_code=400,
        )
        set_oauth_cookie(resp, OAUTH_CSRF_COOKIE, csrf_token, settings=settings, max_age_seconds=CSRF_TTL_SECONDS)
        return resp

    session_id = request.cookies.get(MCP_SESSION_COOKIE, "")
    session = await store.get_session(session_id) if session_id else None
    if session is None:
        resp = HTMLResponse(
            content=render_oauth_login_page(authorize_url=authorize_return_to, csrf_token=csrf_token),
            status_code=200,
        )
        set_oauth_cookie(resp, OAUTH_CSRF_COOKIE, csrf_token, settings=settings, max_age_seconds=CSRF_TTL_SECONDS)
        return resp

    active_user = await get_active_user(db, session.user_id)
    if active_user is None:
        await store.delete_session(session.id)
        resp = HTMLResponse(
            content=render_oauth_login_page(
                authorize_url=authorize_return_to,
                csrf_token=csrf_token,
                error="Account is deactivated or not found.",
            ),
            status_code=401,
        )
        clear_oauth_cookie(resp, MCP_SESSION_COOKIE, settings=settings)
        set_oauth_cookie(resp, OAUTH_CSRF_COOKIE, csrf_token, settings=settings, max_age_seconds=CSRF_TTL_SECONDS)
        return resp

    auth_code = await create_authorization_code(
        store,
        session_id=session.id,
        client_id=client_id,
        redirect_uri=redirect_uri,
        scope=scope,
        code_challenge=code_challenge,
    )
    redirect_target = append_query_params(redirect_uri, {"code": auth_code.code, "state": state})
    return RedirectResponse(url=redirect_target, status_code=302)


@router.get("/oauth/login")
@limiter.limit("20/minute", key_func=ip_rate_limit_key)
async def oauth_login(request: Request) -> Response:
    settings = _get_settings(request)
    if not has_supabase_oauth_support(settings):
        return JSONResponse(status_code=503, content={"error": _UNCONFIGURED_MSG})

    provider = request.query_params.get("provider", "")
    if provider not in {"google", "apple"}:
        return JSONResponse(status_code=400, content={"error": "provider must be google or apple"})
    return_to = request.query_params.get("return_to", "")
    if not return_to:
        return JSONResponse(status_code=400, content={"error": "return_to is required"})
    if not is_valid_return_to(return_to, settings):
        return JSONResponse(
            status_code=400,
            content={"error": "return_to must point to the Steady AI authorize endpoint"},
        )

    store = _get_oauth_store(request, settings)
    flow = await create_pending_supabase_flow(store, provider=provider, return_to=return_to)
    callback_url = append_query_params(f"{get_oauth_issuer(settings)}/oauth/callback", {"flow": flow.id})
    supa_url = append_query_params(
        f"{get_supabase_auth_base_url(settings)}/authorize",
        {
            "provider": provider,
            "redirect_to": callback_url,
            "code_challenge": sha256_base64url(flow.code_verifier),
            "code_challenge_method": "s256",
        },
    )
    redirect = RedirectResponse(url=supa_url, status_code=302)
    set_oauth_cookie(
        redirect,
        SUPABASE_FLOW_COOKIE,
        flow.id,
        settings=settings,
        max_age_seconds=SUPABASE_FLOW_TTL_SECONDS,
    )
    return redirect


@router.post("/oauth/login/password")
@limiter.limit("10/minute", key_func=ip_rate_limit_key)
async def oauth_login_password(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    settings = _get_settings(request)
    if not has_supabase_oauth_support(settings):
        return JSONResponse(status_code=503, content={"error": _UNCONFIGURED_MSG})

    body = await _parse_form_or_json(request)
    csrf_submitted = body.get("csrf_token") if isinstance(body.get("csrf_token"), str) else None
    if not validate_csrf_token(request, csrf_submitted):
        return JSONResponse(status_code=403, content={"error": "Invalid CSRF token"})

    email = body["email"].strip() if isinstance(body.get("email"), str) else ""
    password = body["password"] if isinstance(body.get("password"), str) else ""
    return_to = body["return_to"] if isinstance(body.get("return_to"), str) else ""
    if not email or not password:
        return JSONResponse(status_code=400, content={"error": "email and password are required"})
    if not return_to:
        return JSONResponse(status_code=400, content={"error": "return_to is required"})
    if not is_valid_return_to(return_to, settings):
        return JSONResponse(
            status_code=400,
            content={"error": "return_to must point to the Steady AI authorize endpoint"},
        )

    http_client = _get_http_client(request)
    try:
        sess_resp = await sign_in_supabase_with_password(http_client, settings, email, password)
        fallback_uid, fallback_email = await resolve_user_from_supabase_access_token(
            http_client,
            settings,
            sess_resp["access_token"],
        )
    except SupabaseAuthError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})

    raw_user_obj = sess_resp.get("user")
    user_obj: dict[str, Any] = raw_user_obj if isinstance(raw_user_obj, dict) else {}
    resolved_uid = str(user_obj.get("id") or fallback_uid)
    resolved_email = user_obj.get("email") or fallback_email
    active_user = await get_active_user(db, resolved_uid)
    if active_user is None:
        return JSONResponse(status_code=401, content={"error": "Account is deactivated or not found"})

    store = _get_oauth_store(request, settings)
    raw_exp = sess_resp.get("expires_in")
    exp_s = int(raw_exp) if isinstance(raw_exp, (int, float)) and not isinstance(raw_exp, bool) else None
    refresh_raw = sess_resp.get("refresh_token")
    session = await create_mcp_oauth_session(
        store,
        access_token=sess_resp["access_token"],
        refresh_token=refresh_raw if isinstance(refresh_raw, str) else None,
        user_id=str(active_user.id),
        user_email=str(resolved_email) if isinstance(resolved_email, str) else None,
        expires_in_seconds=exp_s,
    )
    resp = JSONResponse(status_code=200, content={"redirect_to": return_to})
    set_oauth_cookie(
        resp,
        MCP_SESSION_COOKIE,
        session.id,
        settings=settings,
        max_age_seconds=MCP_SESSION_TTL_SECONDS,
    )
    clear_oauth_cookie(resp, OAUTH_CSRF_COOKIE, settings=settings)
    return resp


@router.get("/oauth/callback")
async def oauth_callback(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    settings = _get_settings(request)
    if not has_supabase_oauth_support(settings):
        return JSONResponse(status_code=503, content={"error": _UNCONFIGURED_MSG})

    cookie_flow = request.cookies.get(SUPABASE_FLOW_COOKIE, "")
    query_flow = request.query_params.get("flow", "")
    if not cookie_flow or not query_flow or not hmac.compare_digest(cookie_flow.encode(), query_flow.encode()):
        err_resp = JSONResponse(
            status_code=400,
            content={"error": "OAuth sign-in flow expired. Start again from ChatGPT."},
        )
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    store = _get_oauth_store(request, settings)
    flow = await store.consume_flow(query_flow)
    if flow is None or not is_valid_return_to(flow.return_to, settings):
        err_resp = JSONResponse(
            status_code=400,
            content={"error": "OAuth sign-in flow expired. Start again from ChatGPT."},
        )
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    error_param = request.query_params.get("error")
    if error_param:
        desc = request.query_params.get("error_description") or error_param
        err_resp = JSONResponse(status_code=400, content={"error": desc})
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    code_param = request.query_params.get("code", "")
    if not code_param:
        err_resp = JSONResponse(status_code=400, content={"error": "Missing OAuth code from Supabase callback."})
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    http_client = _get_http_client(request)
    try:
        sess_resp = await exchange_supabase_pkce_code(http_client, settings, code_param, flow.code_verifier)
        fallback_uid, fallback_email = await resolve_user_from_supabase_access_token(
            http_client,
            settings,
            sess_resp["access_token"],
        )
    except SupabaseAuthError as exc:
        err_resp = JSONResponse(status_code=400, content={"error": str(exc)})
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    raw_user_obj = sess_resp.get("user")
    user_obj: dict[str, Any] = raw_user_obj if isinstance(raw_user_obj, dict) else {}
    resolved_uid = str(user_obj.get("id") or fallback_uid)
    resolved_email = user_obj.get("email") or fallback_email
    active_user = await get_active_user(db, resolved_uid)
    if active_user is None:
        err_resp = JSONResponse(status_code=401, content={"error": "Account is deactivated or not found"})
        clear_oauth_cookie(err_resp, SUPABASE_FLOW_COOKIE, settings=settings)
        return err_resp

    raw_exp = sess_resp.get("expires_in")
    exp_s = int(raw_exp) if isinstance(raw_exp, (int, float)) and not isinstance(raw_exp, bool) else None
    refresh_raw = sess_resp.get("refresh_token")
    session = await create_mcp_oauth_session(
        store,
        access_token=sess_resp["access_token"],
        refresh_token=refresh_raw if isinstance(refresh_raw, str) else None,
        user_id=str(active_user.id),
        user_email=str(resolved_email) if isinstance(resolved_email, str) else None,
        expires_in_seconds=exp_s,
    )
    redirect = RedirectResponse(url=flow.return_to, status_code=302)
    clear_oauth_cookie(redirect, SUPABASE_FLOW_COOKIE, settings=settings)
    set_oauth_cookie(
        redirect,
        MCP_SESSION_COOKIE,
        session.id,
        settings=settings,
        max_age_seconds=MCP_SESSION_TTL_SECONDS,
    )
    return redirect


@router.post("/oauth/token")
@limiter.limit("20/minute", key_func=ip_rate_limit_key)
async def oauth_token(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    settings = _get_settings(request)
    if not has_supabase_oauth_support(settings):
        return JSONResponse(status_code=503, content={"error": _UNCONFIGURED_MSG})

    body = await _parse_form_or_json(request)
    grant_type = body.get("grant_type")
    store = _get_oauth_store(request, settings)

    if grant_type == "authorization_code":
        code = body["code"] if isinstance(body.get("code"), str) else ""
        redirect_uri = body["redirect_uri"] if isinstance(body.get("redirect_uri"), str) else ""
        code_verifier = body["code_verifier"] if isinstance(body.get("code_verifier"), str) else ""
        client_id = body["client_id"] if isinstance(body.get("client_id"), str) else ""

        record = await store.consume_code(code)
        if record is None:
            return _no_store_json(400, {"error": "Invalid authorization code"})
        if record.expires_at <= now_ms():
            return _no_store_json(400, {"error": "Authorization code expired"})
        if redirect_uri != record.redirect_uri:
            return _no_store_json(400, {"error": "redirect_uri does not match"})
        if not client_id or client_id != record.client_id:
            return _no_store_json(400, {"error": "client_id does not match"})
        if not code_verifier:
            return _no_store_json(400, {"error": "code_verifier is required"})
        if not verify_pkce_s256(code_verifier, record.code_challenge):
            return _no_store_json(400, {"error": "Invalid code_verifier"})

        session = await store.get_session(record.session_id)
        if session is None:
            return _no_store_json(400, {"error": "User session expired. Sign in again."})
        active_user = await get_active_user(db, session.user_id)
        if active_user is None:
            await store.delete_session(session.id)
            return _no_store_json(401, {"error": "Account is deactivated or not found"})

        return _no_store_json(
            200,
            {
                "access_token": session.access_token,
                "token_type": "Bearer",
                "expires_in": max(0, (session.expires_at - now_ms()) // 1000),
                "refresh_token": session.refresh_token,
                "scope": record.scope,
            },
        )

    if grant_type == "refresh_token":
        refresh_token = body["refresh_token"] if isinstance(body.get("refresh_token"), str) else ""
        if not refresh_token:
            return _no_store_json(400, {"error": "refresh_token is required"})
        http_client = _get_http_client(request)
        try:
            refreshed = await refresh_supabase_access_token(http_client, settings, refresh_token)
            supa_uid, _ = await resolve_user_from_supabase_access_token(
                http_client,
                settings,
                refreshed["access_token"],
            )
        except SupabaseAuthError as exc:
            return _no_store_json(400, {"error": str(exc)})
        active_user = await get_active_user(db, supa_uid)
        if active_user is None:
            return _no_store_json(401, {"error": "Account is deactivated or not found"})

        raw_exp = refreshed.get("expires_in")
        exp_s = int(raw_exp) if isinstance(raw_exp, (int, float)) and not isinstance(raw_exp, bool) else 3600
        new_refresh = refreshed.get("refresh_token")
        return _no_store_json(
            200,
            {
                "access_token": refreshed["access_token"],
                "token_type": "Bearer",
                "expires_in": exp_s,
                "refresh_token": new_refresh if isinstance(new_refresh, str) else refresh_token,
            },
        )

    return _no_store_json(400, {"error": "Unsupported grant_type"})


@asynccontextmanager
async def _open_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Lazily open a DB session (respecting dependency_overrides[get_db] in unit tests)."""
    override = request.app.dependency_overrides.get(get_db)
    if override is not None:
        agen = override()
        session = await agen.__anext__()
        try:
            yield session
        finally:
            try:
                await agen.__anext__()
            except StopAsyncIteration:
                pass
        return
    from app.core.db import get_session_factory

    async with get_session_factory()() as session:
        yield session


async def mcp_post_handler(request: Request) -> JSONResponse:
    """Handle JSON-RPC 2.0 POST requests (application/json and application/octet-stream)."""
    settings = _get_settings(request)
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

    try:
        if method == "initialize":
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": SERVER_INFO,
                    "capabilities": {"tools": {}, "resources": {}},
                },
            )

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOLS})

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": WIDGET_RESOURCES})

        if method == "resources/read":
            params = payload.get("params")
            raw_uri = params.get("uri") if isinstance(params, dict) else None
            uri = raw_uri if isinstance(raw_uri, str) else ""
            template = WIDGET_HTML_BY_URI.get(uri)
            if template is None:
                return _jsonrpc_error(req_id, -32000, f"Resource not found: {uri or '(empty uri)'}")
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "text/html;profile=mcp-app",
                            "text": template,
                            "_meta": {
                                "ui": {"prefersBorder": True},
                                "openai/widgetDescription": WIDGET_DESCRIPTION_BY_URI[uri],
                                "openai/widgetPrefersBorder": True,
                            },
                        }
                    ]
                },
            )

        token = _get_bearer_token(request)
        if not token:
            if has_supabase_oauth_support(settings):
                return _oauth_challenge_response(settings)
            return JSONResponse(status_code=401, content={"error": "Missing bearer token"})

        async with _open_db_session(request) as db:
            try:
                auth_context = await _resolve_mcp_auth_context(request, db=db, settings=settings, token=token)
            except SupabaseAuthError:
                if has_supabase_oauth_support(settings):
                    return _oauth_challenge_response(settings)
                return JSONResponse(status_code=401, content={"error": "Unauthorized"})

            if method == "tools/call":
                call = await handle_tool_call(
                    payload.get("params"),
                    auth_context=auth_context,
                    db=db,
                    settings=settings,
                    http_client=_get_http_client(request),
                )
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": call["text"]}],
                        "structuredContent": call["data"],
                        "_meta": call.get("meta") or {},
                    },
                )

            if method == "ping":
                return _jsonrpc_result(req_id, {"ok": True})

            return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")
    except (McpToolError, AppError) as exc:
        msg = exc.error if isinstance(exc, AppError) else str(exc)
        return _jsonrpc_error(req_id, -32000, msg)
    except Exception:  # noqa: BLE001 — avoid leaking stack traces or DB internals over JSON-RPC
        return _jsonrpc_error(req_id, -32000, "Internal error")


router.add_api_route("/mcp", mcp_post_handler, methods=["POST"])
router.add_api_route("/apps/mcp", mcp_post_handler, methods=["POST"])
