from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.agents.runtime import steady_ai_internal_runtime
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.agent import AgentDefinition, AgentEvent, AgentRun
from app.models.enums import AgentEventType, AgentRunStatus, UserRole
from app.models.user import User
from app.services.llm import FakeLlmAdapter

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase6a-test-secret-0123456789abcdef012345"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def phase6a_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return
    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "ALLOW_DEV_AUTH")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    os.environ["ALLOW_DEV_AUTH"] = "false"
    get_settings.cache_clear()
    await dispose_engine()
    try:
        yield
    finally:
        await dispose_engine()
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping Phase 6A DB tests")
async def test_phase6a_routes_with_fake_llm_and_rate_limit(phase6a_db_env: None) -> None:
    del phase6a_db_env
    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    factory = get_session_factory()
    async with factory() as session:
        session.add(User(id=uid, email=f"p6a_{tag}@test.local", username=f"p6a_{tag}", role=UserRole.MEMBER))
        await session.commit()

    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            LLM_PROVIDER="fake",
            ALLOW_DEV_AUTH=False,
        )
    )
    fake_meal = json.dumps(
        {
            "days": [
                {"day": d, "meals": [{"slot": "breakfast", "name": f"Bowl {d}", "portion": "1", "reason": "Steady"}]}
                for d in (1, 2, 3)
            ],
            "groceryList": [{"item": "oats", "quantity": "1", "category": "grains"}],
            "reasoning": {"approach": "Simple", "constraintsApplied": ["3d"], "safetyNote": "Lifestyle only"},
        }
    )
    app.state.fake_llm = FakeLlmAdapter(responses=[fake_meal, "Sleep consistently for better recovery."])
    token = sign_jwt(str(uid), role="MEMBER", secret=TEST_JWT_SECRET)
    headers = {"Authorization": f"Bearer {token}"}

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            r_agent = await client.post(
                "/api/agents/respond",
                json={"agentType": "MEAL_PLANNER", "prompt": "Simple bowls"},
                headers=headers,
            )
            assert r_agent.status_code == 200
            assert "Bowl 1" in r_agent.json()["text"]

            r_edu = await client.post(
                "/api/educator",
                json={"userQuestion": "Why does sleep matter?"},
                headers=headers,
            )
            assert r_edu.status_code == 200
            assert r_edu.json()["provider"] == "llm"
            assert "Sleep consistently" in r_edu.json()["lesson"]

            r_mcp_arr = await client.post(
                "/api/mcp/user-summary",
                json={"profile": []},
                headers=headers,
            )
            assert r_mcp_arr.status_code == 400
            assert r_mcp_arr.json() == {"error": "profile.userId is required"}

            # Rate limit: 21st call to /api/agents/respond hits 429
            last_status = 0
            last_body: Any = None
            for _ in range(20):
                resp = await client.post(
                    "/api/agents/respond",
                    json={"agentType": "HABIT_COACH", "prompt": "Keep walking"},
                    headers=headers,
                )
                last_status = resp.status_code
                last_body = resp.json()
            assert last_status == 429
            assert last_body == {"error": "Rate limit exceeded"}
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(AgentRun).where(AgentRun.user_id == uid))
            await cleanup.execute(
                delete(AgentDefinition).where(
                    AgentDefinition.agent_id.in_(["steadyai.ask_agent", "steadyai.educator_help"])
                )
            )
            await cleanup.execute(delete(User).where(User.id == uid))
            await cleanup.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping Phase 6A DB tests")
async def test_agent_runtime_agentops_persistence_success_and_failure(phase6a_db_env: None) -> None:
    del phase6a_db_env
    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    factory = get_session_factory()
    async with factory() as session:
        session.add(User(id=uid, email=f"p6a_ops_{tag}@test.local", username=f"p6a_ops_{tag}", role=UserRole.MEMBER))
        await session.commit()

    run_ids: list[str] = []
    try:
        async with factory() as session:
            async def _ok(_ctx: Any) -> dict[str, str]:
                return {"reply": "ok"}

            res = await steady_ai_internal_runtime.run_agent(
                agent_id="steadyai.ask_agent",
                user_id=str(uid),
                input_data={"prompt": "hi"},
                execute=_ok,
                db=session,
            )
            assert res.run_id is not None
            run_ids.append(res.run_id)
            assert res.output == {"reply": "ok"}

            async def _fail(_ctx: Any) -> Any:
                raise RuntimeError("boom-runtime")

            with pytest.raises(RuntimeError, match="boom-runtime"):
                await steady_ai_internal_runtime.run_agent(
                    agent_id="steadyai.educator_help",
                    user_id=str(uid),
                    input_data={"q": "x"},
                    execute=_fail,
                    db=session,
                )

        async with factory() as verify:
            defn = await verify.scalar(select(AgentDefinition).where(AgentDefinition.agent_id == "steadyai.ask_agent"))
            assert defn is not None
            runs = (await verify.scalars(select(AgentRun).where(AgentRun.user_id == uid).order_by(AgentRun.started_at))).all()
            assert len(runs) == 2
            assert runs[0].status == AgentRunStatus.SUCCESS
            assert runs[0].output == {"runtimeId": "STEADYAI_INTERNAL", "output": {"reply": "ok"}}
            assert runs[1].status == AgentRunStatus.FAILURE
            assert isinstance(runs[1].error, dict) and runs[1].error["message"] == "boom-runtime"
            events = (await verify.scalars(select(AgentEvent).where(AgentEvent.run_id == runs[1].id))).all()
            assert any(e.type == AgentEventType.ERROR for e in events)
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(AgentRun).where(AgentRun.user_id == uid))
            await cleanup.execute(
                delete(AgentDefinition).where(
                    AgentDefinition.agent_id.in_(["steadyai.ask_agent", "steadyai.educator_help"])
                )
            )
            await cleanup.execute(delete(User).where(User.id == uid))
            await cleanup.commit()
