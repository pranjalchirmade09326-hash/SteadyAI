from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.db import dispose_engine, get_session_factory
from app.models.enums import UserRole
from app.models.user import User, UserApiKeys, Workspace
from app.services.user_api_keys import decrypt_api_key
from scripts.encrypt_user_api_keys import encrypt_user_api_keys

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
BACKEND_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_encrypt_user_api_keys_dry_run_apply_idempotent_and_foreign_key_abort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    fernet_key = Fernet.generate_key().decode("ascii")
    other_fernet_key = Fernet.generate_key().decode("ascii")
    fernet = Fernet(fernet_key.encode("ascii"))
    other_fernet = Fernet(other_fernet_key.encode("ascii"))

    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=TEST_DB_URL,
        JWT_SECRET="enc-script-jwt-secret-0123456789abcdef",
        API_KEY_ENCRYPTION_KEY=fernet_key,
    )
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.delenv("DIRECT_URL", raising=False)
    monkeypatch.setenv("API_KEY_ENCRYPTION_KEY", fernet_key)
    await dispose_engine()

    tag = uuid.uuid4().hex[:8]
    u1 = uuid.UUID(f"91000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    u2 = uuid.UUID(f"91000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    u3 = uuid.UUID(f"91000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    u4 = uuid.UUID(f"91000004-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uids = [u1, u2, u3, u4]
    ws_ids = [f"ws-enc-{i}-{tag}" for i in range(4)]

    plain_gem_1 = f"plain-gemini-secret-1-{tag}"
    plain_groq_1 = f"plain-groq-secret-1-{tag}"
    plain_groq_2 = f"plain-groq-secret-2-{tag}"
    pre_enc_gem_2 = fernet.encrypt(b"already-encrypted-gem-2").decode("ascii")
    pre_enc_gem_3 = fernet.encrypt(b"already-encrypted-gem-3").decode("ascii")

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=u1, email=f"e1_{tag}@test.local", username=f"e1_{tag}", role=UserRole.MEMBER),
                    User(id=u2, email=f"e2_{tag}@test.local", username=f"e2_{tag}", role=UserRole.MEMBER),
                    User(id=u3, email=f"e3_{tag}@test.local", username=f"e3_{tag}", role=UserRole.MEMBER),
                    User(id=u4, email=f"e4_{tag}@test.local", username=f"e4_{tag}", role=UserRole.MEMBER),
                    Workspace(id=ws_ids[0], name="W1", owner_id=u1),
                    Workspace(id=ws_ids[1], name="W2", owner_id=u2),
                    Workspace(id=ws_ids[2], name="W3", owner_id=u3),
                    Workspace(id=ws_ids[3], name="W4", owner_id=u4),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    UserApiKeys(user_id=u1, gemini_api_key=plain_gem_1, groq_api_key=plain_groq_1),
                    UserApiKeys(user_id=u2, gemini_api_key=pre_enc_gem_2, groq_api_key=plain_groq_2),
                    UserApiKeys(user_id=u3, gemini_api_key=pre_enc_gem_3, groq_api_key=None),
                    UserApiKeys(user_id=u4, gemini_api_key="", groq_api_key=None),
                ]
            )
            await session.commit()

        # 1. Default dry-run makes zero changes and prints no secret values
        dry = await encrypt_user_api_keys(database_url=TEST_DB_URL, encryption_key=fernet_key)
        assert dry.mode == "dry-run"
        assert dry.scanned_rows == 4
        assert dry.updated_rows == 2
        assert dry.encrypted_fields == 3
        assert dry.already_encrypted_fields == 2

        async with factory() as check_dry:
            r1 = await check_dry.scalar(select(UserApiKeys).where(UserApiKeys.user_id == u1))
            assert r1 is not None
            assert r1.gemini_api_key == plain_gem_1
            assert r1.groq_api_key == plain_groq_1

        # 2. CLI default is dry-run and leaks zero key material
        cli_env = dict(os.environ)
        cli_env["DATABASE_URL"] = TEST_DB_URL
        cli_env.pop("DIRECT_URL", None)
        cli_env["API_KEY_ENCRYPTION_KEY"] = fernet_key
        proc = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-m", "scripts.encrypt_user_api_keys"],
            cwd=str(BACKEND_ROOT),
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert proc.returncode == 0, f"stderr={proc.stderr} stdout={proc.stdout}"
        out_dry = proc.stdout + proc.stderr
        assert "mode=dry-run" in out_dry
        for secret in (plain_gem_1, plain_groq_1, plain_groq_2, pre_enc_gem_2, fernet_key):
            assert secret not in out_dry

        # 3. First --apply encrypts plaintext rows in one transaction, preserving pre-encrypted ciphertexts
        first = await encrypt_user_api_keys(database_url=TEST_DB_URL, encryption_key=fernet_key, apply=True)
        assert first.mode == "apply"
        assert first.updated_rows == 2
        assert first.encrypted_fields == 3
        assert first.already_encrypted_fields == 2

        async with factory() as check_enc:
            rows = {
                row.user_id: row
                for row in (await check_enc.scalars(select(UserApiKeys).where(UserApiKeys.user_id.in_(uids)))).all()
            }
        g1 = rows[u1].gemini_api_key
        q1 = rows[u1].groq_api_key
        q2 = rows[u2].groq_api_key
        assert g1 is not None and g1 != plain_gem_1
        assert decrypt_api_key(g1, settings) == plain_gem_1
        assert q1 is not None and decrypt_api_key(q1, settings) == plain_groq_1
        assert rows[u2].gemini_api_key == pre_enc_gem_2
        assert q2 is not None and decrypt_api_key(q2, settings) == plain_groq_2
        assert rows[u3].gemini_api_key == pre_enc_gem_3
        assert rows[u4].gemini_api_key == "" and rows[u4].groq_api_key is None

        # 4. Second --apply run is 100% idempotent
        second = await encrypt_user_api_keys(database_url=TEST_DB_URL, encryption_key=fernet_key, apply=True)
        assert second.mode == "apply"
        assert second.scanned_rows == 4
        assert second.updated_rows == 0
        assert second.encrypted_fields == 0
        assert second.already_encrypted_fields == 5

        # 5. Foreign Fernet token triggers atomic abort leaving plaintext rows untouched
        async with factory() as add_bad:
            u4_row = await add_bad.scalar(select(UserApiKeys).where(UserApiKeys.user_id == u4))
            assert u4_row is not None
            u4_row.gemini_api_key = f"new-plain-{tag}"
            u4_row.groq_api_key = other_fernet.encrypt(b"encrypted-with-other-key").decode("ascii")
            await add_bad.commit()
        with pytest.raises(RuntimeError, match="aborting transaction"):
            await encrypt_user_api_keys(database_url=TEST_DB_URL, encryption_key=fernet_key, apply=True)
        async with factory() as check_rollback:
            u4_after = await check_rollback.scalar(select(UserApiKeys).where(UserApiKeys.user_id == u4))
            assert u4_after is not None and u4_after.gemini_api_key == f"new-plain-{tag}"
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(UserApiKeys).where(UserApiKeys.user_id.in_(uids)))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_(uids)))
            await cleanup.commit()
        await dispose_engine()
