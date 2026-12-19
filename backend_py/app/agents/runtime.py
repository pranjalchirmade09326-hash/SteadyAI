from __future__ import annotations

import json
import logging
import traceback
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import AgentDefinition, AgentEvent, AgentRun
from app.models.base import utcnow
from app.models.enums import AgentEventType, AgentRunStatus
from app.models.user import User

logger = logging.getLogger(__name__)

AgentRuntimeId = Literal["STEADYAI_INTERNAL"]
AgentCapabilityId = Literal[
    "steadyai.ask_agent",
    "steadyai.educator_help",
    "steadyai.workout_coach",
    "steadyai.nutrition_coach",
]
TOutput = TypeVar("TOutput")


class AgentRuntimeCapability(BaseModel):
    """Metadata describing an agent capability hosted by a runtime."""

    agent_id: AgentCapabilityId
    title: str
    description: str
    runtime_id: AgentRuntimeId
    read_only: bool
    supports_user_context: bool


CAPABILITIES: tuple[AgentRuntimeCapability, ...] = (
    AgentRuntimeCapability(
        agent_id="steadyai.ask_agent",
        title="SteadyAI general coaching agent",
        description="Routes meal planning, habit coaching, and community guidance through existing SteadyAI agent logic.",
        runtime_id="STEADYAI_INTERNAL",
        read_only=True,
        supports_user_context=False,
    ),
    AgentRuntimeCapability(
        agent_id="steadyai.educator_help",
        title="SteadyAI educator",
        description="Generates health and fitness education or myth-correction responses.",
        runtime_id="STEADYAI_INTERNAL",
        read_only=True,
        supports_user_context=False,
    ),
    AgentRuntimeCapability(
        agent_id="steadyai.workout_coach",
        title="SteadyAI workout coach",
        description="Builds workout plans from current prompt, preferences, history, and exercise media.",
        runtime_id="STEADYAI_INTERNAL",
        read_only=True,
        supports_user_context=True,
    ),
    AgentRuntimeCapability(
        agent_id="steadyai.nutrition_coach",
        title="SteadyAI nutrition coach",
        description="Analyzes meal text and returns nutrition estimates, tips, and widget data.",
        runtime_id="STEADYAI_INTERNAL",
        read_only=True,
        supports_user_context=True,
    ),
)

_SUPPORTED_IDS = frozenset(cap.agent_id for cap in CAPABILITIES)


class ToolCall(BaseModel):
    """Typed tool/function invocation emitted during an agent execution step."""

    id: str
    name: str
    arguments: dict[str, Any]


class ToolResult(BaseModel):
    """Typed outcome produced by dispatching a ToolCall."""

    tool_call_id: str
    name: str
    ok: bool
    output: Any = None
    error: str | None = None


class ToolSpec(BaseModel):
    """Registered tool descriptor with an async handler."""

    model_config = {"arbitrary_types_allowed": True}

    name: str
    description: str
    handler: Callable[[dict[str, Any]], Awaitable[Any]]


class AgentToolLoopError(Exception):
    """Raised when an agent tool loop exceeds its iteration cap or violates runtime invariants."""


@dataclass(slots=True)
class AgentRuntimeExecutionContext:
    """Execution context injected into agent callbacks for best-effort event logging."""

    runtime_id: AgentRuntimeId
    agent_id: AgentCapabilityId
    run_id: str | None
    _log_fn: Callable[[AgentEventType, Any], Awaitable[None]]

    async def log_event(self, event_type: AgentEventType, payload: Any) -> None:
        await self._log_fn(event_type, payload)


@dataclass(slots=True)
class AgentRunResult[T]:
    """Result envelope matching Node AgentRunResult."""

    runtime_id: AgentRuntimeId
    run_id: str | None
    output: T


class AgentRuntime(Protocol):
    """Pluggable agent execution runtime protocol (Plan 9.1)."""

    runtime_id: AgentRuntimeId
    capabilities: tuple[AgentRuntimeCapability, ...]

    def supports(self, agent_id: str) -> bool: ...

    async def run_agent(
        self,
        *,
        agent_id: AgentCapabilityId,
        user_id: str | None,
        input_data: Any,
        execute: Callable[[AgentRuntimeExecutionContext], Awaitable[TOutput]],
        db: AsyncSession | None = None,
    ) -> AgentRunResult[TOutput]: ...


def _to_json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    try:
        return json.loads(json.dumps(value, default=str))
    except (TypeError, ValueError):
        return str(value)


def _summarize_error(exc: Exception) -> dict[str, Any]:
    tb_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return {
        "name": type(exc).__name__,
        "message": str(exc),
        "stack": tb_text[:2000],
    }


async def _get_loggable_user_id(db: AsyncSession | None, user_id: str | None) -> uuid.UUID | None:
    if db is None or not user_id:
        return None
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return None
    try:
        existing = await db.scalar(select(User.id).where(User.id == uid).limit(1))
        return existing
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("AgentOps user lookup failed (%s); skipping run persistence", exc)
        return None


async def _start_run(
    db: AsyncSession,
    *,
    agent_id: AgentCapabilityId,
    user_id: uuid.UUID,
    runtime_id: AgentRuntimeId,
    input_data: Any,
) -> str | None:
    try:
        now = utcnow()
        def_stmt = (
            pg_insert(AgentDefinition)
            .values(
                id=str(uuid.uuid4()),
                agent_id=agent_id,
                description=f"Definition for {agent_id}",
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=["agentId"])
        )
        await db.execute(def_stmt)
        defn = await db.scalar(select(AgentDefinition).where(AgentDefinition.agent_id == agent_id).limit(1))
        if defn is None:
            return None
        run_id = str(uuid.uuid4())
        run = AgentRun(
            id=run_id,
            agent_definition_id=defn.id,
            user_id=user_id,
            status=AgentRunStatus.RUNNING,
            input={"runtimeId": runtime_id, "input": _to_json_value(input_data)},
            started_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(run)
        await db.commit()
        return run_id
    except (SQLAlchemyError, OSError) as exc:
        await _safe_rollback(db)
        logger.warning("AgentOps start_agent_run failed (%s); continuing without persistence", exc)
        return None


async def _safe_rollback(db: AsyncSession) -> None:
    try:
        await db.rollback()
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("AgentOps rollback failed (%s)", exc)


async def _log_event(db: AsyncSession, run_id: str, event_type: AgentEventType, payload: Any) -> None:
    try:
        db.add(
            AgentEvent(
                id=str(uuid.uuid4()),
                run_id=run_id,
                type=event_type,
                payload=_to_json_value(payload),
                created_at=utcnow(),
            )
        )
        await db.commit()
    except (SQLAlchemyError, OSError) as exc:
        await _safe_rollback(db)
        logger.warning("AgentOps log_event failed (%s)", exc)


async def _finish_run(db: AsyncSession, run_id: str, runtime_id: AgentRuntimeId, output: Any) -> None:
    try:
        run = await db.scalar(select(AgentRun).where(AgentRun.id == run_id).limit(1))
        if run is None:
            return
        now = utcnow()
        run.status = AgentRunStatus.SUCCESS
        run.output = {"runtimeId": runtime_id, "output": _to_json_value(output)}
        run.ended_at = now
        run.updated_at = now
        await db.commit()
    except (SQLAlchemyError, OSError) as exc:
        await _safe_rollback(db)
        logger.warning("AgentOps finish_run failed (%s)", exc)


async def _fail_run(db: AsyncSession, run_id: str, error_summary: dict[str, Any]) -> None:
    try:
        run = await db.scalar(select(AgentRun).where(AgentRun.id == run_id).limit(1))
        if run is None:
            return
        now = utcnow()
        run.status = AgentRunStatus.FAILURE
        run.error = _to_json_value(error_summary)
        run.ended_at = now
        run.updated_at = now
        await db.commit()
    except (SQLAlchemyError, OSError) as exc:
        await _safe_rollback(db)
        logger.warning("AgentOps fail_run failed (%s)", exc)


class SteadyAiInternalRuntime:
    """In-process SteadyAI agent runtime mirroring src/agents/runtime/steadyai-internal.runtime.ts."""

    runtime_id: AgentRuntimeId = "STEADYAI_INTERNAL"
    capabilities: tuple[AgentRuntimeCapability, ...] = CAPABILITIES

    def supports(self, agent_id: str) -> bool:
        return agent_id in _SUPPORTED_IDS

    async def run_agent(
        self,
        *,
        agent_id: AgentCapabilityId,
        user_id: str | None,
        input_data: Any,
        execute: Callable[[AgentRuntimeExecutionContext], Awaitable[TOutput]],
        db: AsyncSession | None = None,
    ) -> AgentRunResult[TOutput]:
        if not self.supports(agent_id):
            raise ValueError(f"Agent not supported by {self.runtime_id}: {agent_id}")

        loggable_uid = await _get_loggable_user_id(db, user_id)
        run_id: str | None = None
        if db is not None and loggable_uid is not None:
            run_id = await _start_run(
                db,
                agent_id=agent_id,
                user_id=loggable_uid,
                runtime_id=self.runtime_id,
                input_data=input_data,
            )

        async def _emit(event_type: AgentEventType, payload: Any) -> None:
            if db is not None and run_id is not None:
                await _log_event(db, run_id, event_type, payload)

        context = AgentRuntimeExecutionContext(
            runtime_id=self.runtime_id,
            agent_id=agent_id,
            run_id=run_id,
            _log_fn=_emit,
        )

        try:
            await context.log_event(
                AgentEventType.INFO,
                {
                    "message": "Agent execution started",
                    "runtimeId": self.runtime_id,
                    "agentId": agent_id,
                },
            )
            output = await execute(context)
            await context.log_event(
                AgentEventType.INFO,
                {
                    "message": "Agent execution completed",
                    "runtimeId": self.runtime_id,
                    "agentId": agent_id,
                },
            )
            if db is not None and run_id is not None:
                await _finish_run(db, run_id, self.runtime_id, output)
            return AgentRunResult(runtime_id=self.runtime_id, run_id=run_id, output=output)
        except Exception as exc:
            summary = _summarize_error(exc)
            await context.log_event(AgentEventType.ERROR, summary)
            if db is not None and run_id is not None:
                await _fail_run(db, run_id, summary)
            raise


def parse_tool_call(raw: Any) -> ToolCall | None:
    """Validate a raw dict as a typed ToolCall; return None when malformed."""
    if not isinstance(raw, dict):
        return None
    try:
        return ToolCall.model_validate(raw)
    except ValidationError:
        return None


async def dispatch_tool_call(raw_call: Any, tools: dict[str, ToolSpec]) -> ToolResult:
    """Dispatch a single tool call against registered ToolSpecs, capturing malformed inputs cleanly."""
    parsed = parse_tool_call(raw_call)
    if parsed is None:
        return ToolResult(tool_call_id="unknown", name="unknown", ok=False, error="Malformed tool call payload")

    spec = tools.get(parsed.name)
    if spec is None:
        return ToolResult(
            tool_call_id=parsed.id,
            name=parsed.name,
            ok=False,
            error=f"Unknown tool: {parsed.name}",
        )

    try:
        result = await spec.handler(parsed.arguments)
        return ToolResult(tool_call_id=parsed.id, name=parsed.name, ok=True, output=result)
    except Exception as exc:  # noqa: BLE001 — isolate arbitrary tool handler failures in loop
        logger.warning("Agent tool %s raised %s", parsed.name, exc)
        return ToolResult(tool_call_id=parsed.id, name=parsed.name, ok=False, error=str(exc))


async def run_tool_loop[T](
    *,
    step_fn: Callable[[list[ToolResult]], Awaitable[tuple[T | None, list[Any]]]],
    tools: list[ToolSpec],
    max_iterations: int = 5,
) -> tuple[T, list[ToolResult]]:
    """Run a bounded tool-dispatch loop until step_fn produces a final answer or hits max_iterations."""
    if max_iterations < 1:
        raise ValueError("max_iterations must be at least 1")
    tool_map = {t.name: t for t in tools}
    history: list[ToolResult] = []
    for _ in range(max_iterations):
        final_output, pending_calls = await step_fn(list(history))
        if final_output is not None and not pending_calls:
            return final_output, history
        if not pending_calls:
            raise AgentToolLoopError("Agent step returned neither final output nor tool calls")
        for raw_call in pending_calls:
            history.append(await dispatch_tool_call(raw_call, tool_map))
    raise AgentToolLoopError(f"Agent tool loop exceeded max_iterations={max_iterations}")


steady_ai_internal_runtime = SteadyAiInternalRuntime()
