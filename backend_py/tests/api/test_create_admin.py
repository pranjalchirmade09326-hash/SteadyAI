from __future__ import annotations

import asyncio
import os
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import verify_password
from app.models.enums import UserRole
from app.models.user import User, Workspace, WorkspaceMember
from scripts.create_admin import ensure_admin_user

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def create_admin_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = "create-admin-test-secret-0123456789"
    get_settings.cache_clear()
    await dispose_engine()
    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in old_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


async def _cleanup_admin_by_email(emails: list[str]) -> None:
    factory = get_session_factory()
    async with factory() as session:
        users = (await session.scalars(select(User).where(User.email.in_(emails)))).all()
        user_ids = [u.id for u in users]
        if user_ids:
            await session.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids)))
            await session.execute(delete(Workspace).where(Workspace.owner_id.in_(user_ids)))
            await session.execute(delete(User).where(User.id.in_(user_ids)))
            await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping create_admin DB tests")
async def test_create_admin_idempotent_create_and_promote(create_admin_db_env: None) -> None:
    del create_admin_db_env
    tag = uuid.uuid4().hex[:8]
    fresh_email = f"Admin.Fresh.{tag}@Example.com"
    promoted_email = f"member.promote.{tag}@example.com"
    factory = get_session_factory()

    # Pre-create a regular MEMBER with workspace membership
    member_id = uuid.uuid4()
    ws_id = str(uuid.uuid4())
    async with factory() as session:
        session.add(
            User(
                id=member_id,
                email=promoted_email,
                username=f"prom_{tag}",
                display_name="Member Initially",
                role=UserRole.MEMBER,
            )
        )
        await session.flush()
        session.add(Workspace(id=ws_id, name="Member WS", owner_id=member_id))
        await session.flush()
        session.add(WorkspaceMember(id=str(uuid.uuid4()), workspace_id=ws_id, user_id=member_id, role=UserRole.MEMBER))
        await session.commit()

    try:
        async with factory() as session:
            created = await ensure_admin_user(
                session,
                email=fresh_email,
                password="InitialPassword123!",
                name="First Admin",
            )
            assert created.created_user is True
            assert created.email == fresh_email.lower()

        async with factory() as session:
            promoted = await ensure_admin_user(
                session,
                email=promoted_email,
                password="PromotedPassword123!",
                name="Promoted Admin",
            )
            assert promoted.created_user is False
            assert promoted.user_id == str(member_id)

        # Verify CLI invocation updates idempotently without duplicate rows
        backend_root = Path(__file__).resolve().parents[2]
        env = dict(os.environ)
        env["APP_ENV"] = "test"
        env["DATABASE_URL"] = TEST_DB_URL
        env["JWT_SECRET"] = "create-admin-test-secret-0123456789"
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "scripts.create_admin",
            "--email",
            fresh_email.lower(),
            "--password",
            "RotatedPassword123!",
            cwd=str(backend_root),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout_b, stderr_b = await proc.communicate()
        assert proc.returncode == 0, stderr_b.decode("utf-8", errors="replace")

        async with factory() as verify_session:
            fresh_user = await verify_session.scalar(select(User).where(User.email == fresh_email.lower()))
            prom_user = await verify_session.scalar(select(User).where(User.id == member_id))
            assert fresh_user is not None
            assert fresh_user.role == UserRole.ADMIN
            assert fresh_user.password_hash is not None
            assert verify_password("RotatedPassword123!", fresh_user.password_hash)

            assert prom_user is not None
            assert prom_user.role == UserRole.ADMIN
            assert prom_user.display_name == "Promoted Admin"
            prom_member = await verify_session.scalar(
                select(WorkspaceMember).where(WorkspaceMember.user_id == member_id)
            )
            assert prom_member is not None and prom_member.role == UserRole.ADMIN
    finally:
        await _cleanup_admin_by_email([fresh_email.lower(), promoted_email])
