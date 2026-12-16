from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.main import create_app
from app.models.user import User, UserApiKeys, Workspace, WorkspaceMember
from app.services.user_api_keys import decrypt_api_key, encrypt_api_key, mask_api_key_suffix

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase3-user-api-keys-secret-0123456789"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def api_keys_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_app_env = os.environ.get("APP_ENV")
    old_db_url = os.environ.get("DATABASE_URL")
    old_jwt = os.environ.get("JWT_SECRET")
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    get_settings.cache_clear()
    await dispose_engine()

    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in (("APP_ENV", old_app_env), ("DATABASE_URL", old_db_url), ("JWT_SECRET", old_jwt)):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


def test_fernet_encrypt_decrypt_and_mask_unit() -> None:
    fernet_key = Fernet.generate_key().decode("utf-8")
    settings = Settings(_env_file=None, APP_ENV="test", API_KEY_ENCRYPTION_KEY=fernet_key)
    plaintext = "AIzaSyExampleKeySecret12345678"

    ciphertext = encrypt_api_key(plaintext, settings)
    assert ciphertext != plaintext
    assert plaintext not in ciphertext
    assert decrypt_api_key(ciphertext, settings) == plaintext

    masked = mask_api_key_suffix(plaintext)
    assert masked.endswith("5678")
    assert "AIza" not in masked
    assert plaintext not in masked
    assert mask_api_key_suffix("short8") == "••••••••"


def _make_api_keys_app(fernet_key: str) -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            API_KEY_ENCRYPTION_KEY=fernet_key,
            ALLOW_DEV_AUTH=False,
        )
    )


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(delete(UserApiKeys).where(UserApiKeys.user_id.in_(user_ids)))
        await session.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids)))
        await session.execute(delete(Workspace).where(Workspace.owner_id.in_(user_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping user API keys DB tests")
async def test_user_api_keys_fernet_roundtrip_and_no_plaintext_in_db(api_keys_db_env: None) -> None:
    del api_keys_db_env
    fernet_key = Fernet.generate_key().decode("utf-8")
    fernet = Fernet(fernet_key.encode("utf-8"))
    tag = uuid.uuid4().hex[:8]
    email = f"apikeys_{tag}@example.test"
    gemini_secret = "AIzaSyTestSecretGemini9988"
    groq_secret = "gsk_testSecretGroqValue7766"
    created_ids: list[uuid.UUID] = []

    app = _make_api_keys_app(fernet_key)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            unauth = await client.get("/api/user/api-keys")
            assert unauth.status_code == 401
            assert unauth.json() == {"error": "Missing Bearer token"}

            reg = await client.post("/api/auth/register", json={"email": email, "password": "Password123!"})
            assert reg.status_code == 201
            token = reg.json()["token"]
            uid = uuid.UUID(reg.json()["user"]["id"])
            created_ids.append(uid)
            headers = {"Authorization": f"Bearer {token}"}

            initial = await client.get("/api/user/api-keys", headers=headers)
            assert initial.status_code == 200
            assert initial.json() == {
                "hasGeminiKey": False,
                "hasGroqKey": False,
                "geminiApiKeyMasked": None,
                "groqApiKeyMasked": None,
                "updatedAt": None,
            }

            saved = await client.post(
                "/api/user/api-keys",
                json={"geminiApiKey": f"  {gemini_secret}  ", "groqApiKey": groq_secret},
                headers=headers,
            )
            assert saved.status_code == 200
            assert saved.json() == {"success": True}

        # Verify Postgres row stores Fernet ciphertext, never plaintext
        factory = get_session_factory()
        async with factory() as session:
            db_row = await session.scalar(select(UserApiKeys).where(UserApiKeys.user_id == uid))
            assert db_row is not None
            assert db_row.gemini_api_key is not None
            assert db_row.groq_api_key is not None
            assert db_row.gemini_api_key != gemini_secret
            assert gemini_secret not in db_row.gemini_api_key
            assert db_row.groq_api_key != groq_secret
            assert groq_secret not in db_row.groq_api_key
            assert fernet.decrypt(db_row.gemini_api_key.encode("utf-8")).decode("utf-8") == gemini_secret
            assert fernet.decrypt(db_row.groq_api_key.encode("utf-8")).decode("utf-8") == groq_secret

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            fetched = await client.get("/api/user/api-keys", headers=headers)
            assert fetched.status_code == 200
            body = fetched.json()
            assert body["hasGeminiKey"] is True
            assert body["hasGroqKey"] is True
            assert body["geminiApiKeyMasked"].endswith("9988")
            assert "AIza" not in body["geminiApiKeyMasked"]
            assert gemini_secret not in body["geminiApiKeyMasked"]
            assert body["groqApiKeyMasked"].endswith("7766")
            assert "gsk_" not in body["groqApiKeyMasked"]
            assert groq_secret not in body["groqApiKeyMasked"]
            assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", body["updatedAt"])

            # Clear only Gemini key; Groq must stay intact
            cleared = await client.post("/api/user/api-keys", json={"geminiApiKey": ""}, headers=headers)
            assert cleared.status_code == 200
            assert cleared.json() == {"success": True}

            after_clear = await client.get("/api/user/api-keys", headers=headers)
            assert after_clear.status_code == 200
            ac_body = after_clear.json()
            assert ac_body["hasGeminiKey"] is False
            assert ac_body["geminiApiKeyMasked"] is None
            assert ac_body["hasGroqKey"] is True
            assert ac_body["groqApiKeyMasked"].endswith("7766")

        # Refuses to write plaintext when API_KEY_ENCRYPTION_KEY is unset
        no_key_app = _make_api_keys_app("")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=no_key_app),
            base_url="http://testserver",
        ) as client:
            refused = await client.post("/api/user/api-keys", json={"geminiApiKey": "should-not-store"}, headers=headers)
            assert refused.status_code == 503
            assert refused.json() == {"error": "API key encryption is not configured on the server"}
    finally:
        await _cleanup_users(created_ids)
