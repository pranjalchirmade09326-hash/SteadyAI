from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.agent import AgentDefinition, AgentEvent, AgentRun
from app.models.enums import AgentEventType, AgentRunStatus, CoachAssignmentStatus, UserRole
from app.models.user import CoachAssignment, User, Workspace, WorkspaceMember

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase3-admin-test-secret-012345678901"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def admin_db_env() -> AsyncIterator[None]:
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


def _make_admin_app() -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )


async def _cleanup_admin_entities(user_ids: list[uuid.UUID], agent_def_ids: list[str] | None = None) -> None:
    factory = get_session_factory()
    async with factory() as session:
        if user_ids:
            run_ids = list((await session.scalars(select(AgentRun.id).where(AgentRun.user_id.in_(user_ids)))).all())
            if run_ids:
                await session.execute(delete(AgentEvent).where(AgentEvent.run_id.in_(run_ids)))
                await session.execute(delete(AgentRun).where(AgentRun.id.in_(run_ids)))
            await session.execute(
                delete(CoachAssignment).where(
                    (CoachAssignment.coach_id.in_(user_ids)) | (CoachAssignment.member_id.in_(user_ids))
                )
            )
            await session.execute(delete(WorkspaceMember).where(WorkspaceMember.user_id.in_(user_ids)))
            await session.execute(delete(Workspace).where(Workspace.owner_id.in_(user_ids)))
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        if agent_def_ids:
            await session.execute(delete(AgentDefinition).where(AgentDefinition.id.in_(agent_def_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping admin DB tests")
async def test_admin_agentops_rbac_and_masking(admin_db_env: None) -> None:
    del admin_db_env
    tag = uuid.uuid4().hex[:8]
    admin_user = User(email=f"adm_{tag}@example.test", username=f"adm_{tag}", role=UserRole.ADMIN)
    member_user = User(email=f"mem_{tag}@example.test", username=f"mem_{tag}", role=UserRole.MEMBER)
    coach_user = User(email=f"coach_{tag}@example.test", username=f"coach_{tag}", role=UserRole.COACH)
    agent_def = AgentDefinition(agent_id=f"test_agent_{tag}")
    created_users: list[uuid.UUID] = []
    created_defs: list[str] = []
    app = _make_admin_app()

    try:
        factory = get_session_factory()
        async with factory() as session:
            session.add_all([admin_user, member_user, coach_user, agent_def])
            await session.flush()
            created_users.extend([admin_user.id, member_user.id, coach_user.id])
            created_defs.append(agent_def.id)

            admin_ws = Workspace(id=str(uuid.uuid4()), name="Admin WS", owner_id=admin_user.id)
            member_ws = Workspace(id=str(uuid.uuid4()), name="Member WS", owner_id=member_user.id)
            coach_ws = Workspace(id=str(uuid.uuid4()), name="Coach WS", owner_id=coach_user.id)
            session.add_all([admin_ws, member_ws, coach_ws])
            await session.flush()

            session.add_all(
                [
                    WorkspaceMember(workspace_id=admin_ws.id, user_id=admin_user.id, role=UserRole.ADMIN),
                    WorkspaceMember(workspace_id=member_ws.id, user_id=member_user.id, role=UserRole.MEMBER),
                    WorkspaceMember(workspace_id=coach_ws.id, user_id=coach_user.id, role=UserRole.COACH),
                ]
            )

            run = AgentRun(
                agent_definition_id=agent_def.id,
                user_id=member_user.id,
                status=AgentRunStatus.FAILURE,
                input={"secretPrompt": "do not leak"},
                output={"plan": "secret output"},
                error={"msg": "boom"},
            )
            session.add(run)
            await session.flush()
            session.add(AgentEvent(run_id=run.id, type=AgentEventType.INFO, payload={"step": "start"}))
            await session.commit()

        admin_tok = sign_jwt(str(admin_user.id), email=admin_user.email, role="ADMIN", secret=TEST_JWT_SECRET)
        admin_no_role_tok = sign_jwt(str(admin_user.id), email=admin_user.email, secret=TEST_JWT_SECRET)
        member_tok = sign_jwt(str(member_user.id), email=member_user.email, role="MEMBER", secret=TEST_JWT_SECRET)
        coach_tok = sign_jwt(str(coach_user.id), email=coach_user.email, role="COACH", secret=TEST_JWT_SECRET)

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            unauth = await client.get("/api/admin/agentops/runs")
            assert unauth.status_code == 401

            for non_admin_tok in (member_tok, coach_tok):
                denied = await client.get(
                    "/api/admin/agentops/runs",
                    headers={"Authorization": f"Bearer {non_admin_tok}"},
                )
                assert denied.status_code == 403
                assert denied.json() == {"error": "Forbidden", "message": "Insufficient role permissions"}

            # Also passes when JWT omits role claim and DB WorkspaceMember has ADMIN
            ok_fallback = await client.get(
                "/api/admin/agentops/runs",
                headers={"Authorization": f"Bearer {admin_no_role_tok}"},
            )
            assert ok_fallback.status_code == 200

            ok = await client.get("/api/admin/agentops/runs", headers={"Authorization": f"Bearer {admin_tok}"})
            assert ok.status_code == 200
            runs = ok.json()
            matching = [r for r in runs if r["agentDefinitionId"] == agent_def.id]
            assert len(matching) == 1
            item = matching[0]
            assert item["input"] == "Sensitive input masked"
            assert item["output"] == "Summary available"
            assert item["error"] == "Error summary available"
            assert item["agentDefinition"]["agentId"] == agent_def.agent_id
            assert len(item["events"]) == 1
            assert item["events"][0]["type"] == "INFO"
    finally:
        await _cleanup_admin_entities(created_users, created_defs)


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping admin role & assignment DB tests")
async def test_admin_role_promotion_and_coach_assignments_lifecycle(admin_db_env: None) -> None:
    del admin_db_env
    tag = uuid.uuid4().hex[:8]
    admin_user = User(email=f"role_adm_{tag}@example.test", username=f"role_adm_{tag}", role=UserRole.ADMIN)
    created_users: list[uuid.UUID] = []
    app = _make_admin_app()

    try:
        factory = get_session_factory()
        async with factory() as session:
            session.add(admin_user)
            await session.flush()
            created_users.append(admin_user.id)
            adm_ws = Workspace(id=str(uuid.uuid4()), name="Admin Space", owner_id=admin_user.id)
            session.add(adm_ws)
            await session.flush()
            session.add(WorkspaceMember(workspace_id=adm_ws.id, user_id=admin_user.id, role=UserRole.ADMIN))
            await session.commit()

        admin_tok = sign_jwt(str(admin_user.id), email=admin_user.email, role="ADMIN", secret=TEST_JWT_SECRET)
        admin_headers = {"Authorization": f"Bearer {admin_tok}"}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            reg_coach = await client.post(
                "/api/auth/register",
                json={"email": f"c_{tag}@example.test", "password": "Password123!", "name": "Coach C"},
            )
            reg_member = await client.post(
                "/api/auth/register",
                json={"email": f"m_{tag}@example.test", "password": "Password123!", "name": "Member M"},
            )
            assert reg_coach.status_code == 201 and reg_member.status_code == 201
            coach_id = reg_coach.json()["user"]["id"]
            member_id = reg_member.json()["user"]["id"]
            coach_tok = reg_coach.json()["token"]
            member_tok = reg_member.json()["token"]
            created_users.extend([uuid.UUID(coach_id), uuid.UUID(member_id)])

            # Non-admin blocked 403 on role update and coach assignment endpoints
            assert (
                await client.post(
                    f"/api/admin/users/{coach_id}/role",
                    json={"role": "COACH"},
                    headers={"Authorization": f"Bearer {member_tok}"},
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/api/admin/coach-assignments",
                    json={"coachId": coach_id, "memberId": member_id},
                    headers={"Authorization": f"Bearer {coach_tok}"},
                )
            ).status_code == 403

            # Unknown user -> 404 on role promotion & assignment
            assert (
                await client.post(
                    f"/api/admin/users/{uuid.uuid4()}/role",
                    json={"role": "COACH"},
                    headers=admin_headers,
                )
            ).status_code == 404
            assert (
                await client.post(
                    "/api/admin/coach-assignments",
                    json={"coachId": str(uuid.uuid4()), "memberId": member_id},
                    headers=admin_headers,
                )
            ).status_code == 404

            # Coach lacking COACH role -> 400
            lacks_coach = await client.post(
                "/api/admin/coach-assignments",
                json={"coachId": coach_id, "memberId": member_id},
                headers=admin_headers,
            )
            assert lacks_coach.status_code == 400

            # Promote coach_id to COACH via POST /admin/users/{id}/role
            promoted = await client.post(
                f"/api/admin/users/{coach_id}/role",
                json={"role": "COACH"},
                headers=admin_headers,
            )
            assert promoted.status_code == 200
            assert promoted.json()["user"]["role"] == "COACH"

            # Subsequent login emits COACH role in JWT
            coach_login = await client.post(
                "/api/auth/login",
                json={"email": f"c_{tag}@example.test", "password": "Password123!"},
            )
            assert coach_login.status_code == 200
            assert coach_login.json()["user"]["role"] == "COACH"

            # Assigning non-MEMBER target (coach assigned as member) -> 400
            not_member = await client.post(
                "/api/admin/coach-assignments",
                json={"coachId": coach_id, "memberId": coach_id},
                headers=admin_headers,
            )
            assert not_member.status_code == 400

            # Assign COACH -> MEMBER succeeds (ACTIVE)
            assigned = await client.post(
                "/api/admin/coach-assignments",
                json={"coachId": coach_id, "memberId": member_id},
                headers=admin_headers,
            )
            assert assigned.status_code == 200
            assignment_id = assigned.json()["assignment"]["id"]
            assert assigned.json()["assignment"]["status"] == "ACTIVE"

            # Non-admin blocked 403 on DELETE /coach-assignments
            assert (
                await client.request(
                    "DELETE",
                    "/api/admin/coach-assignments",
                    json={"coachId": coach_id, "memberId": member_id},
                    headers={"Authorization": f"Bearer {member_tok}"},
                )
            ).status_code == 403

            # DELETE via JSON body sets INACTIVE
            deactivated = await client.request(
                "DELETE",
                "/api/admin/coach-assignments",
                json={"coachId": coach_id, "memberId": member_id},
                headers=admin_headers,
            )
            assert deactivated.status_code == 200
            assert deactivated.json()["assignment"]["id"] == assignment_id
            assert deactivated.json()["assignment"]["status"] == "INACTIVE"

            # Re-POST upserts same CoachAssignment row back to ACTIVE
            reactivated = await client.post(
                "/api/admin/coach-assignments",
                json={"coachId": coach_id, "memberId": member_id},
                headers=admin_headers,
            )
            assert reactivated.status_code == 200
            assert reactivated.json()["assignment"]["id"] == assignment_id
            assert reactivated.json()["assignment"]["status"] == "ACTIVE"

            # DELETE via query params also works cleanly
            deactivated_qp = await client.delete(
                "/api/admin/coach-assignments",
                params={"coachId": coach_id, "memberId": member_id},
                headers=admin_headers,
            )
            assert deactivated_qp.status_code == 200
            assert deactivated_qp.json()["assignment"]["status"] == "INACTIVE"

        async with factory() as session:
            db_assign = await session.scalar(
                select(CoachAssignment).where(CoachAssignment.id == uuid.UUID(assignment_id))
            )
            assert db_assign is not None
            assert db_assign.status == CoachAssignmentStatus.INACTIVE
    finally:
        await _cleanup_admin_entities(created_users)
