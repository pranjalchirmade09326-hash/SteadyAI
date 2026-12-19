from __future__ import annotations

import math
import re
from typing import Any

from app.agents.prompts import (
    COMMUNITY_GUIDE_SCHEMA_VERSION,
    COMMUNITY_GUIDE_SYSTEM_PROMPT,
    build_community_guide_prompt,
)
from app.services.llm import LlmClient, LlmError, extract_json_object

POPULARITY_TERMS = (
    "popular",
    "popularity",
    "top user",
    "top users",
    "most liked",
    "likes",
    "follower",
    "followers",
    "viral",
    "rank",
)
_POPULARITY_PATTERNS = tuple(re.compile(rf"\b{term}\b", re.IGNORECASE) for term in POPULARITY_TERMS)


def _compact_text(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    normalized = re.sub(r"\s+", " ", value).strip()
    return normalized or fallback


def sanitize_no_popularity(text: str) -> str:
    """Replace popularity/ranking terms with 'consistent' verbatim from communityGuide.agent.ts."""
    cleaned = text
    for pattern in _POPULARITY_PATTERNS:
        cleaned = pattern.sub("consistent", cleaned)
    return cleaned


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_count(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(parsed):
        return 0
    return max(0, math.floor(parsed))


def _normalize_input(raw: dict[str, Any]) -> dict[str, Any]:
    raw_topics = raw.get("focusTopics")
    focus_topics = (
        [t for t in (_compact_text(x, "") for x in raw_topics) if t][:8] if isinstance(raw_topics, list) else []
    )
    raw_peers = raw.get("availablePeers")
    available_peers: list[dict[str, str]] = []
    if isinstance(raw_peers, list):
        for peer in raw_peers:
            p = _as_dict(peer)
            pid = _compact_text(p.get("peerUserId"), "")
            if pid:
                available_peers.append(
                    {"peerUserId": pid, "sharedContext": _compact_text(p.get("sharedContext"), "")}
                )
        available_peers = available_peers[:25]

    last_post_raw = raw.get("lastPostAt")
    last_post_at = (_compact_text(last_post_raw, "") or None) if isinstance(last_post_raw, str) else None

    return {
        "userId": _compact_text(raw.get("userId"), "unknown-user"),
        "postsCount": _safe_count(raw.get("postsCount")),
        "reactionsGivenCount": _safe_count(raw.get("reactionsGivenCount")),
        "reactionsReceivedCount": _safe_count(raw.get("reactionsReceivedCount")),
        "lastPostAt": last_post_at,
        "focusTopics": focus_topics,
        "availablePeers": available_peers,
    }


def _normalize_suggested_posts(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, str]] = []
    for item in value:
        source = _as_dict(item)
        out.append(
            {
                "title": sanitize_no_popularity(_compact_text(source.get("title"), "Share a quick update")),
                "contentPrompt": sanitize_no_popularity(
                    _compact_text(source.get("contentPrompt"), "Share one recent win or challenge and what helped.")
                ),
                "reason": sanitize_no_popularity(
                    _compact_text(source.get("reason"), "Encourages consistent participation.")
                ),
            }
        )
        if len(out) >= 3:
            break
    return out


def _normalize_suggested_peers(value: Any, available_peers: list[dict[str, str]]) -> list[dict[str, str]]:
    allowed_ids = {peer["peerUserId"] for peer in available_peers}
    if not isinstance(value, list):
        return []
    out: list[dict[str, str]] = []
    for item in value:
        source = _as_dict(item)
        pid = _compact_text(source.get("peerUserId"), "")
        if not pid or pid not in allowed_ids:
            continue
        out.append(
            {
                "peerUserId": pid,
                "outreachPrompt": sanitize_no_popularity(
                    _compact_text(
                        source.get("outreachPrompt"),
                        "Send a short check-in and ask how their week is going.",
                    )
                ),
                "reason": sanitize_no_popularity(
                    _compact_text(source.get("reason"), "Supports consistent peer connection without ranking.")
                ),
            }
        )
        if len(out) >= 3:
            break
    return out


def build_community_guide_fallback(input_data: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic community guide fallback verbatim from Node communityGuide.agent.ts."""
    topics = input_data.get("focusTopics")
    topic = topics[0] if isinstance(topics, list) and topics and isinstance(topics[0], str) else "weekly progress"

    peers_raw = input_data.get("availablePeers")
    peers = sorted(
        (p for p in peers_raw if isinstance(p, dict) and isinstance(p.get("peerUserId"), str)),
        key=lambda p: str(p["peerUserId"]),
    )[:3] if isinstance(peers_raw, list) else []

    return {
        "schemaVersion": "v1",
        "suggestedPosts": [
            {
                "title": "Weekly check-in",
                "contentPrompt": f"Share one update about your {topic} and one next step for tomorrow.",
                "reason": "A structured prompt makes posting easier and more consistent.",
            },
            {
                "title": "Small win reflection",
                "contentPrompt": "Post one small win from this week and what made it possible.",
                "reason": "Highlighting small wins encourages steady engagement.",
            },
        ],
        "suggestedPeers": [
            {
                "peerUserId": str(peer["peerUserId"]),
                "outreachPrompt": "Send a short supportive message and ask about their current routine.",
                "reason": "Selected in stable order without popularity or ranking signals.",
            }
            for peer in peers
        ],
        "engagementApproach": "Encourage small, regular interactions and simple post prompts to build consistency.",
        "fairness": {"noPopularityBias": True, "noRankingApplied": True},
    }


def normalize_community_guide_result(
    raw: dict[str, Any],
    input_data: dict[str, Any],
    fallback: dict[str, Any],
) -> dict[str, Any]:
    """Normalize LLM community guide output and strip popularity terms."""
    posts = _normalize_suggested_posts(raw.get("suggestedPosts"))
    available_peers = input_data.get("availablePeers")
    peers_list = available_peers if isinstance(available_peers, list) else []
    peers = _normalize_suggested_peers(raw.get("suggestedPeers"), peers_list)

    return {
        "schemaVersion": COMMUNITY_GUIDE_SCHEMA_VERSION,
        "suggestedPosts": posts if posts else fallback["suggestedPosts"],
        "suggestedPeers": peers if peers else fallback["suggestedPeers"],
        "engagementApproach": sanitize_no_popularity(
            _compact_text(raw.get("engagementApproach"), fallback["engagementApproach"])
        ),
        "fairness": {"noPopularityBias": True, "noRankingApplied": True},
    }


async def generate_community_guide(
    summary_input: str | dict[str, Any],
    *,
    llm_client: LlmClient,
) -> dict[str, Any]:
    """Generate normalized community engagement guidance with deterministic fallback on errors."""
    parsed_input = extract_json_object(summary_input) if isinstance(summary_input, str) else _as_dict(summary_input)
    normalized_input = _normalize_input(parsed_input)
    fallback = build_community_guide_fallback(normalized_input)
    prompt = build_community_guide_prompt(normalized_input)

    try:
        response = await llm_client.generate_text(
            prompt=prompt,
            system_prompt=COMMUNITY_GUIDE_SYSTEM_PROMPT,
            temperature=0.1,
            max_output_tokens=900,
        )
        parsed = extract_json_object(response)
        return normalize_community_guide_result(parsed, normalized_input, fallback)
    except LlmError:
        return fallback
