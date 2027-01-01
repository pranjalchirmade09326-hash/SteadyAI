from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, optional_auth
from app.schemas.challenges import (
    ChallengeAuthResponse,
    ChallengePublicResponse,
    CheckInResponse,
    CreateCheckInRequest,
    EnrollChallengeRequest,
    EnrollChallengeResponse,
    JoinChallengeResponse,
    WeeklyReflectionRequest,
    WeeklyReflectionResponse,
)
from app.services.challenges import (
    create_daily_challenge_check_in,
    enroll_user_in_challenge,
    generate_weekly_reflection,
    get_challenge_by_id,
    join_challenge,
    leave_challenge,
    list_active_challenges,
)

router = APIRouter(prefix="/challenges", tags=["challenges"])


@router.get(
    "",
    response_model=list[ChallengeAuthResponse] | list[ChallengePublicResponse],
    response_model_by_alias=True,
)
async def list_challenges_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser | None, Depends(optional_auth)],
) -> list[ChallengeAuthResponse] | list[ChallengePublicResponse]:
    user_uuid = uuid.UUID(current_user.user_id) if current_user is not None else None
    return await list_active_challenges(session, user_uuid)


@router.get(
    "/{challenge_id}",
    response_model=ChallengeAuthResponse | ChallengePublicResponse,
    response_model_by_alias=True,
)
async def get_challenge_route(
    challenge_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser | None, Depends(optional_auth)],
) -> ChallengeAuthResponse | ChallengePublicResponse:
    user_uuid = uuid.UUID(current_user.user_id) if current_user is not None else None
    return await get_challenge_by_id(session, challenge_id, user_uuid)


@router.post(
    "/{challenge_id}/join",
    status_code=200,
    response_model=JoinChallengeResponse,
    response_model_by_alias=True,
)
async def join_challenge_route(
    challenge_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> JoinChallengeResponse:
    return await join_challenge(session, uuid.UUID(current_user.user_id), challenge_id)


@router.delete(
    "/{challenge_id}/join",
    status_code=204,
)
async def leave_challenge_route(
    challenge_id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> Response:
    await leave_challenge(session, uuid.UUID(current_user.user_id), challenge_id)
    return Response(status_code=204)


@router.post(
    "/check-in",
    status_code=201,
    response_model=CheckInResponse,
    response_model_by_alias=True,
)
async def check_in_route(
    body: CreateCheckInRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> CheckInResponse:
    return await create_daily_challenge_check_in(
        session,
        uuid.UUID(current_user.user_id),
        body.status,
        challenge_id=body.challenge_id,
        challenge_id_provided="challenge_id" in body.model_fields_set,
    )


@router.post(
    "/enroll",
    status_code=201,
    response_model=EnrollChallengeResponse,
    response_model_by_alias=True,
)
async def enroll_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    _body: EnrollChallengeRequest | None = None,
) -> EnrollChallengeResponse:
    return await enroll_user_in_challenge(session, uuid.UUID(current_user.user_id))


@router.post(
    "/weekly-reflection",
    response_model=WeeklyReflectionResponse,
    response_model_by_alias=True,
)
async def weekly_reflection_route(
    body: WeeklyReflectionRequest,
    _current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> WeeklyReflectionResponse:
    return generate_weekly_reflection(body)
