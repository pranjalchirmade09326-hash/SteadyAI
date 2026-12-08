from __future__ import annotations

import argparse
import asyncio
import re
import sys
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.db import dispose_engine, get_session_factory
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User, Workspace, WorkspaceMember


@dataclass(frozen=True, slots=True)
class AdminProvisionResult:
    user_id: str
    email: str
    workspace_id: str
    created_user: bool


def _unique_username(email: str, user_id: uuid.UUID) -> str:
    local = email.split("@", 1)[0]
    sanitized = re.sub(r"[^a-zA-Z0-9_]", "_", local).strip("_").lower() or "admin"
    return f"{sanitized[:20]}_{user_id.hex[:6]}"


async def ensure_admin_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    name: str | None = None,
) -> AdminProvisionResult:
    """Idempotently create or promote an ADMIN user, password hash, and ADMIN workspace membership."""
    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("A valid --email address is required")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")

    pw_hash = hash_password(password)
    display_name = name.strip() if name and name.strip() else normalized_email.split("@", 1)[0]
    now = timeutil.utc_now()

    user = await session.scalar(select(User).where(func.lower(User.email) == normalized_email).limit(1))
    created_user = False
    if user is None:
        created_user = True
        new_id = uuid.uuid4()
        user = User(
            id=new_id,
            email=normalized_email,
            username=_unique_username(normalized_email, new_id),
            display_name=display_name,
            password_hash=pw_hash,
            role=UserRole.ADMIN,
        )
        session.add(user)
        await session.flush()
    else:
        user.email = normalized_email
        user.password_hash = pw_hash
        user.role = UserRole.ADMIN
        if name and name.strip():
            user.display_name = display_name
        user.updated_at = now

    memberships = list(
        (await session.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))).all()
    )
    if memberships:
        for membership in memberships:
            membership.role = UserRole.ADMIN
        workspace_id = memberships[0].workspace_id
    else:
        workspace = Workspace(
            id=str(uuid.uuid4()),
            name=f"{user.display_name or 'Admin'} Workspace",
            owner_id=user.id,
        )
        session.add(workspace)
        await session.flush()
        session.add(
            WorkspaceMember(
                id=str(uuid.uuid4()),
                workspace_id=workspace.id,
                user_id=user.id,
                role=UserRole.ADMIN,
            )
        )
        workspace_id = workspace.id

    await session.commit()
    return AdminProvisionResult(
        user_id=str(user.id),
        email=user.email,
        workspace_id=workspace_id,
        created_user=created_user,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create or promote a SteadyAI ADMIN account.")
    parser.add_argument("--email", required=True, help="Admin user email address")
    parser.add_argument("--password", required=True, help="Admin password (min 8 chars)")
    parser.add_argument("--name", default=None, help="Optional display name")
    return parser


async def _run_cli(args: argparse.Namespace) -> AdminProvisionResult:
    factory = get_session_factory()
    try:
        async with factory() as session:
            return await ensure_admin_user(
                session,
                email=str(args.email),
                password=str(args.password),
                name=str(args.name) if args.name is not None else None,
            )
    finally:
        await dispose_engine()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        result = asyncio.run(_run_cli(args))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    action = "Created" if result.created_user else "Updated"
    print(f"{action} ADMIN user {result.email} (id={result.user_id}, workspace={result.workspace_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
