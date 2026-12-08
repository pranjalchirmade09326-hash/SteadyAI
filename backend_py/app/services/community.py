from __future__ import annotations

import math
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import timeutil
from app.core.errors import AppError
from app.models.base import utcnow
from app.models.challenge import Challenge, ChallengeParticipation
from app.models.community import Post, Reaction
from app.models.enums import ChallengeStatus, PostType, ReactionType
from app.schemas.community import (
    ActiveAuthorStatSchema,
    CommunityDailySummaryDetailSchema,
    CommunityDailySummaryResponse,
    CommunityFeedResponse,
    FeedCursorSchema,
    KeywordCountSchema,
    PostAuthorSchema,
    PostChallengeSchema,
    PostGroupSchema,
    PostResponse,
    PostTypeCountSchema,
    ReactionSchema,
    SummaryEngagementSchema,
    SummaryHighlightSchema,
    SummaryQuestionsSchema,
    SummaryScopeSchema,
    SummaryTotalsSchema,
    SummaryTrendsSchema,
    SummaryWindowSchema,
    SummaryWinsSchema,
)

ALLOWED_POST_TYPES = frozenset({PostType.WIN.value, PostType.QUESTION.value, PostType.CHECK_IN.value})
ALLOWED_REACTION_TYPES = frozenset(
    {ReactionType.LIKE.value, ReactionType.CELEBRATE.value, ReactionType.SUPPORT.value}
)

DEFAULT_WINDOW_HOURS = 24
MAX_WINDOW_HOURS = 24 * 7

STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "have",
        "your",
        "just",
        "today",
        "into",
        "about",
        "after",
        "before",
        "been",
        "were",
        "they",
        "them",
        "then",
        "than",
        "over",
        "under",
        "what",
        "when",
        "where",
        "which",
        "will",
        "would",
        "could",
        "should",
        "done",
        "does",
        "did",
        "got",
        "get",
        "had",
        "has",
        "was",
        "are",
        "our",
    }
)


def _normalize_limit(limit: int | None) -> int:
    if limit is None:
        return 20
    return min(max(limit, 1), 50)


def normalize_post_content(content: str) -> str:
    """Collapse internal whitespace runs and trim post content."""
    return re.sub(r"\s+", " ", content).strip()


def _normalize_hours(hours: float | None) -> int:
    if hours is None or not math.isfinite(hours) or hours == 0:
        return DEFAULT_WINDOW_HOURS
    return min(max(math.floor(hours), 1), MAX_WINDOW_HOURS)


def _to_preview(content: str, max_len: int = 160) -> str:
    normalized = normalize_post_content(content)
    if len(normalized) <= max_len:
        return normalized
    return f"{normalized[: max_len - 1]}..."


def tokenize_summary_content(content: str) -> list[str]:
    """Tokenize post content into lowercase alphanumeric keywords excluding stop words."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", content.lower())
    return [tok for tok in cleaned.split() if len(tok) >= 3 and tok not in STOP_WORDS]


def _to_post_response(post: Post) -> PostResponse:
    return PostResponse(
        id=post.id,
        author_id=post.author_id,
        group_id=post.group_id,
        challenge_id=post.challenge_id,
        parent_post_id=post.parent_post_id,
        type=post.type,
        content=post.content,
        created_at=post.created_at,
        updated_at=post.updated_at,
        author=PostAuthorSchema(
            id=post.author.id,
            username=post.author.username,
            display_name=post.author.display_name,
        ),
        group=PostGroupSchema(id=post.group.id, name=post.group.name) if post.group is not None else None,
        challenge=(
            PostChallengeSchema(id=post.challenge.id, title=post.challenge.title)
            if post.challenge is not None
            else None
        ),
        reactions=[
            ReactionSchema(id=r.id, type=r.type, user_id=r.user_id, created_at=r.created_at)
            for r in sorted(post.reactions, key=lambda rx: (rx.created_at, str(rx.id)))
        ],
    )


async def resolve_user_community_scope(
    session: AsyncSession,
    user_id: uuid.UUID,
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Resolve user's most recent participation in an ACTIVE challenge as (group_id, challenge_id)."""
    stmt = (
        select(Challenge.group_id, Challenge.id)
        .join(ChallengeParticipation, ChallengeParticipation.challenge_id == Challenge.id)
        .where(
            ChallengeParticipation.user_id == user_id,
            Challenge.status == ChallengeStatus.ACTIVE,
        )
        .order_by(ChallengeParticipation.created_at.desc())
        .limit(1)
    )
    row = (await session.execute(stmt)).first()
    if row is None:
        return None, None
    return row[0], row[1]


def _parse_cursor(cursor_created_at: str | None, cursor_id: str | None) -> tuple[datetime, uuid.UUID] | None:
    if not cursor_created_at or not cursor_id:
        return None
    try:
        parsed_dt = datetime.fromisoformat(cursor_created_at)
        parsed_id = uuid.UUID(cursor_id)
    except ValueError:
        return None
    utc_dt = parsed_dt.replace(tzinfo=UTC) if parsed_dt.tzinfo is None else parsed_dt.astimezone(UTC)
    return utc_dt, parsed_id


async def get_community_feed(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int | None = None,
    cursor_created_at: str | None = None,
    cursor_id: str | None = None,
) -> CommunityFeedResponse:
    """Fetch paginated community feed combining challenge scope AND cursor predicates cleanly."""
    normalized_limit = _normalize_limit(limit)
    group_id, active_challenge_id = await resolve_user_community_scope(session, user_id)

    if group_id is None:
        return CommunityFeedResponse(
            group_id=None,
            active_challenge_id=None,
            items=[],
            next_cursor=None,
        )

    filters = [
        Post.group_id == group_id,
        or_(Post.challenge_id == active_challenge_id, Post.challenge_id.is_(None)),
    ]
    parsed_cursor = _parse_cursor(cursor_created_at, cursor_id)
    if parsed_cursor is not None:
        c_dt, c_id = parsed_cursor
        filters.append(
            or_(
                Post.created_at < c_dt,
                and_(Post.created_at == c_dt, Post.id < c_id),
            )
        )

    stmt = (
        select(Post)
        .where(and_(*filters))
        .options(
            selectinload(Post.author),
            selectinload(Post.group),
            selectinload(Post.challenge),
            selectinload(Post.reactions),
        )
        .order_by(Post.created_at.desc(), Post.id.desc())
        .limit(normalized_limit + 1)
    )
    posts = list((await session.scalars(stmt)).all())

    has_more = len(posts) > normalized_limit
    page_items = posts[:normalized_limit]
    last_item = page_items[-1] if page_items else None

    return CommunityFeedResponse(
        group_id=group_id,
        active_challenge_id=active_challenge_id,
        items=[_to_post_response(p) for p in page_items],
        next_cursor=(
            FeedCursorSchema(created_at=last_item.created_at, id=last_item.id)
            if has_more and last_item is not None
            else None
        ),
    )


async def create_community_post(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    raw_type: str,
    raw_content: str,
) -> PostResponse:
    """Create a post inside the caller's active community group & challenge."""
    if raw_type not in ALLOWED_POST_TYPES:
        raise AppError(400, "Invalid post type")

    content = normalize_post_content(raw_content)
    if not content:
        raise AppError(400, "content is required")
    if len(content) > 2000:
        raise AppError(400, "content exceeds 2000 characters")

    group_id, challenge_id = await resolve_user_community_scope(session, user_id)
    if group_id is None:
        raise AppError(403, "User is not an active member of a community challenge")

    new_post = Post(
        author_id=user_id,
        group_id=group_id,
        challenge_id=challenge_id,
        type=PostType(raw_type),
        content=content,
    )
    session.add(new_post)
    await session.commit()

    loaded = await session.scalar(
        select(Post)
        .where(Post.id == new_post.id)
        .options(
            selectinload(Post.author),
            selectinload(Post.group),
            selectinload(Post.challenge),
            selectinload(Post.reactions),
        )
    )
    assert loaded is not None
    return _to_post_response(loaded)


async def upsert_community_reaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    post_id: str,
    raw_type: str | None = None,
) -> PostResponse:
    """Upsert caller's reaction on an accessible group post."""
    reaction_str = raw_type if raw_type is not None else ReactionType.LIKE.value
    if reaction_str not in ALLOWED_REACTION_TYPES:
        raise AppError(400, "Invalid reaction type")

    group_id, _ = await resolve_user_community_scope(session, user_id)
    if group_id is None:
        raise AppError(403, "User is not an active member of a community challenge")

    try:
        post_uuid = uuid.UUID(post_id)
    except ValueError as exc:
        raise AppError(404, "Post not found") from exc

    post_row = await session.execute(select(Post.id, Post.group_id).where(Post.id == post_uuid).limit(1))
    found = post_row.first()
    if found is None:
        raise AppError(404, "Post not found")
    if found[1] != group_id:
        raise AppError(403, "Cannot react to posts outside your community group")

    now = utcnow()
    reaction_enum = ReactionType(reaction_str)
    upsert_stmt = (
        pg_insert(Reaction)
        .values(
            id=uuid.uuid4(),
            post_id=post_uuid,
            user_id=user_id,
            type=reaction_enum,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[Reaction.post_id, Reaction.user_id],
            set_={"type": reaction_enum, "updatedAt": now},
        )
    )
    await session.execute(upsert_stmt)
    await session.commit()

    loaded = await session.scalar(
        select(Post)
        .where(Post.id == post_uuid)
        .options(
            selectinload(Post.author),
            selectinload(Post.group),
            selectinload(Post.challenge),
            selectinload(Post.reactions),
        )
    )
    assert loaded is not None
    return _to_post_response(loaded)


async def delete_community_reaction(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    post_id: str,
) -> None:
    """Delete caller's reaction from a post in their community group (idempotent if absent)."""
    group_id, _ = await resolve_user_community_scope(session, user_id)
    if group_id is None:
        raise AppError(403, "User is not an active member of a community challenge")

    try:
        post_uuid = uuid.UUID(post_id)
    except ValueError as exc:
        raise AppError(404, "Post not found") from exc

    post_row = await session.execute(select(Post.id, Post.group_id).where(Post.id == post_uuid).limit(1))
    found = post_row.first()
    if found is None:
        raise AppError(404, "Post not found")
    if found[1] != group_id:
        raise AppError(403, "Cannot remove reactions from posts outside your community group")

    await session.execute(
        delete(Reaction).where(
            Reaction.post_id == post_uuid,
            Reaction.user_id == user_id,
        )
    )
    await session.commit()


async def generate_community_daily_summary(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    since_hours: float | None = None,
) -> CommunityDailySummaryResponse:
    """Compute rolling window community summary without writing any local files."""
    hours = _normalize_hours(since_hours)
    now = timeutil.utc_now()
    window_from = now - timedelta(hours=hours)
    group_id, active_challenge_id = await resolve_user_community_scope(session, user_id)

    if group_id is None:
        return CommunityDailySummaryResponse(
            summary=CommunityDailySummaryDetailSchema(
                generated_at=now,
                window=SummaryWindowSchema(window_from=window_from, to=now, hours=hours),
                scope=SummaryScopeSchema(group_id=None, active_challenge_id=None),
                totals=SummaryTotalsSchema(posts=0, reactions=0, unique_authors=0),
                wins=SummaryWinsSchema(count=0, highlights=[]),
                questions=SummaryQuestionsSchema(count=0, unanswered_count=0, open_questions=[]),
                trends=SummaryTrendsSchema(top_keywords=[], post_types=[]),
                engagement=SummaryEngagementSchema(average_reactions_per_post=0, most_active_authors=[]),
            ),
            saved_path=None,
        )

    stmt = (
        select(Post)
        .where(
            Post.group_id == group_id,
            Post.created_at >= window_from,
            Post.created_at <= now,
            or_(Post.challenge_id == active_challenge_id, Post.challenge_id.is_(None)),
        )
        .options(selectinload(Post.author), selectinload(Post.reactions))
        .order_by(Post.created_at.desc(), Post.id.desc())
    )
    posts = list((await session.scalars(stmt)).all())

    total_reactions = sum(len(post.reactions) for post in posts)
    unique_authors = len({post.author_id for post in posts})
    wins = [post for post in posts if post.type == PostType.WIN]
    questions = [post for post in posts if post.type == PostType.QUESTION]

    keyword_counts: dict[str, int] = {}
    post_type_counts: dict[str, int] = {}
    author_stats: dict[uuid.UUID, dict[str, str | int]] = {}

    for post in posts:
        t_val = post.type.value
        post_type_counts[t_val] = post_type_counts.get(t_val, 0) + 1

        author_label = post.author.display_name or post.author.username
        prev = author_stats.get(post.author_id)
        if prev is None:
            author_stats[post.author_id] = {
                "author": author_label,
                "posts": 1,
                "reactions": len(post.reactions),
            }
        else:
            prev["posts"] = int(prev["posts"]) + 1
            prev["reactions"] = int(prev["reactions"]) + len(post.reactions)

        for token in tokenize_summary_content(post.content):
            keyword_counts[token] = keyword_counts.get(token, 0) + 1

    wins_sorted = sorted(wins, key=lambda p: (-len(p.reactions), -p.created_at.timestamp()))[:5]
    wins_highlights = [
        SummaryHighlightSchema(
            id=p.id,
            author=p.author.display_name or p.author.username,
            created_at=p.created_at,
            reactions=len(p.reactions),
            content=_to_preview(p.content),
        )
        for p in wins_sorted
    ]

    questions_sorted = sorted(questions, key=lambda p: (len(p.reactions), -p.created_at.timestamp()))[:5]
    open_questions = [
        SummaryHighlightSchema(
            id=p.id,
            author=p.author.display_name or p.author.username,
            created_at=p.created_at,
            reactions=len(p.reactions),
            content=_to_preview(p.content),
        )
        for p in questions_sorted
    ]

    top_keywords = [
        KeywordCountSchema(keyword=kw, count=cnt)
        for kw, cnt in sorted(keyword_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    post_types = [
        PostTypeCountSchema(type=ptype, count=cnt)
        for ptype, cnt in sorted(post_type_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    most_active_authors = [
        ActiveAuthorStatSchema(
            author_id=aid,
            author=str(st["author"]),
            posts=int(st["posts"]),
            reactions_received=int(st["reactions"]),
        )
        for aid, st in sorted(
            author_stats.items(),
            key=lambda kv: (-int(kv[1]["posts"]), -int(kv[1]["reactions"])),
        )[:5]
    ]

    if not posts:
        avg_rx: int | float = 0
    else:
        rounded = round(total_reactions / len(posts), 2)
        avg_rx = int(rounded) if rounded.is_integer() else rounded

    return CommunityDailySummaryResponse(
        summary=CommunityDailySummaryDetailSchema(
            generated_at=now,
            window=SummaryWindowSchema(window_from=window_from, to=now, hours=hours),
            scope=SummaryScopeSchema(group_id=group_id, active_challenge_id=active_challenge_id),
            totals=SummaryTotalsSchema(
                posts=len(posts),
                reactions=total_reactions,
                unique_authors=unique_authors,
            ),
            wins=SummaryWinsSchema(count=len(wins), highlights=wins_highlights),
            questions=SummaryQuestionsSchema(
                count=len(questions),
                unanswered_count=sum(1 for q in questions if len(q.reactions) == 0),
                open_questions=open_questions,
            ),
            trends=SummaryTrendsSchema(top_keywords=top_keywords, post_types=post_types),
            engagement=SummaryEngagementSchema(
                average_reactions_per_post=avg_rx,
                most_active_authors=most_active_authors,
            ),
        ),
        saved_path=None,
    )
