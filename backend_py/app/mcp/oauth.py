from __future__ import annotations

import base64
import hashlib
import hmac
import html
import secrets
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit, urlunsplit

import httpx
from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.mcp.oauth_store import (
    McpAuthorizationCode,
    McpOAuthSession,
    OAuthStateStore,
    PendingSupabaseFlow,
)
from app.models.user import User

MCP_SESSION_COOKIE = "steadyai_mcp_session"
SUPABASE_FLOW_COOKIE = "steadyai_supabase_flow"
OAUTH_CSRF_COOKIE = "steadyai_oauth_csrf"

AUTH_CODE_TTL_SECONDS = 5 * 60
MCP_SESSION_TTL_SECONDS = 60 * 60
SUPABASE_FLOW_TTL_SECONDS = 10 * 60
CSRF_TTL_SECONDS = 10 * 60


def now_ms() -> int:
    return int(time.time() * 1000)


def random_token(prefix: str) -> str:
    raw = base64.urlsafe_b64encode(secrets.token_bytes(24)).rstrip(b"=").decode("ascii")
    return f"{prefix}_{raw}"


def sha256_base64url(value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_pkce_s256(code_verifier: str, code_challenge: str) -> bool:
    if not code_verifier or not code_challenge:
        return False
    computed = sha256_base64url(code_verifier)
    return hmac.compare_digest(computed.encode("ascii"), code_challenge.encode("ascii"))


def get_public_base_url(settings: Settings) -> str:
    return settings.public_base_url.strip().rstrip("/")


def get_public_mcp_url(settings: Settings) -> str:
    base_url = get_public_base_url(settings)
    return f"{base_url}/mcp" if base_url else "/mcp"


def get_oauth_issuer(settings: Settings) -> str:
    return get_public_base_url(settings) or f"http://127.0.0.1:{settings.port}"


def get_oauth_authorize_url(settings: Settings) -> str:
    return f"{get_oauth_issuer(settings)}/oauth/authorize"


def get_oauth_token_url(settings: Settings) -> str:
    return f"{get_oauth_issuer(settings)}/oauth/token"


def get_oauth_protected_resource_url(settings: Settings) -> str:
    return f"{get_oauth_issuer(settings)}/.well-known/oauth-protected-resource"


def get_supabase_auth_base_url(settings: Settings) -> str:
    return f"{settings.supabase_url.strip().rstrip('/')}/auth/v1"


def has_supabase_oauth_support(settings: Settings) -> bool:
    return bool(
        settings.supabase_url.strip()
        and settings.supabase_publishable_key.strip()
        and get_public_base_url(settings)
    )


def _is_safe_redirect_scheme(uri: str) -> bool:
    try:
        parsed = urlsplit(uri)
    except ValueError:
        return False
    if parsed.username or parsed.password or parsed.fragment:
        return False
    if parsed.scheme == "https" and bool(parsed.hostname):
        return True
    return parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}


def is_allowed_redirect_uri(uri: str, settings: Settings) -> bool:
    """Match redirect_uri exactly against OAUTH_ALLOWED_REDIRECT_URIS (no open redirects or wildcards)."""
    if not uri or not _is_safe_redirect_scheme(uri):
        return False
    allowed = set(settings.oauth_allowed_redirect_uris)
    return uri in allowed


def is_valid_return_to(return_to: str, settings: Settings) -> bool:
    """Ensure return_to targets the exact authorize endpoint and carries an allowlisted redirect_uri."""
    if not return_to:
        return False
    try:
        target = urlsplit(return_to)
        expected = urlsplit(get_oauth_authorize_url(settings))
    except ValueError:
        return False
    if target.username or target.password or target.fragment:
        return False
    if (target.scheme, target.netloc, target.path) != (expected.scheme, expected.netloc, expected.path):
        return False
    qs = parse_qs(target.query, keep_blank_values=False)
    redirects = qs.get("redirect_uri")
    if not redirects or len(redirects) != 1:
        return False
    return is_allowed_redirect_uri(redirects[0], settings)


def build_authorize_return_to(query_items: list[tuple[str, str]], settings: Settings) -> str:
    expected = urlsplit(get_oauth_authorize_url(settings))
    filtered = [(k, v) for k, v in query_items if v]
    return urlunsplit((expected.scheme, expected.netloc, expected.path, urlencode(filtered), ""))


def validate_authorize_query(
    query: dict[str, str],
    settings: Settings,
) -> tuple[str, str, str, str, str]:
    """Return (client_id, redirect_uri, state, scope, code_challenge) or raise ValueError."""
    if query.get("response_type") != "code":
        raise ValueError("response_type=code is required")
    client_id = (query.get("client_id") or "").strip()
    if not client_id:
        raise ValueError("client_id is required")
    redirect_uri = (query.get("redirect_uri") or "").strip()
    if not redirect_uri or not _is_safe_redirect_scheme(redirect_uri):
        raise ValueError("redirect_uri must be an absolute https URL or localhost URL")
    if not is_allowed_redirect_uri(redirect_uri, settings):
        raise ValueError("redirect_uri is not allowed")
    state = (query.get("state") or "").strip()
    if not state:
        raise ValueError("state is required")
    code_challenge = (query.get("code_challenge") or "").strip()
    if not code_challenge:
        raise ValueError("code_challenge is required")
    method = query.get("code_challenge_method") or "S256"
    if method != "S256":
        raise ValueError("code_challenge_method must be S256")
    scope = (query.get("scope") or "").strip() or "openid profile email"
    return client_id, redirect_uri, state, scope, code_challenge


def append_query_params(uri: str, extra: dict[str, str]) -> str:
    parsed = urlsplit(uri)
    existing = parse_qs(parsed.query, keep_blank_values=True)
    pairs: list[tuple[str, str]] = []
    for k, vals in existing.items():
        if k in extra:
            continue
        for v in vals:
            pairs.append((k, v))
    for k, v in extra.items():
        pairs.append((k, v))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(pairs), parsed.fragment))


def set_oauth_cookie(
    response: Response,
    name: str,
    value: str,
    *,
    settings: Settings,
    max_age_seconds: int,
    http_only: bool = True,
) -> None:
    response.set_cookie(
        key=name,
        value=value,
        max_age=max(0, max_age_seconds),
        path="/",
        samesite="lax",
        httponly=http_only,
        secure=settings.app_env == "production" or get_oauth_issuer(settings).startswith("https://"),
    )


def clear_oauth_cookie(response: Response, name: str, *, settings: Settings) -> None:
    response.delete_cookie(
        key=name,
        path="/",
        samesite="lax",
        httponly=True,
        secure=settings.app_env == "production" or get_oauth_issuer(settings).startswith("https://"),
    )


def validate_csrf_token(request: Request, submitted_token: str | None) -> bool:
    cookie_token = request.cookies.get(OAUTH_CSRF_COOKIE, "")
    header_token = request.headers.get("x-csrf-token", "")
    candidate = header_token.strip() or (submitted_token or "").strip()
    if not cookie_token or not candidate:
        return False
    return hmac.compare_digest(cookie_token.encode("utf-8"), candidate.encode("utf-8"))


def render_oauth_login_page(
    *,
    authorize_url: str,
    csrf_token: str,
    error: str | None = None,
) -> str:
    """Render XSS-safe, CSRF-protected OAuth login page with all reflected values HTML-escaped."""
    enc_return_to = quote(authorize_url, safe="")
    google_href = html.escape(f"/oauth/login?provider=google&return_to={enc_return_to}", quote=True)
    apple_href = html.escape(f"/oauth/login?provider=apple&return_to={enc_return_to}", quote=True)
    esc_authorize_url = html.escape(authorize_url, quote=True)
    esc_csrf = html.escape(csrf_token, quote=True)
    esc_error = html.escape(error, quote=True) if error else ""
    hidden_attr = "" if error else " hidden"

    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "  <head>\n"
        '    <meta charset="utf-8" />\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1" />\n'
        "    <title>Connect Steady AI</title>\n"
        "    <style>\n"
        "      body { font-family: system-ui, sans-serif; background: #f4efe8; color: #1d140d; margin: 0;"
        " min-height: 100vh; display: grid; place-items: center; padding: 24px; }\n"
        "      .card { max-width: 560px; width: 100%; background: rgba(255,250,245,.96);"
        " border: 1px solid #ead9ca; border-radius: 28px; padding: 32px;"
        " box-shadow: 0 24px 80px rgba(80,48,24,.08); }\n"
        "      .eyebrow { font-size: 12px; font-weight: 700; letter-spacing: .24em;"
        " text-transform: uppercase; color: #7a4b28; }\n"
        "      h1 { margin: 12px 0 8px; font-size: 32px; }\n"
        "      p { line-height: 1.7; color: #5f5145; }\n"
        "      .actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }\n"
        "      .password-form { margin-top: 24px; display: grid; gap: 12px; }\n"
        "      .password-form label { display: grid; gap: 6px; font-weight: 600; color: #1d140d; }\n"
        "      .password-form input { border: 1px solid #d7c2b1; border-radius: 14px; padding: 12px 14px;"
        " font: inherit; background: white; }\n"
        "      .password-form button { border: 0; border-radius: 999px; padding: 14px 20px;"
        " font-weight: 600; background: #7a4b28; color: white; cursor: pointer; }\n"
        "      .password-help { margin-top: 8px; font-size: 13px; color: #7a6b5d; }\n"
        "      a { text-decoration: none; border-radius: 999px; padding: 14px 20px; font-weight: 600; }\n"
        "      .primary { background: #1d140d; color: white; }\n"
        "      .secondary { border: 1px solid #1d140d; color: #1d140d; background: white; }\n"
        "      .error { margin-top: 16px; color: #b42318; }\n"
        "    </style>\n"
        "  </head>\n"
        "  <body>\n"
        '    <main class="card">\n'
        '      <div class="eyebrow">Steady AI for ChatGPT</div>\n'
        "      <h1>Sign in to connect your coaching account</h1>\n"
        "      <p>Choose a provider to connect Steady AI with ChatGPT. This lets ChatGPT access your"
        " workouts, nutrition logs, reports, and community context as you.</p>\n"
        f'      <p id="error" class="error"{hidden_attr}>{esc_error}</p>\n'
        '      <div class="actions">\n'
        f'        <a class="primary" href="{google_href}">Continue with Google</a>\n'
        f'        <a class="secondary" href="{apple_href}">Continue with Apple</a>\n'
        "      </div>\n"
        f'      <form id="password-form" class="password-form" data-return-to="{esc_authorize_url}"'
        f' data-csrf-token="{esc_csrf}">\n'
        f'        <input type="hidden" id="csrf_token" name="csrf_token" value="{esc_csrf}" />\n'
        "        <label>\n"
        "          Email\n"
        '          <input id="email" type="email" autocomplete="email" required />\n'
        "        </label>\n"
        "        <label>\n"
        "          Password\n"
        '          <input id="password" type="password" autocomplete="current-password" required />\n'
        "        </label>\n"
        '        <button type="submit">Continue with Email</button>\n'
        "      </form>\n"
        '      <p class="password-help">Use a pre-provisioned Steady AI email/password account'
        " to connect without social sign-in.</p>\n"
        "    </main>\n"
        "    <script>\n"
        '      const form = document.getElementById("password-form");\n'
        '      const errorEl = document.getElementById("error");\n'
        '      form.addEventListener("submit", async (event) => {\n'
        "        event.preventDefault();\n"
        '        const email = document.getElementById("email").value;\n'
        '        const password = document.getElementById("password").value;\n'
        '        const csrfToken = form.dataset.csrfToken || "";\n'
        '        const returnTo = form.dataset.returnTo || "";\n'
        '        const response = await fetch("/oauth/login/password", {\n'
        '          method: "POST",\n'
        '          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },\n'
        "          body: JSON.stringify({ email, password, return_to: returnTo, csrf_token: csrfToken })\n"
        "        });\n"
        "        const result = await response.json().catch(() => ({}));\n"
        "        if (!response.ok) {\n"
        "          errorEl.hidden = false;\n"
        '          errorEl.textContent = result.error || "Email sign-in failed";\n'
        "          return;\n"
        "        }\n"
        "        if (!result.redirect_to) {\n"
        "          errorEl.hidden = false;\n"
        '          errorEl.textContent = "Missing redirect after email sign-in";\n'
        "          return;\n"
        "        }\n"
        "        window.location.href = result.redirect_to;\n"
        "      });\n"
        "    </script>\n"
        "  </body>\n"
        "</html>"
    )


async def get_active_user(session: AsyncSession, user_id_str: str | None) -> User | None:
    """Return active (non-deleted, non-deactivated) User matching canonical UUID, else None."""
    if not user_id_str or not user_id_str.strip():
        return None
    try:
        uid = uuid.UUID(user_id_str.strip())
    except ValueError:
        return None
    user = await session.scalar(
        select(User).where(User.id == uid, User.deactivated_at.is_(None)).limit(1)
    )
    return user


async def create_mcp_oauth_session(
    store: OAuthStateStore,
    *,
    access_token: str,
    refresh_token: str | None,
    user_id: str,
    user_email: str | None,
    expires_in_seconds: int | None,
) -> McpOAuthSession:
    ttl_s = max(60, int(expires_in_seconds)) if expires_in_seconds is not None else MCP_SESSION_TTL_SECONDS
    ts = now_ms()
    sess = McpOAuthSession(
        id=random_token("mcp_session"),
        access_token=access_token,
        refresh_token=refresh_token,
        user_id=user_id,
        user_email=user_email,
        created_at=ts,
        expires_at=ts + ttl_s * 1000,
    )
    await store.save_session(sess, ttl_s)
    return sess


async def create_authorization_code(
    store: OAuthStateStore,
    *,
    session_id: str,
    client_id: str,
    redirect_uri: str,
    scope: str,
    code_challenge: str,
) -> McpAuthorizationCode:
    ts = now_ms()
    record = McpAuthorizationCode(
        code=random_token("mcp_code"),
        session_id=session_id,
        client_id=client_id,
        redirect_uri=redirect_uri,
        scope=scope,
        code_challenge=code_challenge,
        code_challenge_method="S256",
        created_at=ts,
        expires_at=ts + AUTH_CODE_TTL_SECONDS * 1000,
    )
    await store.save_code(record, AUTH_CODE_TTL_SECONDS)
    return record


async def create_pending_supabase_flow(
    store: OAuthStateStore,
    *,
    provider: str,
    return_to: str,
) -> PendingSupabaseFlow:
    ts = now_ms()
    flow = PendingSupabaseFlow(
        id=random_token("supabase_flow"),
        provider=provider,
        return_to=return_to,
        code_verifier=random_token("code_verifier"),
        created_at=ts,
        expires_at=ts + SUPABASE_FLOW_TTL_SECONDS * 1000,
    )
    await store.save_flow(flow, SUPABASE_FLOW_TTL_SECONDS)
    return flow


class SupabaseAuthError(Exception):
    """Sanitized error raised on Supabase Auth HTTP failure (never contains secrets/tokens)."""


async def _supabase_request(
    http_client: httpx.AsyncClient | None,
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None = None,
) -> httpx.Response:
    if http_client is not None:
        return await http_client.request(method, url, headers=headers, json=json_body, timeout=15.0)
    async with httpx.AsyncClient(timeout=15.0) as client:
        return await client.request(method, url, headers=headers, json=json_body)


async def resolve_user_from_supabase_access_token(
    http_client: httpx.AsyncClient | None,
    settings: Settings,
    token: str,
) -> tuple[str, str | None]:
    if not settings.supabase_url.strip() or not settings.supabase_publishable_key.strip():
        raise SupabaseAuthError("Supabase auth env is not configured")
    try:
        resp = await _supabase_request(
            http_client,
            "GET",
            f"{get_supabase_auth_base_url(settings)}/user",
            headers={
                "Authorization": f"Bearer {token}",
                "apikey": settings.supabase_publishable_key.strip(),
            },
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError("Invalid or expired user token") from exc
    if resp.status_code >= 400:
        raise SupabaseAuthError("Invalid or expired user token")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SupabaseAuthError("Invalid or expired user token") from exc
    user_id = payload.get("id") if isinstance(payload, dict) else None
    email = payload.get("email") if isinstance(payload, dict) else None
    if not isinstance(user_id, str) or not user_id.strip():
        raise SupabaseAuthError("User token missing id")
    return user_id.strip(), email.strip() if isinstance(email, str) and email.strip() else None


async def exchange_supabase_pkce_code(
    http_client: httpx.AsyncClient | None,
    settings: Settings,
    auth_code: str,
    code_verifier: str,
) -> dict[str, Any]:
    try:
        resp = await _supabase_request(
            http_client,
            "POST",
            f"{get_supabase_auth_base_url(settings)}/token?grant_type=pkce",
            headers={
                "Content-Type": "application/json",
                "apikey": settings.supabase_publishable_key.strip(),
            },
            json_body={"auth_code": auth_code, "code_verifier": code_verifier},
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError("Failed to exchange Supabase PKCE code") from exc
    if resp.status_code >= 400:
        raise SupabaseAuthError("Failed to exchange Supabase PKCE code")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SupabaseAuthError("Failed to exchange Supabase PKCE code") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str):
        raise SupabaseAuthError("Failed to exchange Supabase PKCE code")
    return payload


async def sign_in_supabase_with_password(
    http_client: httpx.AsyncClient | None,
    settings: Settings,
    email: str,
    password: str,
) -> dict[str, Any]:
    try:
        resp = await _supabase_request(
            http_client,
            "POST",
            f"{get_supabase_auth_base_url(settings)}/token?grant_type=password",
            headers={
                "Content-Type": "application/json",
                "apikey": settings.supabase_publishable_key.strip(),
            },
            json_body={"email": email, "password": password},
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError("Invalid email or password") from exc
    if resp.status_code >= 400:
        msg = "Invalid email or password"
        try:
            err_body = resp.json()
            if isinstance(err_body, dict):
                candidate = err_body.get("msg") or err_body.get("error_description")
                if isinstance(candidate, str) and candidate.strip():
                    msg = candidate.strip()
        except ValueError:
            pass
        raise SupabaseAuthError(msg)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SupabaseAuthError("Invalid email or password") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str):
        raise SupabaseAuthError("Invalid email or password")
    return payload


async def refresh_supabase_access_token(
    http_client: httpx.AsyncClient | None,
    settings: Settings,
    refresh_token: str,
) -> dict[str, Any]:
    try:
        resp = await _supabase_request(
            http_client,
            "POST",
            f"{get_supabase_auth_base_url(settings)}/token?grant_type=refresh_token",
            headers={
                "Content-Type": "application/json",
                "apikey": settings.supabase_publishable_key.strip(),
            },
            json_body={"refresh_token": refresh_token},
        )
    except httpx.HTTPError as exc:
        raise SupabaseAuthError("Failed to refresh Supabase access token") from exc
    if resp.status_code >= 400:
        raise SupabaseAuthError("Failed to refresh Supabase access token")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SupabaseAuthError("Failed to refresh Supabase access token") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("access_token"), str):
        raise SupabaseAuthError("Failed to refresh Supabase access token")
    return payload
